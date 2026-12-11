import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch

from access import actor_from_claims, auth_required
from agent import AgentRun, DispositionAgent, OpenAICompatibleBackend
from agent_cli import EXAMPLES
from storage import ConflictError, WorkflowStore


def answer_inspection(run, person="Kim"):
    run.answer("quality_inspection_plan", "Use plan QM-TIGHT-01", person)


class Workflows(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"VP_AUTH_REQUIRED": "false"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = WorkflowStore(str(Path(self.temp.name) / "workflows.sqlite3"))

    def test_identity_is_unique_and_stable_across_decisions(self):
        one, two = [DispositionAgent().run(EXAMPLES["variant"]) for _ in range(2)]
        self.assertNotEqual(one.run_id, two.run_id)
        identity = one.run_id
        answer_inspection(one)
        one.release("Kim")
        self.assertEqual(one.proposal["proposal_id"], identity)
        self.assertIsNone(one.proposal["BAPI_MATERIAL_SAVEDATA"]["HEADDATA"]["MATERIAL"])
        self.assertEqual(one.proposal["sap_sync_status"], "NOT_SENT")

    def test_current_explanation_tracks_hold_and_release(self):
        run = DispositionAgent().run(EXAMPLES["swap"])
        run.answer("vendor", "VEND-3301", "Kim")
        run.answer("price_review", "Send to costing for review", "Kim")
        self.assertIn("on hold with costing", run.explanation)
        run.answer("price_review", "Accept €66.06", "Kim")
        self.assertIn("can check and release", run.explanation)
        run.release("Kim")
        self.assertIn("released by Kim", run.explanation)
        self.assertIn("not been sent to SAP", run.explanation)
        self.assertNotIn("on hold", run.explanation)

    def test_released_runs_cannot_be_mutated_or_replayed(self):
        run = DispositionAgent().run(EXAMPLES["variant"])
        answer_inspection(run)
        exported = run.release("Kim")
        exported["status"] = "DRAFT"
        self.assertEqual(run.proposal["status"], "RELEASED")
        self.assertIn("error", run.call("search_similar_parts", {"part": run.part}))
        with self.assertRaises(ValueError):
            answer_inspection(run)
        with self.assertRaises(ValueError):
            list(DispositionAgent().stream(run))

    def test_mutated_draft_flag_cannot_bypass_open_decisions(self):
        run = DispositionAgent().run(EXAMPLES["variant"])
        run.proposal["status"] = "DRAFT"
        with self.assertRaises(ValueError):
            run.release("Kim")

    def test_restart_revisions_conflicts_and_immutable_release(self):
        run = DispositionAgent().run(EXAMPLES["variant"])
        self.assertEqual(self.store.save(run), 1)
        self.assertEqual(self.store.save(run), 1)
        a, b = self.store.load(run.run_id), self.store.load(run.run_id)
        answer_inspection(a)
        self.store.save(a)
        b.answer("quality_inspection_plan", "Ask quality for a process trial first", "Lee")
        with self.assertRaises(ConflictError):
            self.store.save(b)
        restarted = WorkflowStore(str(self.store.path)).load(run.run_id)
        self.assertEqual(restarted.revision, 2)
        self.assertEqual(restarted.inbox[0].answered_by, "Kim")
        restarted.release("Kim")
        self.store.save(restarted)
        history = self.store.history(run.run_id)
        self.assertEqual([row["revision"] for row in history], [1, 2, 3])
        self.assertEqual(history[0]["snapshot"]["proposal"]["status"], "ON_HOLD")
        self.assertEqual(history[-1]["snapshot"]["audit"][-1]["action"], "RELEASE")
        restarted.proposal["released_by"] = "Someone else"
        with self.assertRaises(ConflictError):
            self.store.save(restarted)
        with sqlite3.connect(str(self.store.path)) as db, self.assertRaises(sqlite3.IntegrityError):
            db.execute("DELETE FROM revisions")

    def test_every_saved_run_stays_listed_with_its_part(self):
        first = DispositionAgent().run(EXAMPLES["variant"])
        self.store.save(first)
        for _ in range(205):
            self.store.save(DispositionAgent().run(EXAMPLES["duplicate"]))
        rows = self.store.list_runs()
        self.assertEqual(len(rows), 206)
        self.assertEqual((rows[-1]["run_id"], rows[-1]["part"]), (first.run_id, EXAMPLES["variant"]))

    def test_cli_explains_a_file_that_is_not_a_database(self):
        path = Path(self.temp.name) / "notes.txt"
        path.write_text("not a database " * 100)
        done = subprocess.run([sys.executable, "workflow_cli.py", "--db", str(path), "--list"],
                              cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)
        self.assertIn("can't be used as a workflow database", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_backup_can_be_restored(self):
        run = DispositionAgent().run(EXAMPLES["swap"])
        self.store.save(run)
        backup = Path(self.temp.name) / "backup.sqlite3"
        self.store.backup(str(backup))
        restored = WorkflowStore(str(backup)).load(run.run_id)
        self.assertEqual(restored.snapshot(), run.snapshot())
        with self.assertRaises(ValueError):
            self.store.backup(str(backup))

    def test_changed_engine_version_is_not_silently_reinterpreted(self):
        snapshot = DispositionAgent().run(EXAMPLES["variant"]).snapshot()
        snapshot["engine_version"] = "old"
        with self.assertRaises(ValueError):
            AgentRun.restore(snapshot)


class Identity(unittest.TestCase):
    claims = {"is_logged_in": True, "email_verified": True, "email": "kim@example.test",
              "sub": "account-1", "iss": "https://identity.example.test", "exp": time.time() + 3600}

    def test_required_auth_fails_closed_and_enforces_roles(self):
        with patch.dict(os.environ, {"VP_AUTH_REQUIRED": "true", "VP_REVIEWERS": "kim@example.test",
                                     "VP_APPROVERS": "lee@example.test"}):
            run = DispositionAgent().run(EXAMPLES["variant"])
            with self.assertRaises(PermissionError):
                answer_inspection(run)
            reviewer = actor_from_claims(self.claims)
            answer_inspection(run, reviewer)
            with self.assertRaises(PermissionError):
                run.release(reviewer)
            approver = actor_from_claims({**self.claims, "email": "lee@example.test", "sub": "account-2"})
            released = run.release(approver)
            self.assertEqual(released["approval_identity"], "OIDC")
            self.assertEqual(released["released_by"], "lee@example.test")

    def test_unverified_identity_is_refused(self):
        for change in ({"is_logged_in": False}, {"email_verified": False}, {"sub": ""}, {"iss": ""}, {"exp": 0}):
            with self.assertRaises(PermissionError):
                actor_from_claims({**self.claims, **change})

    def test_expiry_is_checked_again_when_answering_and_configuration_fails_closed(self):
        with patch.dict(os.environ, {"VP_REVIEWERS": "kim@example.test", "VP_AUTH_REQUIRED": "true"}):
            actor = replace(actor_from_claims(self.claims), expires_at=0)
            with self.assertRaises(PermissionError):
                answer_inspection(DispositionAgent().run(EXAMPLES["variant"]), actor)
        with patch.dict(os.environ, {"VP_AUTH_REQUIRED": "tru"}), self.assertRaises(ValueError):
            auth_required()

    def test_provider_identity_is_parsed_not_substring_matched(self):
        self.assertTrue(OpenAICompatibleBackend("m", base_url="https://api.openai.com/v1").use_responses)
        self.assertFalse(OpenAICompatibleBackend("m", base_url="https://api.openai.com.example.test/v1").use_responses)
        for url in ("http://remote.example.test/v1", "file:///tmp/model", "https://user:pass@api.openai.com/v1"):
            with self.assertRaises(ValueError):
                OpenAICompatibleBackend("m", base_url=url)
        for timeout in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                OpenAICompatibleBackend("m", timeout=timeout)
