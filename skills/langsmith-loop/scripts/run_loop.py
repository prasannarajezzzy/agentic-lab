"""Run the langsmith-loop skill against the existing ReAct agent.

Each round scores the question set. A failed round adds one instruction from
references/revision-rules.md. The loop stops when every case passes, or after
four rounds.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from langchain_core.messages import HumanMessage  # noqa: E402

from agentic_lab.agents import build_react_agent, run_agent  # noqa: E402
from agentic_lab.config import load_environment, message_text  # noqa: E402
from agentic_lab.evals import (  # noqa: E402
    score_calls,
    score_contains,
    trajectory_evaluator,
    trajectory_from_calls,
)
from agentic_lab.model import ScriptedChatModel, make_model  # noqa: E402
from agentic_lab.skills_loader import read_skill_body, read_skill_resource  # noqa: E402

MAX_ROUNDS = 4
DATASET_NAME = "agentic-lab-langsmith-loop"
SKILL_NAME = "langsmith-loop"
STARTER_PROMPT = "You are a shop assistant. Answer from memory in one short sentence."

CASES: list[dict[str, Any]] = [
    {
        "name": "tuned-order-status",
        "inputs": {"question": "What is the status of order ORD-1001?"},
        "outputs": {
            "must_contain": ["ORD-1001", "shipped", "Wireless Mouse"],
            "calls": [{"name": "get_order", "args": {"order_id": "ORD-1001"}}],
        },
    },
    {
        "name": "tuned-stock",
        "inputs": {"question": "How many USB-C hubs are in stock?"},
        "outputs": {
            "must_contain": ["SKU-HUB", "0 in stock"],
            "calls": [{"name": "lookup_product", "args": {"sku": "SKU-HUB"}}],
        },
    },
    {
        "name": "tuned-missing-order",
        "inputs": {"question": "What is the status of order ORD-9999?"},
        "outputs": {
            "must_contain": ["ORD-9999", "not found"],
            "calls": [{"name": "get_order", "args": {"order_id": "ORD-9999"}}],
        },
    },
    {
        "name": "tuned-arithmetic",
        "inputs": {"question": "What is 2 + 2?"},
        "outputs": {"must_contain": ["4"], "calls": []},
    },
]


@dataclass(frozen=True)
class Revision:
    name: str
    cases: tuple[str, ...]
    instruction: str


def run_loop() -> dict[str, Any]:
    """Score, revise, and repeat. Returns the round history and final prompt."""
    body, rules, cases_text = load_skill()
    revisions = parse_revisions(rules)
    prompt = STARTER_PROMPT
    added: str | None = None
    history: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    passed = False
    for round_index in range(MAX_ROUNDS):
        rows = score_prompt(prompt)
        passed_count = sum(1 for row in rows if row["passed"])
        history.append(
            {
                "round": len(history) + 1,
                "added": added,
                "prompt": prompt,
                "passed": passed_count,
                "total": len(rows),
                "failures": [row["name"] for row in rows if not row["passed"]],
                "rows": rows,
            }
        )
        passed = passed_count == len(rows) and bool(rows)
        if passed or round_index == MAX_ROUNDS - 1:
            break
        if _scripted():
            proposed = prompt
        else:
            try:
                proposed = _ask_model(prompt, rows, body, rules, cases_text)
            except Exception:
                proposed = prompt
        prompt, added = accept_revision(prompt, proposed, rows, revisions)
    report = format_loop_report(history, prompt, passed)
    return {
        "prompt": prompt,
        "passed": passed,
        "history": history,
        "report": report,
        "round": len(history),
    }


def score_prompt(prompt: str) -> list[dict[str, Any]]:
    """Ask the ReAct agent every question under this system prompt."""
    agent = build_react_agent(model=make_model("tuned"), system_prompt=prompt)
    rows: list[dict[str, Any]] = []
    for case in CASES:
        result = run_agent(agent, case["inputs"]["question"], run_name=case["name"])
        output = {
            "answer": result["answer"],
            "calls": result["calls"],
            "tools": result["tools"],
            "trajectory": trajectory_from_calls(
                case["inputs"]["question"], result["calls"], result["answer"]
            ),
        }
        reference = _reference(case)
        contain = score_contains(output, reference)
        calls = score_calls(output, reference)
        trajectory = trajectory_evaluator(outputs=output, reference_outputs=reference)
        rows.append(
            {
                "name": case["name"],
                "answer": output["answer"],
                "tools": output["tools"],
                "must_contain": contain,
                "tool_calls": calls,
                "trajectory_superset": trajectory,
                "passed": all(
                    item["score"] == 1.0 for item in (contain, calls, trajectory)
                ),
            }
        )
    return rows


def load_skill() -> tuple[str, str, str]:
    body = read_skill_body(SKILL_NAME)
    rules = read_skill_resource(SKILL_NAME, "references/revision-rules.md")
    cases = read_skill_resource(SKILL_NAME, "references/cases.md")
    for label, text in (("skill", body), ("rules", rules), ("cases", cases)):
        if text.startswith("Unknown skill") or text.startswith("That file"):
            raise RuntimeError(f"langsmith-loop {label} could not be loaded: {text}")
    return body, rules, cases


def parse_revisions(text: str) -> list[Revision]:
    revisions: list[Revision] = []
    for block in re.split(r"(?m)^## ", text)[1:]:
        lines = block.strip().splitlines()
        name = lines[0].strip()
        case_names: tuple[str, ...] = ()
        instruction = ""
        for line in lines[1:]:
            if line.startswith("cases:"):
                case_names = tuple(
                    part.strip()
                    for part in line.split(":", 1)[1].split(",")
                    if part.strip()
                )
            elif line.startswith("instruction:"):
                instruction = line.split(":", 1)[1].strip()
        if name and case_names and instruction:
            revisions.append(Revision(name, case_names, instruction))
    if not revisions:
        raise ValueError("langsmith-loop revision rules did not contain any instructions.")
    return revisions


def accept_revision(
    previous: str,
    proposed: str,
    rows: list[dict[str, Any]],
    revisions: list[Revision],
) -> tuple[str, str | None]:
    text = (proposed or previous).strip() or previous
    for revision in revisions:
        if revision.instruction in previous and revision.instruction not in text:
            text = text.rstrip() + "\n" + revision.instruction
    nxt = next_instruction(previous, rows, revisions)
    if nxt and nxt not in text:
        text = text.rstrip() + "\n" + nxt
    return text, nxt


def next_instruction(
    prompt: str,
    rows: list[dict[str, Any]],
    revisions: list[Revision],
) -> str | None:
    failed = {row["name"] for row in rows if not row["passed"]}
    for revision in revisions:
        if revision.instruction in prompt:
            continue
        if failed.intersection(revision.cases):
            return revision.instruction
    return None


def format_loop_report(history: list[dict[str, Any]], prompt: str, passed: bool) -> str:
    lines = [f"Skill {SKILL_NAME} on the ReAct agent"]
    for item in history:
        if item.get("added"):
            lines.append(f"added: {item['added']}")
        lines.append(f"round {item['round']}: {item['passed']}/{item['total']} passed")
        for row in item["rows"]:
            if row["passed"]:
                continue
            tools = ", ".join(row["tools"]) or "(none)"
            lines.append(f"  {row['name']} tools={tools}: {_failure_note(row)}")
    lines.append("every case passed" if passed else "stopped with failures")
    lines.append("Final prompt:")
    lines.append(prompt)
    return "\n".join(lines)


def run_langsmith(prompt: str, *, rounds: int, passed: bool) -> str:
    """Upload the question set if needed and score the final prompt once."""
    from langsmith import Client

    client = Client()
    dataset = _sync_dataset(client)
    status = "every case passed" if passed else "stopped with failures"
    results = client.evaluate(
        _langsmith_target(prompt),
        data=dataset.name,
        evaluators=[_must_contain, _tool_calls, _trajectory],
        experiment_prefix="langsmith-loop",
        description=f"ReAct prompt after {rounds} rounds of langsmith-loop. {status}",
        max_concurrency=_max_concurrency(),
        metadata={"rounds": rounds, "passed": passed, "prompt": prompt},
    )
    name = getattr(results, "experiment_name", None) or DATASET_NAME
    return f"LangSmith experiment: {name}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="langsmith-loop")
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="Skip the LangSmith upload and experiment",
    )
    args = parser.parse_args(argv)
    tracing = load_environment()
    result = run_loop()
    print(result["report"])
    failed = not result["passed"]
    if args.local_only:
        return 1 if failed else 0
    if not tracing:
        print("LangSmith tracing is off. Add LANGSMITH_API_KEY to .env to upload the experiment.")
        return 1 if failed else 0
    from agentic_lab.evals import safe_langsmith_error

    try:
        print(
            run_langsmith(
                result["prompt"],
                rounds=result["round"],
                passed=result["passed"],
            )
        )
    except Exception as exc:
        print("LangSmith experiment failed.")
        print(safe_langsmith_error(exc))
        return 1
    return 1 if failed else 0


def _langsmith_target(prompt: str):
    def target(inputs: dict[str, Any]) -> dict[str, Any]:
        result = run_agent(
            build_react_agent(model=make_model("tuned"), system_prompt=prompt),
            inputs["question"],
            run_name="langsmith-loop",
        )
        return {
            "answer": result["answer"],
            "calls": result["calls"],
            "tools": result["tools"],
            "trajectory": trajectory_from_calls(
                inputs["question"], result["calls"], result["answer"]
            ),
        }

    return target


def _must_contain(**kwargs: Any) -> dict[str, Any]:
    from agentic_lab.evals import must_contain_evaluator

    return must_contain_evaluator(**kwargs)


def _tool_calls(**kwargs: Any) -> dict[str, Any]:
    from agentic_lab.evals import tool_call_evaluator

    return tool_call_evaluator(**kwargs)


def _trajectory(**kwargs: Any) -> dict[str, Any]:
    return trajectory_evaluator(**kwargs)


def _ask_model(
    previous: str,
    rows: list[dict[str, Any]],
    body: str,
    rules: str,
    cases: str,
) -> str:
    failures = [
        f"{row['name']}: {_failure_note(row)}"
        for row in rows
        if not row["passed"]
    ]
    message = (
        f"{body}\n\n{cases}\n\n{rules}\n\n"
        f"Current system prompt:\n{previous}\n\n"
        f"Failures this round:\n" + ("\n".join(failures) or "none") + "\n\n"
        "Return only the next system prompt. Add one missing instruction. "
        "Keep every instruction that is already in the prompt."
    )
    reply = make_model("react").invoke([HumanMessage(content=message)])
    return _strip_fences(message_text(reply))


def _scripted() -> bool:
    return isinstance(make_model("react"), ScriptedChatModel)


def _strip_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z]*\n", "", stripped)
        stripped = re.sub(r"\n```$", "", stripped)
    return stripped.strip()


def _reference(case: dict[str, Any]) -> dict[str, Any]:
    outputs = dict(case["outputs"])
    outputs["trajectory"] = trajectory_from_calls(
        case["inputs"]["question"],
        outputs.get("calls", []),
        "reference",
    )
    return outputs


def _failure_note(row: dict[str, Any]) -> str:
    notes: list[str] = []
    for name in ("must_contain", "tool_calls", "trajectory_superset"):
        if row[name]["score"] == 1.0:
            continue
        comment = str(row[name].get("comment") or "").strip()
        notes.append(comment or name)
    return " | ".join(notes)


def _dataset_name() -> str:
    return os.environ.get("LANGSMITH_LOOP_DATASET", DATASET_NAME)


def _max_concurrency() -> int:
    raw = os.environ.get("EVAL_MAX_CONCURRENCY", "2").strip() or "2"
    try:
        return max(1, int(raw))
    except ValueError:
        return 2


def _sync_dataset(client: Any) -> Any:
    from langsmith.utils import LangSmithNotFoundError

    try:
        dataset = client.read_dataset(dataset_name=_dataset_name())
    except LangSmithNotFoundError:
        dataset = client.create_dataset(
            dataset_name=_dataset_name(),
            description="Question set for the langsmith-loop skill.",
        )
    existing = list(client.list_examples(dataset_id=dataset.id))
    if existing:
        return dataset
    examples = [
        {"inputs": case["inputs"], "outputs": _reference(case)}
        for case in CASES
    ]
    try:
        client.create_examples(dataset_id=dataset.id, examples=examples)
    except TypeError:
        client.create_examples(
            dataset_id=dataset.id,
            inputs=[example["inputs"] for example in examples],
            outputs=[example["outputs"] for example in examples],
        )
    return dataset


if __name__ == "__main__":
    sys.exit(main())
