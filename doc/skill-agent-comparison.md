# Why the skill agent is the stronger design

The lab scores three shop-support agents on the scripted model: one ReAct loop, a supervisor with specialist agents, and a skill agent that loads `SKILL.md` only when a question matches.

All three can look up an order and quote a refund. The skill agent is the only one that loads a written procedure first, cites the workflow or policy id from that file, and still skips the load when the question needs no skill.

## How to reproduce

From the project root, with the offline model:

```powershell
$env:AGENTIC_LAB_OFFLINE='1'
.\.venv\Scripts\python.exe -m pytest -q --tb=line
.\.venv\Scripts\python.exe -m agentic_lab eval --local-only
```

`pytest` covers refund rules, skill loading, the local eval, and the prompt loop. `eval --local-only` scores the nine cases in `agentic_lab/evals.py` and uploads nothing.

## Results

`pytest`: 11 passed.

Local eval: 9/9 passed. Each case belongs to one architecture.

| Case | Agent | Answer | Tools | Trajectory |
| --- | --- | --- | --- | --- |
| `react-order-status` | ReAct | pass | pass | pass |
| `react-stock` | ReAct | pass | pass | pass |
| `react-missing-order` | ReAct | pass | pass | pass |
| `react-arithmetic` | ReAct | pass | pass | pass |
| `multi-stock-and-status` | multi | pass | pass | pass |
| `multi-refund` | multi | pass | pass | pass |
| `skill-order-status` | skill | pass | pass | pass |
| `skill-refund` | skill | pass | pass | pass |
| `skill-ignores-unrelated` | skill | pass | pass | pass |

Those cases do not rank the agents against each other. The comparison below asks all three the same questions.

## Same questions, three agents

| Question | ReAct | Multi-agent | Skill agent |
| --- | --- | --- | --- |
| Status of `ORD-1001` | `get_order` → shipped, Wireless Mouse | `orders_specialist` → same facts | `read_skill` → `get_order` → same facts, plus `ORDER-STATUS-2026` |
| Refund for `ORD-1003` | `quote_refund` → 22.50 USD, 50% | `orders_specialist` → `billing_specialist` → 22.50 USD, 50% | `read_skill` → `read_skill_file` → `quote_refund` → 22.50 USD, 50%, plus `REFUND-RULES-2026` |
| What is 2 + 2? | `4`, no tools | `4`, no tools | `4`, no tools |

`ORDER-STATUS-2026` lives in `skills/order-status/SKILL.md`. `REFUND-RULES-2026` lives in `skills/refund-policy/references/refund-rules.md`. Neither id is in the system prompt. A passing skill answer has to come from those files.

`skill-refund` requires this tool order: `read_skill` for `refund-policy`, then `read_skill_file` on `references/refund-rules.md`, then `quote_refund` for `ORD-1003`. The reply must contain `REFUND-RULES-2026`, `22.50`, and `50%`.

`skill-ignores-unrelated` fails if `2 + 2` loads a skill.

## What the skill design buys

**The procedure stays out of the prompt until the question matches it.** The skill system prompt lists names and one-line descriptions. A refund opens `refund-policy`, then the rules file, then `quote_refund`. Arithmetic loads nothing. The ReAct prompt carries every tool instruction on every turn. The supervisor always has three specialists wired in code, and a refund pays for two specialist loops even though `quote_refund` already returns the amount and the rule.

**A new capability is a folder.** `order-status` and `refund-policy` are markdown plus an optional reference file. Another procedure is another `SKILL.md`. The ReAct prompt has to grow. The multi-agent graph needs a new specialist, a new prompt, and a new routing rule. `langsmith-loop` is marked `agent: loop`, so the shop skill list leaves it out.

**The written policy is the source of the answer.** ReAct and the billing specialist can return 22.50 from the catalog tool. They never see the policy id, so the reply cannot show which written rule applied. `read_skill_file` also refuses paths that leave the skill directory.

The scores do not say the skill agent is more accurate at order lookup. On this scripted model every architecture passes its own cases. The difference the tests lock in is that policy, workflow ids, and extra context stay outside the prompt until the question needs them.
