"""Local and LangSmith evaluations for the three agents.

Each case checks two things:

- must_contain: phrases the final answer has to include
- calls: the ordered tool calls, with arguments for domain tools

A third check uses agentevals trajectory superset match, which passes when
the run calls at least the reference tools.
"""

from __future__ import annotations

import json
import os
from typing import Any

from agentic_lab.agents import build_agent, run_agent
from agentic_lab.config import DATASET_NAME, redact

CASES: list[dict[str, Any]] = [
    {
        "name": "react-order-status",
        "inputs": {
            "agent": "react",
            "question": "What is the status of order ORD-1001?",
        },
        "outputs": {
            "must_contain": ["ORD-1001", "shipped", "Wireless Mouse"],
            "calls": [{"name": "get_order", "args": {"order_id": "ORD-1001"}}],
        },
    },
    {
        "name": "react-stock",
        "inputs": {
            "agent": "react",
            "question": "How many USB-C hubs are in stock?",
        },
        "outputs": {
            "must_contain": ["SKU-HUB", "0 in stock"],
            "calls": [{"name": "lookup_product", "args": {"sku": "SKU-HUB"}}],
        },
    },
    {
        "name": "react-missing-order",
        "inputs": {
            "agent": "react",
            "question": "What is the status of order ORD-9999?",
        },
        "outputs": {
            "must_contain": ["ORD-9999", "not found"],
            "calls": [{"name": "get_order", "args": {"order_id": "ORD-9999"}}],
        },
    },
    {
        "name": "react-arithmetic",
        "inputs": {"agent": "react", "question": "What is 2 + 2?"},
        "outputs": {"must_contain": ["4"], "calls": []},
    },
    {
        "name": "multi-stock-and-status",
        "inputs": {
            "agent": "multi",
            "question": "Is the mechanical keyboard on order ORD-1002 in stock?",
        },
        "outputs": {
            "must_contain": ["processing", "3 in stock"],
            "calls": [
                {"name": "orders_specialist", "args": {}},
                {"name": "catalog_specialist", "args": {}},
            ],
        },
    },
    {
        "name": "multi-refund",
        "inputs": {
            "agent": "multi",
            "question": "What refund would order ORD-1003 receive?",
        },
        "outputs": {
            "must_contain": ["22.50", "50%"],
            "calls": [
                {"name": "orders_specialist", "args": {}},
                {"name": "billing_specialist", "args": {}},
            ],
        },
    },
    {
        "name": "skill-order-status",
        "inputs": {
            "agent": "skill",
            "question": "What is the status of order ORD-1001?",
        },
        "outputs": {
            "must_contain": ["ORDER-STATUS-2026", "shipped"],
            "calls": [
                {"name": "read_skill", "args": {"skill_name": "order-status"}},
                {"name": "get_order", "args": {"order_id": "ORD-1001"}},
            ],
        },
    },
    {
        "name": "skill-refund",
        "inputs": {
            "agent": "skill",
            "question": "What refund would order ORD-1003 receive?",
        },
        "outputs": {
            "must_contain": ["REFUND-RULES-2026", "22.50", "50%"],
            "calls": [
                {"name": "read_skill", "args": {"skill_name": "refund-policy"}},
                {
                    "name": "read_skill_file",
                    "args": {
                        "skill_name": "refund-policy",
                        "resource_path": "references/refund-rules.md",
                    },
                },
                {"name": "quote_refund", "args": {"order_id": "ORD-1003"}},
            ],
        },
    },
    {
        "name": "skill-ignores-unrelated",
        "inputs": {"agent": "skill", "question": "What is 2 + 2?"},
        "outputs": {"must_contain": ["4"], "calls": []},
    },
]


def target(inputs: dict[str, Any]) -> dict[str, Any]:
    """LangSmith target. The example inputs are the agent name and question."""
    result = run_agent(
        build_agent(inputs["agent"]),
        inputs["question"],
        run_name=inputs["agent"],
    )
    return {
        "answer": result["answer"],
        "calls": result["calls"],
        "tools": result["tools"],
        "trajectory": trajectory_from_calls(
            inputs["question"], result["calls"], result["answer"]
        ),
    }


