# How the three agents work

The shop has one catalog and three agents. Each one can answer order, stock, and refund questions. They differ in who decides, who is allowed to call a shop tool, and when the written procedure enters the conversation.

Studio registers them in `agentic_lab/studio.py` as `react_agent`, `multi_agent`, and `skill_agent`. Each agent folder has the same three files:

| File | Role |
| --- | --- |
| `prompt.py` | What that agent is told |
| `tool.py` | What that agent is allowed to call |
| `main.py` | Builds the LangGraph agent from the prompt, the tools, and a model |

The shop lookups themselves live in `agentic_lab/tools.py`. An agent's `tool.py` only chooses which of those calls it exposes, or, for the supervisor, wraps a specialist so the supervisor never sees the shop tool directly.

## ReAct

Folder: `agentic_lab/agents/react/`.

One agent. One loop. The model sees every shop tool on every turn.

```mermaid
flowchart TD
    q[User question] --> model[ReAct model]
    model -->|needs a fact| tool[get_order or lookup_product or quote_refund]
    tool --> model
    model -->|enough to answer| answer[Final answer]
    model -->|plain arithmetic| answer
```

`main.py` calls `create_agent` with three tools from `tool.py`:

| Tool | What it returns |
| --- | --- |
| `get_order` | Customer, item, status, and total for an order id such as `ORD-1001`. Missing orders come back as "not found". |
| `lookup_product` | Name, price, and stock for a sku such as `SKU-HUB`. |
| `quote_refund` | Refund amount and the rule that applied. |

The prompt in `prompt.py` tells the model to answer from those results, and to answer a plain arithmetic question without calling a tool.

A status question walks through the loop once:

1. The user asks for the status of `ORD-1001`.
2. The model calls `get_order` with that id.
3. The tool returns shipped, Wireless Mouse, 29.00 USD.
4. The model writes the answer from that text. It does not look up stock or a refund, because the question did not ask for them.

`2 + 2` stops at step 2 of a different path: the model answers `4` and the tool list is unused. The prompt says so, and the eval fails the run if a tool was called anyway.

The langsmith-loop skill rewrites this agent's system prompt and passes the new text into `build_react_agent`. The tools stay the same. Only the instructions change between rounds.

## Multi-agent

Folder: `agentic_lab/agents/multi/`.

Four agents. The user only talks to the supervisor. The supervisor's tools are the other three agents, not the shop.

```mermaid
flowchart TD
    q[User question] --> supervisor[Supervisor]
    supervisor --> orders[orders_specialist]
    supervisor --> catalog[catalog_specialist]
    supervisor --> billing[billing_specialist]
    orders --> getOrder[get_order]
    catalog --> lookup[lookup_product]
    billing --> quote[quote_refund]
    orders --> supervisor
    catalog --> supervisor
    billing --> supervisor
    supervisor --> answer[Final answer]
```

`tool.py` builds one specialist per shop tool, then wraps each specialist in a tool the supervisor can call:

| Supervisor tool | Specialist sees | Shop tool |
| --- | --- | --- |
| `orders_specialist` | Order status, customer, item, total | `get_order` |
| `catalog_specialist` | Stock and price. Mouse is `SKU-MOUSE`, keyboard is `SKU-KEY`, hub is `SKU-HUB` | `lookup_product` |
| `billing_specialist` | Refund amount and the rule | `quote_refund` |

A specialist does not call the other specialists. The supervisor sends a short request, `_ask` runs that specialist to completion, and only the specialist's final text comes back. The supervisor then writes the user-facing answer. It must call every specialist the question needs, and it must not invent a figure the specialist did not report.

A question that needs two facts takes two hops. "Is the mechanical keyboard on order `ORD-1002` in stock?"

1. The supervisor calls `orders_specialist`. That agent calls `get_order` and reports that `ORD-1002` is processing and the item is a Mechanical Keyboard.
2. The supervisor calls `catalog_specialist`. That agent maps "keyboard" to `SKU-KEY`, calls `lookup_product`, and reports 3 in stock.
3. The supervisor combines the two reports: processing, 3 in stock.

