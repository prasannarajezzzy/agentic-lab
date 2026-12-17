# Agents, evaluation, and the looping skill

This lab has three shop-support agents, one evaluation dataset that scores all three, and a separate skill that loops on the ReAct agent until its prompt passes a smaller question set.

The agents share the catalog in `agentic_lab/catalog.py`.

| Order | Item | Status | Total |
| --- | --- | --- | --- |
| `ORD-1001` | Wireless Mouse (`SKU-MOUSE`) | shipped | 29.00 |
| `ORD-1002` | Mechanical Keyboard (`SKU-KEY`) | processing | 89.00 |
| `ORD-1003` | USB-C Hub (`SKU-HUB`) | delivered | 45.00 |

Stock is 12 mice, 3 keyboards, and 0 hubs. `ORD-1003` is an electronics order past 30 days, so the refund quote is 22.50 USD (50%).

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
```

Leave `model_name` empty, or set `AGENTIC_LAB_OFFLINE=1`, to use the scripted model. The cases below match that model. A live model still has to include the required phrases, and exact tool-argument checks can fail when it phrases a request differently.

## The three agents

Each agent has its own folder under `agentic_lab/agents/`: `react/`, `multi/`, and `skill/`, with `prompt.py`, `tool.py`, and `main.py`. Studio loads them from `langgraph.json` as `react_agent`, `multi_agent`, and `skill_agent`.

### ReAct

One agent, one tool loop. Tools: `get_order`, `lookup_product`, `quote_refund`.

The prompt tells it to answer from tool results, and to answer a plain arithmetic question without calling a tool.

### Multi-agent

A supervisor does not call shop tools itself. It calls three specialist agents as tools. The specialists do not talk to each other.

| Specialist | Shop tool | Used for |
| --- | --- | --- |
| `orders_specialist` | `get_order` | Order status, customer, item, and total |
| `catalog_specialist` | `lookup_product` | Stock and price. Mouse is `SKU-MOUSE`, keyboard is `SKU-KEY`, hub is `SKU-HUB` |
| `billing_specialist` | `quote_refund` | Refund amount and the rule that applied |

The supervisor must call every specialist the question needs.

### Skill

The system prompt lists skill names and descriptions only. Workflow ids and refund rules are not in that prompt. The agent loads them on demand.

| Tool | What it loads |
| --- | --- |
| `read_skill` | `SKILL.md` for one skill |
| `read_skill_file` | A file inside that skill directory. Paths that leave the directory are refused |
| `get_order` | Order lookup, after the order-status skill says to call it |
| `quote_refund` | Refund quote, after the refund skill says to call it |

Shop skills:

| Skill | When it applies | What a passing answer must include |
| --- | --- | --- |
| `order-status` | Order id, shipping, tracking, or delivery status | Workflow id `ORDER-STATUS-2026`, then the order from `get_order` |
| `refund-policy` | Refund, return, cancellation, or money back | Read `references/refund-rules.md`, call `quote_refund`, and include policy id `REFUND-RULES-2026` |

`langsmith-loop` is also a skill in `skills/`, but it is marked `agent: loop`, so this agent's prompt does not list it.

## Evaluation dataset

Source: `agentic_lab/evals.py`, list `CASES`. Nine examples.

```powershell
python -m agentic_lab eval --local-only
python -m agentic_lab eval
```

`--local-only` scores in process and uploads nothing. Without that flag, and with a LangSmith key, the run creates the dataset `agentic-lab-support` (or the name in `langsmith_dataset`) if it has no examples yet, then runs an experiment in the project from `project_name`.

Each example stores the agent name, the question, the phrases the answer must contain, and the ordered tool calls. A case passes only when all three checks score 1.

| Check | Passes when |
| --- | --- |
| `must_contain` | The final answer includes every required phrase |
| `tool_calls` | The same calls, in order. Domain tools must use the expected arguments |
| `trajectory_superset` | The run includes at least the reference tool calls. Arguments are ignored |

### ReAct cases

| Case | Question | Answer must contain | Tool calls |
| --- | --- | --- | --- |
| `react-order-status` | What is the status of order ORD-1001? | `ORD-1001`, `shipped`, `Wireless Mouse` | `get_order` for `ORD-1001` |
| `react-stock` | How many USB-C hubs are in stock? | `SKU-HUB`, `0 in stock` | `lookup_product` for `SKU-HUB` |
| `react-missing-order` | What is the status of order ORD-9999? | `ORD-9999`, `not found` | `get_order` for `ORD-9999` |
| `react-arithmetic` | What is 2 + 2? | `4` | none |

### Multi-agent cases

Specialist arguments are not checked. The supervisor must call the named specialists in this order.

| Case | Question | Answer must contain | Tool calls |
| --- | --- | --- | --- |
| `multi-stock-and-status` | Is the mechanical keyboard on order ORD-1002 in stock? | `processing`, `3 in stock` | `orders_specialist`, then `catalog_specialist` |
| `multi-refund` | What refund would order ORD-1003 receive? | `22.50`, `50%` | `orders_specialist`, then `billing_specialist` |

### Skill cases

These fail if the agent answers an order or refund question without reading the skill. The arithmetic case fails if a skill is loaded anyway. `ORDER-STATUS-2026` and `REFUND-RULES-2026` are not in the system prompt, so a passing answer has to come from the files.

| Case | Question | Answer must contain | Tool calls |
| --- | --- | --- | --- |
| `skill-order-status` | What is the status of order ORD-1001? | `ORDER-STATUS-2026`, `shipped` | `read_skill` `order-status`, then `get_order` for `ORD-1001` |
| `skill-refund` | What refund would order ORD-1003 receive? | `REFUND-RULES-2026`, `22.50`, `50%` | `read_skill` `refund-policy`, then `read_skill_file` `references/refund-rules.md`, then `quote_refund` for `ORD-1003` |
| `skill-ignores-unrelated` | What is 2 + 2? | `4` | none |

## Looping skill

`skills/langsmith-loop/` is not a fourth agent. Its script runs the existing ReAct agent, rewrites that agent's system prompt, and repeats.

```powershell
python skills/langsmith-loop/scripts/run_loop.py --local-only
```

Leave off `--local-only`, with tracing on, to upload the final prompt as a LangSmith experiment. That dataset is `agentic-lab-langsmith-loop`, separate from `agentic-lab-support`.

Files:

| File | Role |
| --- | --- |
| `SKILL.md` | The loop procedure |
| `references/cases.md` | The four questions |
| `references/revision-rules.md` | The one instruction each failed round may add |
| `scripts/run_loop.py` | Runs the loop |

The same three checks apply. The script stops when every case passes, or after 4 rounds.

The first prompt has no tool instructions, so round 1 fails on purpose:

> You are a shop assistant. Answer from memory in one short sentence.

### Question set

| Case | Question | Answer must contain | Tool calls |
| --- | --- | --- | --- |
| `tuned-order-status` | What is the status of order ORD-1001? | `ORD-1001`, `shipped`, `Wireless Mouse` | `get_order` for `ORD-1001` |
| `tuned-stock` | How many USB-C hubs are in stock? | `SKU-HUB`, `0 in stock` | `lookup_product` for `SKU-HUB` |
| `tuned-missing-order` | What is the status of order ORD-9999? | `ORD-9999`, `not found` | `get_order` for `ORD-9999` |
| `tuned-arithmetic` | What is 2 + 2? | `4` | none |

### How a round revises the prompt

One instruction per failed round. The script picks the first group below that still has a failing case and whose sentence is not already in the prompt. Earlier sentences stay.

| Group | Fixes | Instruction added |
| --- | --- | --- |
| orders | `tuned-order-status`, `tuned-missing-order` | When the user asks for order status, call `get_order` with the order id and include the order id, item, and status from the tool. |
| stock | `tuned-stock` | When the user asks about stock, call `lookup_product` with the sku and include the sku and how many are in stock. |
| math | `tuned-arithmetic` | For a plain arithmetic question, answer with the number and do not call a tool. |

With the scripted model the rounds are:

| Round | Result | What changed before the round |
| --- | --- | --- |
| 1 | 0/4 | Starting prompt, no tool instructions |
| 2 | 2/4 | Order-status instruction. `ORD-1001` and `ORD-9999` pass |
| 3 | 3/4 | Stock instruction. The hub case passes |
| 4 | 4/4 | Arithmetic instruction. The loop stops |

A live model follows the same skill and the same 4-round limit. Exact tool-call checks can still fail before the limit.

## Which dataset is which

| | Agent evaluation | Looping skill |
| --- | --- | --- |
| Cases | 9, in `agentic_lab/evals.py` | 4, in `skills/langsmith-loop/references/cases.md` |
| Agents | ReAct, multi-agent, and skill | ReAct only, with a prompt that changes each round |
| Command | `python -m agentic_lab eval` | `python skills/langsmith-loop/scripts/run_loop.py` |
| LangSmith dataset | `agentic-lab-support` | `agentic-lab-langsmith-loop` |
| Stops when | The experiment finishes | Every case passes, or 4 rounds are done |