def score_contains(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
    answer = str(outputs.get("answer", "")).lower()
    missing = [
        phrase
        for phrase in reference_outputs.get("must_contain", [])
        if phrase.lower() not in answer
    ]
    return {
        "key": "must_contain",
        "score": 1.0 if not missing else 0.0,
        "comment": "all required phrases present" if not missing else "missing: " + ", ".join(missing),
    }


def score_calls(outputs: dict[str, Any], reference_outputs: dict[str, Any]) -> dict[str, Any]:
    actual = outputs.get("calls", [])
    expected = reference_outputs.get("calls", [])
    ok, comment = _calls_match(actual, expected)
    return {"key": "tool_calls", "score": 1.0 if ok else 0.0, "comment": comment}


def must_contain_evaluator(
    *,
    outputs: dict[str, Any],
    reference_outputs: dict[str, Any],
    **_: Any,
) -> dict[str, Any]:
    return score_contains(outputs, reference_outputs)


def tool_call_evaluator(
    *,
    outputs: dict[str, Any],
    reference_outputs: dict[str, Any],
    **_: Any,
) -> dict[str, Any]:
    return score_calls(outputs, reference_outputs)


def trajectory_evaluator(
    *,
    outputs: dict[str, Any],
    reference_outputs: dict[str, Any],
    **_: Any,
) -> dict[str, Any]:
    """Superset trajectory match from agentevals. Tool arguments are ignored."""
    from agentevals.trajectory.match import create_trajectory_match_evaluator

    evaluator = create_trajectory_match_evaluator(
        trajectory_match_mode="superset",
        tool_args_match_mode="ignore",
    )
    result = evaluator(
        outputs=outputs.get("trajectory", []),
        reference_outputs=reference_outputs.get("trajectory", []),
    )
    score = result.get("score")
    return {
        "key": "trajectory_superset",
        "score": 1.0 if score is True or score == 1 else 0.0,
        "comment": result.get("comment") or "",
    }


def run_local() -> list[dict[str, Any]]:
    """Score every case in-process. This does not upload anything."""
    rows: list[dict[str, Any]] = []
    for case in CASES:
        output = target(case["inputs"])
        reference = _reference(case)
        contain = score_contains(output, reference)
        calls = score_calls(output, reference)
        trajectory = trajectory_evaluator(outputs=output, reference_outputs=reference)
        rows.append(
            {
                "name": case["name"],
                "agent": case["inputs"]["agent"],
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


def run_langsmith() -> str:
    """Upload the dataset if needed and run a LangSmith experiment. Returns a summary."""
    from langsmith import Client

    client = Client()
    dataset = _sync_dataset(client)
    results = client.evaluate(
        target,
        data=dataset.name,
        evaluators=[
            must_contain_evaluator,
            tool_call_evaluator,
            trajectory_evaluator,
        ],
        experiment_prefix="agentic-lab",
        description="ReAct, multi-agent, and skill-agent support desk.",
        max_concurrency=_max_concurrency(),
        metadata={
            "models": os.environ.get("AGENT_MODEL", "scripted-support"),
            "tools": [
                "get_order",
                "lookup_product",
                "quote_refund",
                "read_skill",
                "read_skill_file",
                "orders_specialist",
                "catalog_specialist",
                "billing_specialist",
            ],
        },
    )
    name = getattr(results, "experiment_name", None) or DATASET_NAME
    return f"LangSmith experiment: {name}"


def format_report(rows: list[dict[str, Any]]) -> str:
    lines = [f"{'case':<25} {'agent':<7} {'answer':<8} {'tools':<8} trajectory"]
    for row in rows:
        lines.append(
            f"{row['name']:<25} {row['agent']:<7} "
            f"{_mark(row['must_contain']):<8} {_mark(row['tool_calls']):<8} "
            f"{_mark(row['trajectory_superset'])}"
        )
        if not row["passed"]:
            lines.append(f"  answer: {row['answer']}")
            lines.append(f"  tools: {row['tools']}")
            lines.append(f"  notes: {_notes(row)}")
    passed = sum(1 for row in rows if row["passed"])
    lines.append(f"{passed}/{len(rows)} cases passed")
    return "\n".join(lines)


def trajectory_from_calls(
    question: str,
    calls: list[dict[str, Any]],
    answer: str,
) -> list[dict[str, Any]]:
    """OpenAI-style messages so agentevals can compare tool trajectories."""
    messages: list[dict[str, Any]] = [{"role": "user", "content": question}]
    for index, call in enumerate(calls):
        call_id = f"call_{index}"
        messages.append(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": json.dumps(call.get("args") or {}),
                        },
                    }
                ],
            }
        )
        messages.append(
            {
                "role": "tool",
                "tool_call_id": call_id,
                "name": call["name"],
                "content": "observed",
            }
        )
    messages.append({"role": "assistant", "content": answer})
    return messages


def _dataset_name() -> str:
    return os.environ.get("LANGSMITH_DATASET", DATASET_NAME)


def _max_concurrency() -> int:
    raw = os.environ.get("EVAL_MAX_CONCURRENCY", "2").strip() or "2"
    try:
        return max(1, int(raw))
    except ValueError:
        return 2


def _reference(case: dict[str, Any]) -> dict[str, Any]:
    outputs = dict(case["outputs"])
    outputs["trajectory"] = trajectory_from_calls(
        case["inputs"]["question"],
        outputs.get("calls", []),
        "reference",
    )
    return outputs


def _calls_match(
    actual: list[dict[str, Any]],
    expected: list[dict[str, Any]],
) -> tuple[bool, str]:
    if len(actual) != len(expected):
        return False, f"expected {len(expected)} calls, got {len(actual)}: {actual}"
    for index, (got, want) in enumerate(zip(actual, expected)):
        if got.get("name") != want.get("name"):
            return False, f"call {index}: expected {want.get('name')}, got {got.get('name')}"
        for key, value in (want.get("args") or {}).items():
            if (got.get("args") or {}).get(key) != value:
                return (
                    False,
                    f"call {index} {got.get('name')}: expected {key}={value}, "
                    f"got {(got.get('args') or {}).get(key)}",
                )
    return True, "tool calls match"


def _sync_dataset(client: Any) -> Any:
    from langsmith.utils import LangSmithNotFoundError

    try:
        dataset = client.read_dataset(dataset_name=_dataset_name())
    except LangSmithNotFoundError:
        dataset = client.create_dataset(
            dataset_name=_dataset_name(),
            description="Support-desk cases for the ReAct, multi-agent, and skill agents.",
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


def _mark(result: dict[str, Any]) -> str:
    return "pass" if result["score"] == 1.0 else "fail"


def _notes(row: dict[str, Any]) -> str:
    return " | ".join(
        row[name]["comment"]
        for name in ("must_contain", "tool_calls", "trajectory_superset")
        if row[name]["score"] != 1.0
    )


def safe_langsmith_error(exc: Exception) -> str:
    return redact(f"{type(exc).__name__}: {exc}")
