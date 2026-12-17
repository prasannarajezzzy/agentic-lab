import importlib.util
import os
import sys

from agentic_lab.config import SKILLS_DIR
from agentic_lab.skills_loader import skill_system_prompt


def _load_loop():
    name = "langsmith_loop"
    loaded = sys.modules.get(name)
    if loaded is not None:
        return loaded
    path = SKILLS_DIR / "langsmith-loop" / "scripts" / "run_loop.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_shop_prompt_leaves_the_loop_skill_out():
    prompt = skill_system_prompt()
    assert "order-status" in prompt
    assert "refund-policy" in prompt
    assert "langsmith-loop" not in prompt


def test_skill_lists_every_question_and_revision():
    loop = _load_loop()
    _body, rules, cases = loop.load_skill()
    revisions = loop.parse_revisions(rules)
    covered = {name for revision in revisions for name in revision.cases}
    assert covered == {case["name"] for case in loop.CASES}
    for case in loop.CASES:
        assert case["name"] in cases
        assert case["inputs"]["question"] in cases
    for revision in revisions:
        assert revision.instruction not in loop.STARTER_PROMPT


def test_starter_prompt_fails_every_case():
    os.environ["LANGSMITH_TRACING"] = "false"
    loop = _load_loop()
    rows = loop.score_prompt(loop.STARTER_PROMPT)
    assert [row["name"] for row in rows if not row["passed"]] == [
        case["name"] for case in loop.CASES
    ]


def test_skill_rewrites_the_prompt_until_every_case_passes():
    os.environ["LANGSMITH_TRACING"] = "false"
    loop = _load_loop()
    result = loop.run_loop()
    revisions = loop.parse_revisions(loop.load_skill()[1])
    assert result["passed"] is True
    assert "every case passed" in result["report"]
    assert "ReAct agent" in result["report"]
    assert [item["failures"] for item in result["history"]] == [
        [case["name"] for case in loop.CASES],
        ["tuned-stock", "tuned-arithmetic"],
        ["tuned-arithmetic"],
        [],
    ]
    assert [item["added"] for item in result["history"]] == [
        None,
        revisions[0].instruction,
        revisions[1].instruction,
        revisions[2].instruction,
    ]
    for revision in revisions:
        assert revision.instruction in result["prompt"]
