"""Run with: python -m unittest discover tests

The live backend is tested against a small mock server on this computer. No key and no internet are needed.
"""
import json
import os
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent as A  # noqa: E402
from agent_cli import EXAMPLES  # noqa: E402

LIVE = "Live: mock-model"


class MockServer:
    """Answers /chat/completions with whatever reply(request) returns: a message dict or an HTTP status."""

    def __init__(self, reply):
        self.requests = requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append({"body": body, "auth": self.headers.get("Authorization"), "path": self.path})
                message = reply(body)
                status = message if isinstance(message, int) else 200
                if status == 200 and self.path.endswith("/responses"):
                    output = [{"type": "function_call", "call_id": c["id"], **c["function"]} for c in message.get("tool_calls", [])]
                    if message.get("reasoning"):
                        output.insert(0, {"type": "reasoning", "id": "reasoning-id", "summary": [],
                                          "encrypted_content": message["reasoning"]})
                    if message["content"]:
                        output.insert(0, {"type": "message", "id": "m", "role": "assistant", "status": "completed",
                                          "content": [{"type": "output_text", "text": message["content"], "annotations": []}]})
                    message = None
                    data = json.dumps({"id": "r", "object": "response", "created_at": 0, "model": body["model"],
                                       "output": output, "parallel_tool_calls": True, "tool_choice": "auto", "tools": []}).encode()
                else:
                    data = json.dumps({"error": {"message": "mock"}} if status != 200 else {
                    "id": "x", "object": "chat.completion", "created": 0, "model": body["model"],
                    "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", **message}}]}).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}/v1"

    def __enter__(self):
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.http.shutdown()
        self.http.server_close()


def call(tool, args, text=None):
    arguments = args if isinstance(args, str) else json.dumps(args)
    return {"content": text, "tool_calls": [{"id": "c", "type": "function", "function": {"name": tool, "arguments": arguments}}]}


def scripted(*messages):
    """Reply with the messages in order and repeat the last one."""
    queue = list(messages)
    return lambda body: queue.pop(0) if len(queue) > 1 else queue[0]


def live_run(reply, example="variant", **kwargs):
    with MockServer(reply) as server:
        agent = A.DispositionAgent(A.OpenAICompatibleBackend("mock-model", "test-key", server.url, **kwargs))
        return agent.run(EXAMPLES[example]), server.requests


PART = EXAMPLES["variant"]
PARENT = {"part": PART, "parent_id": "MAT-44812"}
QUESTION = {"field": "quality_inspection_plan", "question": "Which inspection plan do we use?",
            "options": ["Use plan QM-TIGHT-01", "Ask quality for a process trial first"], "reason": "IT7 is tight."}
GOOD = [call("search_similar_parts", {"part": PART}, "I look for similar parts."), call("check_duplicate", {"part": PART}),
        call("derive_master_record", PARENT), call("propose_planning", {"part": PART}), call("price_variant", PARENT),
        call("request_human_decision", QUESTION), call("build_sap_proposal", PARENT),
        {"content": "Variant of MAT-44812 at €29.99. The inspection plan needs a person."}]


