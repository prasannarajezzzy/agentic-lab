"""Command line: demo the three agents, or score them."""

from __future__ import annotations

import argparse
import os
import sys

from agentic_lab.config import load_environment, redact

DEMOS = [
    ("react", "What is the status of order ORD-1001?"),
    ("multi", "Is the mechanical keyboard on order ORD-1002 in stock?"),
    ("skill", "What refund would order ORD-1003 receive?"),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentic-lab")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("demo", help="Run one question on each agent")
    sub.add_parser("compare", help="Ask every agent the same questions and compare them")
    evaluate = sub.add_parser("eval", help="Score the dataset locally and in LangSmith")
    evaluate.add_argument(
        "--local-only",
        action="store_true",
        help="Skip the LangSmith upload and experiment",
    )
    args = parser.parse_args(argv)

    tracing = load_environment()
    if args.command == "demo":
        return demo(tracing)
    if args.command == "compare":
        return compare_command()
    return evaluate_command(local_only=args.local_only, tracing=tracing)


def demo(tracing: bool) -> int:
    from agentic_lab.agents import build_agent, run_agent

    print(f"LangSmith project: {os.environ.get('LANGSMITH_PROJECT', 'agentic-lab')}")
    print(f"Model: {os.environ.get('AGENT_MODEL', 'scripted-support')}")
    print(f"Tracing: {'on' if tracing else 'off'}")
    for kind, question in DEMOS:
        result = run_agent(build_agent(kind), question, run_name=f"demo-{kind}")
        print()
        print(f"[{kind}] {question}")
        print("tools:", ", ".join(result["tools"]) or "(none)")
        print(result["answer"])
    return 0


def compare_command() -> int:
    from agentic_lab.compare import format_comparison, run_comparison

    print(f"Model: {os.environ.get('AGENT_MODEL', 'scripted-support')}")
    print(f"Tracing: {'on' if os.environ.get('LANGSMITH_TRACING', '').lower() == 'true' else 'off'}")
    print()

    def show(row: dict) -> None:
        tools = ", ".join(row["tools"]) or "(none)"
        print(f"{row['agent']:<6} {row['name']:<22} tools: {tools}", flush=True)

    rows = run_comparison(on_row=show)
    print()
    print(format_comparison(rows))
    failed = sum(1 for row in rows if not row["passed"])
    return 1 if failed else 0


def evaluate_command(*, local_only: bool, tracing: bool) -> int:
    from agentic_lab.evals import format_report, run_langsmith, run_local, safe_langsmith_error

    rows = run_local()
    print(format_report(rows))
    failed = sum(1 for row in rows if not row["passed"])
    if local_only:
        return 1 if failed else 0
    if not tracing:
        print("LangSmith tracing is off. Add LANGSMITH_API_KEY to .env to upload the experiment.")
        return 1 if failed else 0
    try:
        print(run_langsmith())
        project = os.environ.get("LANGSMITH_PROJECT", "agentic-lab")
        print(f"Open project '{project}' in LangSmith to compare runs.")
    except Exception as exc:
        print("LangSmith experiment failed.")
        print(safe_langsmith_error(exc))
        return 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
