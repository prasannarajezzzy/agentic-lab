import os

from agentic_lab.catalog import ORDERS, Order, decide_refund, money
from agentic_lab.catalog import RULE_ELECTRONICS, RULE_PROCESSING, RULE_WINDOW
from agentic_lab.config import SKILLS_DIR
from agentic_lab.evals import run_local
from agentic_lab.skills_loader import read_skill_resource, skill_system_prompt
from agentic_lab.tools import get_order, quote_refund


def test_refund_rules_match_the_three_orders():
    full, window = decide_refund(ORDERS["ORD-1001"])
    processing, processing_rule = decide_refund(ORDERS["ORD-1002"])
    half, electronics = decide_refund(ORDERS["ORD-1003"])

    assert (money(full), window) == ("29.00", RULE_WINDOW)
    assert (money(processing), processing_rule) == ("89.00", RULE_PROCESSING)
    assert (money(half), electronics) == ("22.50", RULE_ELECTRONICS)


def test_final_sale_is_not_refundable():
    order = Order(
        "ORD-9", "Test", "SKU-MOUSE", "Wireless Mouse",
        "delivered", 10.0, 1, "electronics", True,
    )
    amount, rule = decide_refund(order)
    assert amount == 0.0
    assert "not refundable" in rule


def test_policy_file_contains_the_tool_rules():
    text = (SKILLS_DIR / "refund-policy" / "references" / "refund-rules.md").read_text(
        encoding="utf-8"
    )
    for sentence in (RULE_WINDOW, RULE_PROCESSING, RULE_ELECTRONICS):
        assert sentence in text
    assert "REFUND-RULES-2026" in text
    assert "REFUND-RULES-2026" not in quote_refund.invoke({"order_id": "ORD-1003"})


def test_skill_prompt_is_metadata_only():
    prompt = skill_system_prompt()
    assert "order-status" in prompt
    assert "refund-policy" in prompt
    assert "ORDER-STATUS-2026" not in prompt
    assert "REFUND-RULES-2026" not in prompt


def test_skill_resource_rejects_path_traversal():
    leaked = read_skill_resource("refund-policy", "../order-status/SKILL.md")
    assert "not part of the skill" in leaked
    assert "ORDER-STATUS-2026" not in leaked


def test_missing_order_is_explicit():
    assert "not found" in get_order.invoke({"order_id": "ORD-9999"})


def test_local_evaluation_passes_every_case():
    os.environ["LANGSMITH_TRACING"] = "false"
    rows = run_local()
    failed = [row for row in rows if not row["passed"]]
    assert failed == []
    assert {row["agent"] for row in rows} == {"react", "multi", "skill"}