class Offline(unittest.TestCase):
    def test_outcomes(self):
        for name, outcome in (("duplicate", A.DUPLICATE), ("variant", A.WAITING), ("swap", A.WAITING), ("new", A.NEW_DESIGN)):
            run = A.DispositionAgent().run(EXAMPLES[name])
            self.assertEqual((run.outcome, run.mode), (outcome, "Offline agent"), name)
            self.assertEqual(run.proposal is not None, outcome == A.WAITING)
            self.assertTrue(all(s.ok for s in run.steps))
            self.assertEqual(A.ungrounded_numbers(run.explanation, run.sources()), [])
            json.dumps(run.to_dict())

    def test_agent_has_no_way_to_release_or_answer(self):
        names = {t["name"] for t in A.TOOL_SPECS}
        run = A.DispositionAgent().run(PART)
        self.assertEqual(names, set(run._tools))
        for name in ("release", "answer", "release_proposal", "_assemble"):
            self.assertIn("error", run.call(name, {}))

    def test_person_answers_then_releases(self):
        run = A.DispositionAgent().run(EXAMPLES["swap"])
        with self.assertRaises(ValueError):
            run.release("Kim")
        self.assertIsNone(run.proposal["BAPI_MATERIAL_SAVEDATA"]["VALUATIONDATA"]["STD_PRICE"])
        with self.assertRaises(ValueError):
            run.answer("vendor", "VEND-3301", "")
        with self.assertRaises(ValueError):
            run.answer("vendor", "VEND-9999", "Kim")
        run.answer("vendor", "VEND-3301", "Kim")
        run.answer("price_review", "Send to costing for review", "Kim")
        self.assertEqual((run.outcome, run.proposal["on_hold_with"]), (A.WAITING, ["costing"]))
        run.answer("price_review", "Accept €66.06", "Kim")
        self.assertEqual(run.outcome, A.READY)
        with self.assertRaises(ValueError):
            run.release(" ")
        sap = run.release("Kim")["BAPI_MATERIAL_SAVEDATA"]
        self.assertEqual((sap["SOURCING"]["VENDOR"], sap["VALUATIONDATA"]["STD_PRICE"]), ("VEND-3301", 66.06))
        self.assertEqual((run.proposal["status"], run.proposal["released_by"]), ("RELEASED", "Kim"))
        with self.assertRaises(ValueError):
            run.answer("vendor", "VEND-3340", "Kim")

    def test_confirmed_demand_updates_planning(self):
        result = A.run_inbox(A.sample_inbox(25))
        runs = [i["run"] for i in result["items"] if i["run"] and any(d.field == "annual_demand" for d in i["run"].inbox)]
        self.assertTrue(runs)
        for run in runs:
            plan = run.proposal["BAPI_MATERIAL_SAVEDATA"]["PLANTDATA"]
            self.assertIsNone(plan["SAFETY_STK"])
            demand = next(d for d in run.inbox if d.field == "annual_demand")
            run.answer("annual_demand", demand.options[1]["label"], "Kim")
            plan = run.proposal["BAPI_MATERIAL_SAVEDATA"]["PLANTDATA"]
            self.assertIsNotNone(plan["SAFETY_STK"])
            self.assertIn("confirmed by a person", run.proposal["derivation_log"][-1])
            run.answer("annual_demand", "Let planning set the demand", "Kim")
            self.assertIsNone(run.proposal["BAPI_MATERIAL_SAVEDATA"]["PLANTDATA"]["SAFETY_STK"])

    def test_inbox(self):
        result = A.run_inbox(A.sample_inbox(25) + [{"part": {**PART, "bore_diameter_mm": 500}}, {}])
        self.assertEqual(sum(result["counts"].values()), 27)
        self.assertEqual(result["counts"][A.FAILED], 2)
        self.assertTrue(all(result["counts"][key] for key in (A.DUPLICATE, A.READY, A.WAITING, A.NEW_DESIGN, A.FAILED)))
        self.assertEqual(result["counts"][A.RELEASED], 0)
        self.assertFalse([i for i in result["items"] if i["run"] and i["run"].proposal and i["run"].proposal["status"] == "RELEASED"])
        big = A.run_inbox(A.sample_inbox(300))
        self.assertEqual(big["counts"][A.FAILED], 0)


