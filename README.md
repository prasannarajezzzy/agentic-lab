# Agentic lab

A small shop-support project with three LangGraph agents and a LangSmith evaluation. Each agent answers the same kinds of questions — order status, stock, and refunds — with a different control pattern. The `langsmith-loop` skill runs a question set on the ReAct agent, rewrites that prompt, and repeats until every case passes. How to take skills, MCP tools, and these agents to production is in [production-guide.md](doc/production-guide.md).

| Agent | What it does |
| --- | --- |
| ReAct | One `create_agent` loop. The model calls `get_order`, `lookup_product`, or `quote_refund`, observes the result, and answers. |
| Multi-agent | A supervisor calls three specialist agents as tools: orders, catalog, and billing. Specialists do not talk to each other. |
| Skill | The prompt lists skill names and descriptions only. The agent loads `SKILL.md` with `read_skill`, then loads reference files with `read_skill_file`. |

```mermaid
flowchart TD
    user[User question]
    user --> react[ReAct agent]
    user --> supervisor[Supervisor]
    user --> skill[Skill agent]
    react --> shop[Order, catalog, and refund tools]
    supervisor --> orders[Orders agent]
    supervisor --> catalog[Catalog agent]
    supervisor --> billing[Billing agent]
    orders --> shop
    catalog --> shop
    billing --> shop
    skill --> skills[SKILL.md and reference files]
    skill --> shop
```

The default model is scripted, so the tool loop, skill loading, and evaluators run without an LLM provider. Set `model_name` in `.env` when you want a live model. The evaluation cases in `agentic_lab/evals.py` match the scripted trajectories.

Requires Python 3.11 or newer.

## Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
copy .env.example .env
```

Keys and settings live in `.env`. Names from `.env.example` are mapped onto the variables the libraries read:

| `.env` name | Used as |
| --- | --- |
| `langsmith_api_key` | `LANGSMITH_API_KEY` |
| `openai_api_key` | `OPENAI_API_KEY` |
| `project_name` | `LANGSMITH_PROJECT` (default `agentic-lab`) |
| `langsmith_dataset` | `LANGSMITH_DATASET` (default `agentic-lab-support`) |
| `model_name` | `AGENT_MODEL`. A bare name such as `gpt-4.1` is called as `openai:gpt-4.1`. |
| `temperature` | `AGENT_TEMPERATURE` |
| `eval_max_concurrency` | `EVAL_MAX_CONCURRENCY` |

Leave `model_name` empty to use the offline scripted model. Tracing turns on when a LangSmith key is present and `langsmith_tracing` is not set to off.

## Run

```powershell
python -m agentic_lab demo
python -m agentic_lab eval
python -m agentic_lab eval --local-only
python skills/langsmith-loop/scripts/run_loop.py --local-only
pytest
```

The same commands are available as `agentic-lab demo` and `agentic-lab eval` after install.

`demo` asks each agent one question and prints the tools it called:

- ReAct: status of order `ORD-1001`
- Multi-agent: whether the keyboard on `ORD-1002` is in stock
- Skill: refund quote for `ORD-1003`

`eval` scores nine cases locally, creates the LangSmith dataset named by `langsmith_dataset` from those cases if the dataset has no examples yet, and runs an experiment in the project named by `project_name`. `pytest` stays on the scripted model and does not upload anything.

`skills/langsmith-loop/scripts/run_loop.py` is the langsmith-loop skill. It asks the existing ReAct agent four questions, starting from a prompt with no tool instructions, so the first round fails. Each failed round adds one instruction from `skills/langsmith-loop/references/revision-rules.md` and runs the questions again. The scripted model passes every case on round 4. Without `--local-only`, and with tracing on, the final prompt is scored as a LangSmith experiment on the dataset `agentic-lab-langsmith-loop`.

## Shop data

Tools read a fixed catalog in `agentic_lab/catalog.py`.

| Order | Item | Status | Total |
| --- | --- | --- | --- |
| `ORD-1001` | Wireless Mouse (`SKU-MOUSE`) | shipped | 29.00 |
| `ORD-1002` | Mechanical Keyboard (`SKU-KEY`) | processing | 89.00 |
| `ORD-1003` | USB-C Hub (`SKU-HUB`) | delivered | 45.00 |

Stock is 12 mice, 3 keyboards, and 0 hubs. Refund quotes follow the rules in `skills/refund-policy/references/refund-rules.md`. `ORD-1003` is an electronics order past 30 days, so the quote is 22.50 USD (50%).

## Evaluation

Each case records the question, the required phrases, and the ordered tool calls.

| Check | Passes when |
| --- | --- |
| `must_contain` | The final answer includes every required phrase, including skill ids that exist only in `SKILL.md` or the rules file. |
| `tool_calls` | The agent made the same calls, in order. Domain tools must use the expected arguments. |
| `trajectory_superset` | `agentevals` sees at least the reference tool calls. Arguments are ignored for this check. |

The nine cases cover order lookup, stock, a missing order, arithmetic with no tools, a supervisor question that needs two specialists, a supervisor refund, an order-status skill, a refund skill that must open the rules file, and arithmetic that must not load a skill.

Skill cases fail if the agent answers a refund or order question without reading the skill. Unrelated arithmetic fails if a skill is loaded anyway.

## Skills

```
skills/
  langsmith-loop/SKILL.md
  langsmith-loop/references/cases.md
  langsmith-loop/references/revision-rules.md
  langsmith-loop/scripts/run_loop.py
  order-status/SKILL.md
  refund-policy/SKILL.md
  refund-policy/references/refund-rules.md
```

`order-status` tells the agent to call `get_order` and include workflow id `ORDER-STATUS-2026`.

`refund-policy` tells the agent to read `references/refund-rules.md`, call `quote_refund`, and include policy id `REFUND-RULES-2026`.

`langsmith-loop` runs the prompt loop on the ReAct agent. It is marked `agent: loop`, so the shop skill prompt does not list it.

The shop system prompt starts with names and descriptions only. Workflow and policy ids are not in that prompt, so a passing answer has to come from loading the skill. Reference reads stay inside the skill directory. Paths that leave the directory are refused.

## LangSmith Studio

All three agents are registered in `langgraph.json`. From the project root:

```powershell
pip install -U "langgraph-cli[inmem]"
langgraph dev
```

Studio opens at `https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024`. Choose `react_agent`, `multi_agent`, or `skill_agent` in the graph list.

## Live model

`python -m agentic_lab demo` uses `model_name` and `openai_api_key` from `.env`. The langsmith-loop script uses the same settings when it rewrites the prompt.

Phrase checks still apply. Exact tool-argument checks match the scripted baseline, so a live model can score lower when it phrases a specialist request differently.

Set `AGENTIC_LAB_OFFLINE=1` to force the scripted model even when `model_name` is set. With that model, the langsmith-loop skill passes every case on round 4. A live model rewrites the prompt from the skill, and the same exact tool-call checks can still fail inside the 4-round limit.

## Layout

```
agentic_lab/
  agents/            react/, multi/, and skill/, each with prompt.py, tool.py, main.py
  catalog.py         Orders, products, and refund rules
  config.py          .env loading
  evals.py           Local scores and the LangSmith experiment
  model.py           Scripted model, or a live model via AGENT_MODEL
  skills_loader.py   Progressive disclosure of SKILL.md
  studio.py          Graphs loaded by langgraph dev
  tools.py           get_order, lookup_product, quote_refund, skill reads
  __main__.py        demo and eval commands
skills/              Skill packages, including the langsmith-loop script
tests/               Refund rules, skill loading, the local eval, and the prompt loop
langgraph.json       Studio graph registration
```
