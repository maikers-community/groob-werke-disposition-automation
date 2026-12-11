"""Run the disposition agent in the terminal.

python agent_cli.py --example variant    one part, step by step
python agent_cli.py --inbox 25           a queue of requests, sorted by result

If a language model is set up (see .env.example), --example uses it. --inbox stays offline unless you add --live,
because a queue means many calls to the model.
"""
import argparse
import textwrap

from agent import (NOTE, OUTCOME_LABELS, DispositionAgent, LLMBackend, OfflineBackend, backend_from_settings,
                   run_inbox, sample_inbox)

_PLATE = {"length_mm": 120.0, "width_mm": 80.0, "height_mm": 15.0, "bore_depth_mm": 15.0,
          "material_grade": "AL6061", "tolerance_class": "ISO2768-m"}
EXAMPLES = {
    "duplicate": {**_PLATE, "bore_diameter_mm": 10.0},
    "variant": {**_PLATE, "bore_diameter_mm": 14.0, "tolerance_class": "IT7"},
    "swap": {**_PLATE, "bore_diameter_mm": 12.0, "material_grade": "STEEL-1.4301"},
    "new": {"length_mm": 450.0, "width_mm": 320.0, "height_mm": 110.0, "bore_diameter_mm": 65.0,
            "bore_depth_mm": 90.0, "material_grade": "STEEL-C45", "tolerance_class": "IT6"},
}


def wrap(text: str, indent: str = "   ") -> str:
    return textwrap.fill(text, 96, initial_indent=indent, subsequent_indent=" " * len(indent))


def show_example(name: str, backend: LLMBackend) -> None:
    agent = DispositionAgent(backend)
    run = agent.start(EXAMPLES[name])
    p = run.part
    print(backend.label)
    print(f"New part: {p['length_mm']:g} x {p['width_mm']:g} x {p['height_mm']:g} mm, bore {p['bore_diameter_mm']:g} mm, "
          f"{p['bore_depth_mm']:g} mm deep, {p['material_grade']}, {p['tolerance_class']}\n")
    for s in agent.stream(run):
        if s.tool == NOTE:
            print(wrap(s.summary, "!! ") + "\n")
            continue
        print(f"{s.number}. {s.tool}  ({s.duration_ms:g} ms)")
        if s.thought:
            print(wrap(s.thought))
        print(wrap("-> " + s.summary) + "\n")
    print(f"RESULT: {OUTCOME_LABELS[run.outcome]}  ({run.mode})")
    print(wrap(run.explanation))
    waiting = [d for d in run.inbox if d.answer is None]
    if waiting:
        print("\nQUESTIONS FOR A PERSON")
        for d in waiting:
            print(wrap(d.question, " - "))
            print(wrap(f"Why: {d.reason}"))
            print(wrap("Options: " + " | ".join(o["label"] for o in d.options)))


def show_inbox(n: int, backend: LLMBackend) -> None:
    result = run_inbox(sample_inbox(n), backend)
    print(backend.label)
    print(f"{result['total']} made-up requests worked through in {result['seconds']:.2f} s\n")
    for key, label in OUTCOME_LABELS.items():
        items = [i for i in result["items"] if i["outcome"] == key]
        if not items:
            continue
        print(f"{label.upper()}: {len(items)}")
        for i in items:
            print(wrap(f"{i['request_id']}  {i['title']}. {i['explanation']}", "  "))
            for q in i["questions"]:
                print(f"           ? {q}")
        print()
    print(f"{result['open_questions']} questions wait for a person. Nothing was released.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the VariantPilot disposition agent.")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--example", choices=list(EXAMPLES), help="work through one part, step by step")
    what.add_argument("--inbox", type=int, metavar="N", help="work through N made-up requests")
    how = parser.add_mutually_exclusive_group()
    how.add_argument("--offline", action="store_true", help="don't use the language model, even if one is set up")
    how.add_argument("--live", action="store_true", help="use the language model for --inbox too")
    args = parser.parse_args()
    if args.inbox is not None and not 1 <= args.inbox <= 1000:
        parser.error("--inbox takes a number from 1 to 1000")
    backend = OfflineBackend() if args.offline or (args.inbox and not args.live) else backend_from_settings()
    if args.live and isinstance(backend, OfflineBackend):
        parser.error("no language model is set up, see .env.example")
    if args.example:
        show_example(args.example, backend)
    else:
        show_inbox(args.inbox, backend)


if __name__ == "__main__":
    main()