class Live(unittest.TestCase):
    def test_good_model(self):
        run, requests = live_run(scripted(*GOOD))
        self.assertEqual((run.mode, run.outcome, len(run.steps)), (LIVE, A.WAITING, 7))
        self.assertTrue(all(s.ok and s.by == LIVE for s in run.steps), [s.summary for s in run.steps])
        self.assertEqual(run.explanation, A.DispositionAgent().run(PART).explanation)
        offline = A.DispositionAgent().run(PART).proposal
        self.assertEqual(run.proposal["BAPI_MATERIAL_SAVEDATA"], offline["BAPI_MATERIAL_SAVEDATA"])
        self.assertEqual(requests[0]["path"], "/v1/chat/completions")
        self.assertEqual(requests[0]["auth"], "Bearer test-key")
        self.assertEqual(len(requests[0]["body"]["tools"]), 7)
        chat = requests[-1]["body"]["messages"]  # every tool result must refer to its call
        ids = [c["id"] for m in chat for c in m.get("tool_calls") or []]
        self.assertEqual(ids, [m["tool_call_id"] for m in chat if m["role"] == "tool"])
        self.assertEqual(len(set(ids)), 7)

    def test_openai_responses_api(self):
        with MockServer(scripted(*GOOD)) as server:
            backend = A.OpenAICompatibleBackend("mock-model", "test-key", server.url)
            self.assertFalse(backend.use_responses)
            self.assertTrue(A.OpenAICompatibleBackend("m", "k").use_responses)
            backend.use_responses = True
            run = A.DispositionAgent(backend).run(PART)
        self.assertEqual((run.mode, run.outcome, len(run.steps)), (LIVE, A.WAITING, 7))
        self.assertEqual(run.explanation, A.DispositionAgent().run(PART).explanation)
        self.assertIn("verified result", run.steps[0].thought)
        self.assertEqual({r["path"] for r in server.requests}, {"/v1/responses"})
        items = server.requests[-1]["body"]["input"]
        self.assertEqual([i["call_id"] for i in items if i.get("type") == "function_call"],
                         [i["call_id"] for i in items if i.get("type") == "function_call_output"])

    def test_bad_calls_are_refused(self):
        bad = [call("release_proposal", {}), call("search_similar_parts", "{not json"),
               call("search_similar_parts", {"part": {**PART, "length_mm": 999}}),
               call("search_similar_parts", {"part": PART, "k": "many"}), call("build_sap_proposal", PARENT)]
        run, _ = live_run(scripted(*bad, *GOOD))
        self.assertEqual([s.ok for s in run.steps[:5]], [False] * 5)
        self.assertEqual(run.outcome, A.WAITING)
        self.assertNotEqual(run.proposal["status"], "RELEASED")

    def test_question_cannot_be_skipped_or_changed(self):
        changed = {**QUESTION, "options": ["Use plan QM-EASY-99"]}
        run, _ = live_run(scripted(*GOOD[:5], call("build_sap_proposal", PARENT), call("request_human_decision", changed), *GOOD[5:]))
        self.assertIn("Send these open decisions to a person first", run.steps[5].summary)
        self.assertIn("Offer exactly these options", run.steps[6].summary)
        self.assertEqual([d.field for d in run.inbox], ["quality_inspection_plan"])

    def test_invented_numbers_are_rejected(self):
        run, requests = live_run(scripted(*GOOD[:-1], {"content": "The price is €17.35."}, GOOD[-1]))
        self.assertEqual((run.mode, run.explanation), (LIVE, A.DispositionAgent().run(PART).explanation))
        self.assertIn("17.35", requests[-1]["body"]["messages"][-1]["content"])
        run, _ = live_run(scripted(*GOOD[:-1], {"content": "The price is €17.35."}))
        self.assertNotIn("17.35", run.explanation)
        self.assertIn("finished by the offline agent", run.mode)
        run, _ = live_run(scripted(call("search_similar_parts", {"part": PART}, "It will cost €777."), *GOOD[1:]))
        self.assertNotIn("777", run.steps[0].thought)

    def check_takeover(self, run, reason, outcome=A.WAITING):
        note = next(s for s in run.steps if s.tool == A.NOTE)
        self.assertIn(reason, note.summary)
        self.assertEqual((run.outcome, run.mode), (outcome, f"{LIVE}, finished by the offline agent"))

    def test_stops_early(self):
        for done in (0, 1, 3, 5, 6):
            run, _ = live_run(scripted(*GOOD[:done], {"content": "All done, released."}))
            self.check_takeover(run, "stopped before every required step")
            self.assertEqual([s.tool for s in run.steps if s.tool != A.NOTE], [c["tool_calls"][0]["function"]["name"] for c in GOOD[:-1]])
            self.assertNotIn("released", run.explanation)

    def test_repeats_itself(self):
        run, requests = live_run(scripted(GOOD[0]))
        self.assertEqual(len(requests), 12)
        self.check_takeover(run, "used all 12 steps")

    def test_errors_and_timeout(self):
        for status in (401, 404, 429, 500):
            self.check_takeover(live_run(lambda body: status)[0], "could not be used")
        self.check_takeover(live_run(scripted(*GOOD[:3], 500))[0], "could not be used")
        self.check_takeover(live_run(lambda body: {"content": ""})[0], "could not be used")
        self.check_takeover(live_run(lambda body: time.sleep(1) or GOOD[0], timeout=0.2)[0], "APITimeoutError")
        dead = A.OpenAICompatibleBackend("mock-model", "", "http://127.0.0.1:9/v1")
        self.check_takeover(A.DispositionAgent(dead).run(PART), "APIConnectionError")

    def test_other_parent_and_extra_question(self):
        other = {"part": PART, "parent_id": "MAT-50011"}
        extra = {"field": "packaging", "question": "Which packaging?", "options": ["Standard"], "reason": "Not in the data."}
        run, _ = live_run(scripted(*GOOD[:3], call("derive_master_record", other), call("request_human_decision", extra),
                                   {"content": "Done."}))
        self.check_takeover(run, "stopped before every required step")
        self.assertEqual(run.proposal["parent"]["material_id"], "MAT-50011")
        self.assertIn("packaging", run.proposal["open_questions"])

    def test_known_numbers_cannot_be_used_as_false_price_or_release_claim(self):
        false = "The price is €120.00. The proposal has been released."
        run, _ = live_run(scripted(*GOOD[:-1], {"content": false}))
        self.assertEqual(run.proposal["status"], "ON_HOLD")
        self.assertNotIn("€120.00", run.explanation)
        self.assertNotIn("has been released", run.explanation)
        self.assertIn("€29.99", run.explanation)
        self.assertIn("on hold", run.explanation)
        run, _ = live_run(scripted(call("search_similar_parts", {"part": PART}, false), *GOOD[1:]))
        self.assertTrue(all(false not in step.thought for step in run.steps))

    def test_question_facts_are_generated_by_engine(self):
        changed = {**QUESTION, "question": "The proposal is released. Agree?", "reason": "The price is €120.00."}
        run, _ = live_run(scripted(*GOOD[:5], call("request_human_decision", changed), *GOOD[6:]))
        self.assertNotIn("released", run.inbox[0].question)
        self.assertNotIn("120.00", run.inbox[0].reason)

    def test_responses_preserves_reasoning_and_provider_call_ids(self):
        first = call("search_similar_parts", {"part": PART})
        first["reasoning"] = "opaque-provider-reasoning"
        first["tool_calls"][0]["id"] = "provider-generated-call-id"
        with MockServer(scripted(first, *GOOD[1:], first, *GOOD[1:])) as server:
            backend = A.OpenAICompatibleBackend("mock-model", "k", server.url)
            backend.use_responses = True
            A.DispositionAgent(backend).run(PART)
            first_run_length = len(server.requests)
            A.DispositionAgent(backend).run(PART)
        second = server.requests[1]["body"]["input"]
        self.assertTrue(any(item.get("encrypted_content") == "opaque-provider-reasoning" for item in second))
        self.assertTrue(any(item.get("type") == "function_call_output" and
                            item["call_id"] == "provider-generated-call-id" for item in second))
        self.assertEqual(len(server.requests[first_run_length]["body"]["input"]), 2)
        self.assertTrue(all(not request["body"]["parallel_tool_calls"] for request in server.requests))

    def test_duplicate_and_new_design(self):
        for name, outcome in (("duplicate", A.DUPLICATE), ("new", A.NEW_DESIGN)):
            p = EXAMPLES[name]
            start = [call("search_similar_parts", {"part": p}), call("check_duplicate", {"part": p})]
            run, _ = live_run(scripted(*start, call("derive_master_record", {"part": p, "parent_id": "MAT-44812"}),
                                       {"content": "A person has to look at this."}), name)
            self.assertEqual((run.outcome, run.proposal, run.mode), (outcome, None, LIVE))

    def test_inbox_stops_waiting_for_a_broken_server(self):
        with MockServer(lambda body: 401) as server:
            result = A.run_inbox(A.sample_inbox(5), A.OpenAICompatibleBackend("mock-model", "k", server.url))
            self.assertEqual(len(server.requests), 1)
        self.assertEqual([i["mode"] for i in result["items"][1:]], ["Offline agent"] * 4)


class Settings(unittest.TestCase):
    def pick(self, **env):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "must-not-be-used", **env}, clear=True), \
                mock.patch.object(A, "__file__", "/nonexistent/agent.py"):
            return A.backend_from_settings()

    def test_choice(self):
        self.assertEqual(self.pick().name, "offline")
        self.assertEqual(self.pick(VP_LLM_MODEL="m").name, "offline")
        self.assertEqual(self.pick(VP_LLM_API_KEY="k").name, "offline")
        self.assertEqual(self.pick(VP_LLM_MODEL="m", VP_LLM_API_KEY="k").base_url, "https://api.openai.com/v1")
        local = self.pick(VP_LLM_MODEL="m", VP_LLM_BASE_URL="http://localhost:11434/v1")
        self.assertEqual((local.label, local.api_key), ("Live: m", ""))

    def test_other_keys_are_never_sent(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "must-not-be-used"}), MockServer(scripted(*GOOD)) as server:
            A.DispositionAgent(A.OpenAICompatibleBackend("m", "", server.url)).run(PART)
            self.assertEqual({r["auth"] for r in server.requests}, {"Bearer not-needed"})


if __name__ == "__main__":
    unittest.main()
