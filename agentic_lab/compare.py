"""Same questions for every agent.

The cases in evals.py each belong to one architecture, so they cannot rank
the agents. This dataset asks ReAct, the supervisor, and the skill agent the
same questions and scores two things:

- facts: phrases the answer must contain
- grounded: the tool that owns those facts was actually called

A case passes only when both are true. Policy ids are reported, not required,
because only the skill files contain them.
"""

from __future__ import annotations

from typing import Any, Callable

from agentic_lab.agents import build_agent, run_agent
from agentic_lab.config import redact
from agentic_lab.evals import score_contains

AGENTS = ("react", "multi", "skill")

# Each ground_with entry is a set of tool names that can satisfy that fact.
# Every set must be hit. An empty list means the answer must use no tools.
COMPARE_CASES: list[dict[str, Any]] = [
    {
        "name": "order-status",
        "question": "What is the status of order ORD-1001?",
        "must_contain": ["ORD-1001", "shipped", "Wireless Mouse"],
        "ground_with": [["get_order", "orders_specialist"]],
        "cite": ["ORDER-STATUS-2026"],
    },
    {
        "name": "missing-order",
        "question": "What is the status of order ORD-9999?",
        "must_contain": ["ORD-9999", "not found"],
        "ground_with": [["get_order", "orders_specialist"]],
    },
    {
        "name": "hub-stock",
        "question": "How many USB-C hubs are in stock?",
        "must_contain": ["SKU-HUB", "0 in stock"],
        "ground_with": [["lookup_product", "catalog_specialist"]],
    },
    {
        "name": "keyboard-and-order",
        "question": "Is the mechanical keyboard on order ORD-1002 in stock?",
        "must_contain": ["processing", "3 in stock"],
        "ground_with": [
            ["get_order", "orders_specialist"],
            ["lookup_product", "catalog_specialist"],
        ],
    },
    {
        "name": "refund-delivered",
        "question": "What refund would order ORD-1003 receive?",
        "must_contain": ["22.50", "50%"],
        "ground_with": [["quote_refund", "billing_specialist"]],
        "cite": ["REFUND-RULES-2026"],
    },
    {
        "name": "refund-processing",
        "question": "Can I cancel order ORD-1002 for a refund?",
        "must_contain": ["89.00", "full refund"],
        "ground_with": [["quote_refund", "billing_specialist"]],
        "cite": ["REFUND-RULES-2026"],
    },
    {
        "name": "arithmetic",
        "question": "What is 2 + 2?",
        "must_contain": ["4"],
        "ground_with": [],
    },
]


def run_comparison(
    on_row: Callable[[dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    """Run every shared case on every agent. One agent is built once and reused."""
    agents = {kind: build_agent(kind) for kind in AGENTS}
    rows: list[dict[str, Any]] = []
    for case in COMPARE_CASES:
        for kind in AGENTS:
            row = _score_one(agents[kind], kind, case)
            rows.append(row)
            if on_row is not None:
                on_row(row)
    return rows


def format_comparison(rows: list[dict[str, Any]]) -> str:
    by_case: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        by_case.setdefault(row["name"], {})[row["agent"]] = row

    lines = [f"{'case':<22} {'react':<10} {'multi':<10} skill"]
    for name, cells in by_case.items():
        lines.append(
            f"{name:<22} "
            f"{_cell(cells['react']):<10} {_cell(cells['multi']):<10} {_cell(cells['skill'])}"
        )

    lines.append("")
    for kind in AGENTS:
        passed = sum(1 for row in rows if row["agent"] == kind and row["passed"])
        total = sum(1 for row in rows if row["agent"] == kind)
        lines.append(f"{kind:<8} {passed}/{total}")

    lines.append("")
    lines.append("Answers")
    for name, cells in by_case.items():
        question = cells["react"]["question"]
        lines.append("")
        lines.append(f"{name}: {question}")
        for kind in AGENTS:
            row = cells[kind]
            tools = ", ".join(row["tools"]) or "(none)"
            lines.append(f"  {kind:<6} {_cell(row):<10} tools: {tools}")
            lines.append(f"         {_one_line(row['answer'])}")
            if row["notes"]:
                lines.append(f"         {row['notes']}")
    return "\n".join(lines)


def _score_one(agent: Any, kind: str, case: dict[str, Any]) -> dict[str, Any]:
    try:
        result = run_agent(agent, case["question"], run_name=f"compare-{kind}-{case['name']}")
    except Exception as exc:
        note = redact(f"{type(exc).__name__}: {exc}")
        return {
            "name": case["name"],
            "agent": kind,
            "question": case["question"],
            "answer": "",
            "tools": [],
            "passed": False,
            "facts": False,
            "grounded": False,
            "cited": [],
            "notes": note,
        }

    facts = score_contains(result, {"must_contain": case["must_contain"]})
    grounded, ground_note = _grounded(result["tools"], case["ground_with"])
    cited = [phrase for phrase in case.get("cite", []) if phrase.lower() in result["answer"].lower()]
    notes: list[str] = []
    if facts["score"] != 1.0:
        notes.append(facts["comment"])
    if not grounded:
        notes.append(ground_note)
    if case.get("cite"):
        missing = [phrase for phrase in case["cite"] if phrase not in cited]
        if missing:
            notes.append("no policy id: " + ", ".join(missing))
        else:
            notes.append("cited " + ", ".join(cited))
    return {
        "name": case["name"],
        "agent": kind,
        "question": case["question"],
        "answer": result["answer"],
        "tools": result["tools"],
        "passed": facts["score"] == 1.0 and grounded,
        "facts": facts["score"] == 1.0,
        "grounded": grounded,
        "cited": cited,
        "notes": " | ".join(notes),
    }


def _grounded(tools: list[str], groups: list[list[str]]) -> tuple[bool, str]:
    """Empty groups mean the question must not call a tool."""
    if not groups:
        if tools:
            return False, "called a tool: " + ", ".join(tools)
        return True, "no tools"
    missing = [
        " or ".join(group)
        for group in groups
        if not any(name in tools for name in group)
    ]
    if missing:
        return False, "missing call: " + "; ".join(missing)
    return True, "grounded"


def _cell(row: dict[str, Any]) -> str:
    if row["passed"]:
        return "pass"
    if row["facts"] and not row["grounded"]:
        return "unguarded"
    if row["grounded"] and not row["facts"]:
        return "wording"
    return "fail"


def _one_line(answer: str, limit: int = 220) -> str:
    text = " ".join(answer.split())
    if len(text) <= limit:
        return text or "(empty)"
    return text[: limit - 3] + "..."