A refund is the same shape with `orders_specialist` and then `billing_specialist`. The billing specialist is the only agent in this graph that can call `quote_refund`. The supervisor never receives that tool.

This is why the multi-agent graph is heavier than ReAct for the same answer. ReAct calls `quote_refund` itself. The supervisor pays for an extra model loop so that orders, catalog, and billing stay behind separate tool lists. That split is the point when those specialists should not share credentials. On this catalog they share one process and one dict.

## Skill agent

Folder: `agentic_lab/agents/skill/`.

One agent, same tool loop as ReAct, with a different rule for what is in the prompt. The prompt lists skill names and one-line descriptions. The steps, the workflow id, and the refund policy are not in the prompt. The agent loads them when the question matches.

```mermaid
flowchart TD
    q[User question] --> model[Skill model]
    model -->|matches a skill| readSkill[read_skill]
    readSkill --> model
    model -->|skill points at a file| readFile[read_skill_file]
    readFile --> model
    model -->|skill names a shop tool| shop[get_order or quote_refund]
    shop --> model
    model --> answer[Final answer]
    model -->|matches no skill| answer
```

`prompt.py` calls `skill_system_prompt()` in `agentic_lab/skills_loader.py`. That function reads every `skills/*/SKILL.md`, keeps the ones marked for the support agent, and puts only `name` and `description` into the prompt. `langsmith-loop` is marked `agent: loop`, so it is left out.

`tool.py` gives the agent four tools:

| Tool | When it is used |
| --- | --- |
| `read_skill` | Load the body of one `SKILL.md` after the description matches |
| `read_skill_file` | Load a file the skill points at. Paths that leave that skill directory are refused |
| `get_order` | After the order-status skill says to call it |
| `quote_refund` | After the refund skill says to call it |

There is no stock skill, so this agent does not get `lookup_product`.

### Order status

`skills/order-status/SKILL.md` is the procedure. The workflow id `ORDER-STATUS-2026` exists only in that file.

1. The user asks for the status of `ORD-1001`.
2. The description matches, so the model calls `read_skill` with `order-status`.
3. The body says to call `get_order` and to include the workflow id.
4. The model calls `get_order`.
5. The answer includes `ORDER-STATUS-2026` and the status from the tool. An answer that states "shipped" without reading the skill fails the eval, because the id was never in the prompt.

### Refund

`skills/refund-policy/SKILL.md` does not contain the percentages. It tells the agent to open `references/refund-rules.md` first. That file holds policy id `REFUND-RULES-2026` and the rules, including 50% for delivered electronics past 30 days.

1. The user asks what refund `ORD-1003` would receive.
2. The model calls `read_skill` with `refund-policy`.
3. The skill says to read the rules file, so the model calls `read_skill_file` on `references/refund-rules.md`.
4. The model calls `quote_refund` for `ORD-1003`.
5. The answer includes `REFUND-RULES-2026`, `22.50`, and `50%`. The amount comes from the tool. The policy id comes from the file. Neither was in the system prompt.

### A question that matches nothing

`What is 2 + 2?` matches neither description. The prompt says to answer directly and not read a skill. The model answers `4`. Loading `order-status` or `refund-policy` on that question is a failure.

## What stays the same

All three are built with `create_agent`. All three read the same orders and products. A run is still: model, optional tool call, tool result, model again, until the model stops calling tools. `agentic_lab/agents/run.py` invokes whichever agent it is given and records the tool names and arguments.

The split is only the control pattern:

| | ReAct | Multi-agent | Skill agent |
| --- | --- | --- | --- |
| Who the user talks to | One agent | The supervisor | One agent |
| What is in the prompt | Every shop-tool instruction | Which specialist to call | Skill names and descriptions |
| Who calls `get_order` | The ReAct agent | The orders specialist | The skill agent, after `read_skill` |
| Extra step before the shop tool | None | A specialist loop | Load `SKILL.md`, and a reference file when the skill says so |
| Arithmetic | No tool | No tool | No tool and no skill |
