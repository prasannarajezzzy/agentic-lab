# What this project does

This lab runs the same shop-support work three ways, so we can see which agent architecture fits, and it uses a looping skill to improve an agent from failing evals instead of editing the prompt by hand.

Every agent answers the same kinds of questions: order status, stock, and refunds. The catalog is fixed (`ORD-1001`, `ORD-1002`, `ORD-1003`). The difference is how the agent decides what to call.

```mermaid
flowchart TD
    user[User question]
    user --> react[ReAct agent]
    user --> supervisor[Supervisor]
    user --> skill[Skill agent]
    react --> shop[Order, catalog, and refund tools]
    supervisor --> orders[Orders specialist]
    supervisor --> catalog[Catalog specialist]
    supervisor --> billing[Billing specialist]
    orders --> shop
    catalog --> shop
    billing --> shop
    skill --> files[SKILL.md and reference files]
    skill --> shop
    loop[langsmith-loop] --> react
    loop --> rewrite[Rewrite the system prompt]
    rewrite --> loop
```

Leave `model_name` empty, or set `AGENTIC_LAB_OFFLINE=1`, to run the scripted model. That model follows the trajectories the evals expect, so the comparison does not depend on a live LLM. Set `model_name` in `.env` when you want a real model.

## The three agents

Each agent has its own folder under `agentic_lab/agents/`: `react/`, `multi/`, and `skill/`. Each folder has `prompt.py`, `tool.py`, and `main.py`. LangGraph Studio loads them from `langgraph.json` as `react_agent`, `multi_agent`, and `skill_agent`.

| Agent | Architecture | How a question is handled |
| --- | --- | --- |
| ReAct | One agent, one tool loop | The model calls `get_order`, `lookup_product`, or `quote_refund`, reads the result, and answers. Arithmetic is answered with no tool. |
| Multi-agent | Supervisor plus specialists | The supervisor never calls shop tools. It calls `orders_specialist`, `catalog_specialist`, and `billing_specialist`. Specialists do not talk to each other. |
| Skill | Progressive disclosure | The prompt lists skill names and descriptions only. The agent loads `SKILL.md` with `read_skill`, then a reference file with `read_skill_file`, then the shop tool the skill names. |

Shop skills the skill agent can load:

| Skill | Use when | A passing answer must include |
| --- | --- | --- |
| `order-status` | Order id, shipping, tracking, or delivery | Workflow id `ORDER-STATUS-2026`, from `skills/order-status/SKILL.md` |
| `refund-policy` | Refund, return, cancellation, or money back | Policy id `REFUND-RULES-2026`, from `skills/refund-policy/references/refund-rules.md` |

Those ids are not in the system prompt. A correct skill answer has to come from opening the file.

## Which architecture is better

The nine cases in `agentic_lab/evals.py` do not rank the agents. Each case belongs to one architecture, and on the scripted model all nine pass. The comparison is the same three questions asked of all three agents. The write-up is [skill-agent-comparison.md](skill-agent-comparison.md).

| Question | ReAct | Multi-agent | Skill agent |
| --- | --- | --- | --- |
| Status of `ORD-1001` | `get_order` → shipped, Wireless Mouse | `orders_specialist` → the same facts | `read_skill` → `get_order` → the same facts, plus `ORDER-STATUS-2026` |
| Refund for `ORD-1003` | `quote_refund` → 22.50 USD, 50% | `orders_specialist`, then `billing_specialist` → 22.50 USD, 50% | `read_skill` → rules file → `quote_refund` → 22.50 USD, 50%, plus `REFUND-RULES-2026` |
| What is 2 + 2? | `4`, no tools | `4`, no tools | `4`, no tools |

For this shop, the skill agent is the stronger design. All three can look up an order and quote a refund. The skill agent is the only one that loads a written procedure first, cites the workflow or policy id from that file, and still skips the load when the question needs no skill.

What that design buys:

- **The procedure stays out of the prompt until the question matches it.** ReAct carries every tool instruction on every turn. The supervisor always has three specialists wired in code, and a refund pays for two specialist loops even though `quote_refund` already returns the amount and the rule.
- **A new capability is a folder.** Another procedure is another `SKILL.md`. ReAct has to grow its prompt. The multi-agent graph needs a new specialist, a new prompt, and a new routing rule.
- **The written policy is the source of the answer.** ReAct and the billing specialist can return 22.50 from the catalog tool. They never see the policy id, so the reply cannot show which written rule applied.

The other two shapes are still the right choice for a different constraint:

| Shape | Choose it when |
| --- | --- |
| ReAct | One permission boundary and a handful of tools. Start here. |
| Multi-agent | Specialists must not see each other's tools or credentials. |
| Skill | The policy is longer than the prompt budget, or you must prove the file was read. |

## The looping skill

`skills/langsmith-loop/` automates the prompt side of agent development. It is not a fourth agent. The script runs the existing ReAct agent, scores a small question set, adds one instruction from the failures, and repeats.

```powershell
python skills/langsmith-loop/scripts/run_loop.py --local-only
```

The loop starts from a prompt with no tool instructions, so round 1 fails on purpose. Each failed round may add exactly one sentence from `skills/langsmith-loop/references/revision-rules.md`. Earlier sentences stay. It stops when every case passes, or after 4 rounds.

With the scripted model:

| Round | Result | Instruction added before the round |
| --- | --- | --- |
| 1 | 0/4 | None. Starting prompt has no tool instructions. |
| 2 | 2/4 | Call `get_order` for order status and report the id, item, and status. |
| 3 | 3/4 | Call `lookup_product` for stock and report the sku and the count. |
| 4 | 4/4 | Answer plain arithmetic with the number and do not call a tool. The loop stops. |

That is the habit to copy onto a real agent: write the cases first, start from a weak prompt, change one thing per failed round, and stop when the cases pass. A live model follows the same skill and the same 4-round limit. Exact tool-call checks can still fail inside that limit.

The loop's dataset is separate from the architecture comparison.

| | Architecture comparison | Looping skill |
| --- | --- | --- |
| What it answers | Which control pattern fits the shop | How to grow a prompt until the ReAct cases pass |
| Cases | 9, in `agentic_lab/evals.py` | 4, in `skills/langsmith-loop/references/cases.md` |
| Agents | ReAct, multi-agent, and skill | ReAct only, prompt rewritten each round |
| Command | `python -m agentic_lab eval` | `python skills/langsmith-loop/scripts/run_loop.py` |
| LangSmith dataset | `agentic-lab-support` | `agentic-lab-langsmith-loop` |

`langsmith-loop` is marked `agent: loop`, so the shop skill prompt does not list it. The skill agent never loads it while answering a customer.

## Run

From the project root. Studio and the local eval are also in [run_pro.md](run_pro.md).

```powershell
langgraph dev --no-reload
python -m agentic_lab demo
python -m agentic_lab eval --local-only
python skills/langsmith-loop/scripts/run_loop.py --local-only
pytest
```

`demo` asks each agent one question and prints the tools it called. `eval --local-only` scores the nine architecture cases and uploads nothing. Drop `--local-only` when a LangSmith key is set and you want the experiment uploaded.

## Where to read next

| Doc | What it covers |
| --- | --- |
| [how-agents-work.md](how-agents-work.md) | How the ReAct loop, the supervisor, and the skill agent each handle a question |
| [agents-and-evaluation.md](agents-and-evaluation.md) | Each agent, every eval case, and each loop round |
| [skill-agent-comparison.md](skill-agent-comparison.md) | Why the skill agent is the stronger design on these questions |
| [production-guide.md](production-guide.md) | How to take skills, tools, and these three shapes to production |
| [run_pro.md](run_pro.md) | Studio and the LangSmith eval commands |
