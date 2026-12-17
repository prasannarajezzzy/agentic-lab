# Production guide: skills, MCP tools, and agents

Use this when you take a shop-style assistant from a laptop demo to something other people depend on. It is written for this lab, and the same checks apply to the next project.

The lab already splits the work the way a production system should:

| Piece | Job | In this repo |
| --- | --- | --- |
| Skill | Procedure and policy the model must follow | `skills/*/SKILL.md` |
| Tool | A deterministic action against data or another system | `agentic_lab/tools.py` |
| Agent | The loop that decides what to load and what to call | `agentic_lab/agents.py` |

A skill does not look up an order. A tool does not contain the refund policy. An agent does not invent either one.

Sources checked on 17 December 2026 are listed at the end. Protocol and SDK details move; re-read the linked spec before you ship auth or a public MCP endpoint.

## 1. Pick the primitive before you write code

| You need | Build | Do not build |
| --- | --- | --- |
| A rule, checklist, or workflow that changes more often than the code | A skill | A longer system prompt |
| A lookup, calculation, or write that must be the same every time | A tool | Instructions that ask the model to do the math |
| The same capability in more than one host (IDE, another agent, a remote service) | An MCP server that exposes that tool | A copy of the function in each agent |
| One loop that chooses among a few tools | One agent | A supervisor with one specialist |
| Different permissions, models, or blast radius | A supervisor plus specialists | One agent with every credential |
| A fact the model must not see until the task matches | Progressive disclosure (name and description first, body on demand) | The full policy in the system prompt |

Start with one agent and a few tools. Add a skill when the instructions are long, versioned, or must be proven to have been read. Add a second agent when a specialist should not hold another specialist's credentials. Add MCP when a second runtime needs the same tool.

Write this down before implementation:

1. Who is the user, and which tenant do they belong to?
2. What can the agent read, and what can it change?
3. Which actions are irreversible (refund, delete, send, pay)?
4. What does a correct answer look like, including the tool calls?
5. What must the model never invent if a tool returns nothing?

## 2. Skills

A skill is a directory the agent can discover cheaply and read only when the request matches. Anthropic's Agent Skills model, which this lab follows, loads in three steps:

| Level | What is loaded | When | Cost |
| --- | --- | --- | --- |
| 1 | `name` and `description` | Every turn, in the prompt | About 100 tokens per skill |
| 2 | `SKILL.md` body | After the agent selects that skill | Keep the body under 500 lines |
| 3 | `references/`, examples, scripts | Only if the skill says to open them | Paid only for that task |

This lab does level 1 in `skill_system_prompt()` and levels 2 and 3 through `read_skill` and `read_skill_file`. `ORDER-STATUS-2026` and `REFUND-RULES-2026` are not in the system prompt, so a passing eval proves the file was read.

### Layout

```
skills/
  refund-policy/
    SKILL.md                          # required
    references/refund-rules.md        # loaded only when the skill says so
    scripts/validate.py               # run, do not paste into the prompt
```

`SKILL.md` frontmatter:

```yaml
---
name: refund-policy
description: Quote a refund from the written rules. Use when the user asks for a refund, return, cancellation, or money back.
---
```

| Field | Rule |
| --- | --- |
| `name` | Max 64 characters. Lowercase letters, numbers, hyphens. Match the directory name. |
| `description` | Max 1,024 characters. Third person. Say what it does and when to use it. This is the only text the agent sees before it decides to load the skill. |
| Body | Steps, not an essay. The model already knows what a refund is. Tell it the order id shape, which tool to call, which file to open, and what to do when the order is missing. |

Write the description the way you would label a folder for a new hire who can see only the label:

```yaml
# Useful
description: Look up an order and report its fulfillment status. Use when the user asks about an order id, shipping, tracking, or delivery status.

# Useless for routing
description: Helps with orders
```

### What belongs in a skill

- The trigger, in the description, using the words users actually say.
- The exact tool and arguments.
- The reference file to open, linked once from `SKILL.md`.
- A required token (workflow id, policy id, citation) that exists only in the file you want loaded. Evals can then fail a guess.
- The failure behavior: missing record, ambiguous id, out-of-policy request.
- A script for anything fragile (money, migrations, file generation). Tell the agent to run the script. Do not ask it to re-implement the script from the markdown.

Keep references one level deep. `SKILL.md` links to `references/refund-rules.md`. That file does not link onward to the real rules. Nested links get partially read.

Match how strict the steps are to how bad a wrong step is:

| Freedom | Use when | Example |
| --- | --- | --- |
| High | Many correct approaches | Code review notes |
| Medium | A preferred shape, some variation | A reply template |
| Low | The sequence or the numbers must not drift | `quote_refund`, then quote the rule id |

### Production rules for skills

- Treat an untrusted skill as code. It can instruct the model to read files, call tools, or exfiltrate context. Review it before it is on the prompt list.
- Sandbox file reads the way `read_skill_resource` does: reject absolute paths and `..`, then resolve and check the path stays inside that skill directory.
- Do not put secrets, customer rows, or connection strings in `SKILL.md`. The body enters the model context.
- Version policy in the file (`REFUND-RULES-2026`) and change the id when the rule changes, so old answers cannot pass a new eval by accident.
- One skill, one job. `order-status` does not quote refunds.
- Mark skills that are for humans or CI, not for the support agent. This lab uses `agent: loop` so `langsmith-loop` stays out of the shop prompt.
- Test with the cheapest model you will run in production. A skill that only works on the strongest model is under-specified.
- Add a negative case: a question that matches no skill must not load one. This lab's `skill-ignores-unrelated` case is that test.

### Skill checklist

- [ ] Description names the task and the trigger words.
- [ ] Description is third person and specific enough to choose among the other skills.
- [ ] `SKILL.md` is under 500 lines and contains only steps the model does not already know.
- [ ] Reference links are one level deep.
- [ ] File reads cannot escape the skill directory.
- [ ] A required phrase lives only in the skill or its reference file.
- [ ] Evals cover a hit, a miss (not found), and a question that must not load the skill.
- [ ] No secrets, no customer data, no "if before date X, do Y".

## 3. MCP tools

Use an in-process tool (`@tool` in `agentic_lab/tools.py`) when only this process calls it. Put the same operation behind MCP when another agent, IDE, or service must call it without importing this package.

An MCP tool is still your code. The protocol does not make it safe. The [MCP specification](https://modelcontextprotocol.io/specification/2025-11-25) treats tools as arbitrary code execution: the host should get explicit user consent before a call, and tool annotations are hints, not enforcement.

### Where the server runs

Decide this before the handler. Most of the security design follows from it.

| Situation | Transport | Auth |
| --- | --- | --- |
| One user, process started by the host on the same machine | `stdio` | Read credentials from the environment. Do not bolt on the HTTP OAuth flow. `stdio` does not sandbox the process: lock down files, network, and credentials at the OS. |
| HTTP on one machine, reachable by other local processes | Streamable HTTP on `127.0.0.1` | Validate `Origin`. Require a token or an equivalent local restriction. |
| Many users, or any caller off the machine | Streamable HTTP | OAuth 2.1 resource server. Tokens must be issued for this server (audience). Reject invalid or expired tokens with `401`. |
| The tool calls another API as the user | Streamable HTTP | A token for your server, plus a separate downstream credential. Do not forward the client's token. |

The current spec line for remote servers is the 2026-07-28 revision. A remote server must validate `Origin`, keep MCP headers in sync with the JSON-RPC body, and refuse protocol versions it does not implement. Re-check [Security Best Practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices) before you expose a port. The 2025-11-25 rules below are the ones that still decide whether a tool is safe to call.

### Design the tool for the model, not for a human API doc

| Rule | Why |
| --- | --- |
| Name: 1–128 characters from `A-Za-z0-9_.-`, unique on the server | The model has to emit it exactly. `get_order` beats `fetch`. |
| Description says what it returns and the id shape | `get_order` documents `ORD-1001`. `lookup_product` documents `SKU-HUB`. |
| `inputSchema` is a JSON Schema object. No parameters means `{ "type": "object", "additionalProperties": false }` | Extra fields are a prompt-injection and mass-assignment path. |
| Constrain strings with `pattern`, `enum`, `minLength`, `maxLength` | Schema validation is cheaper and stricter than a paragraph of instructions. |
| One tool, one side effect | `get_order` does not also quote a refund. |
| Return a normal result with `isError: true` for bad input and business failures | The model sees the message and can correct the argument. A JSON-RPC protocol error often does not. |
| Say what was wrong and what is valid | `Order id must look like ORD-1001` beats `invalid`. |
| Missing data is an explicit result | `Order ORD-9999 was not found.` Never fill the gap from memory. |
| `tools/list` depends only on the caller's authorization, in a stable order | A list that changes per connection makes evals and caches lie. |
| If you declare `outputSchema`, every structured result matches it | Also return the same JSON as text for older clients. |

Server-level guidance that is not about one tool (which tool to call first, how they relate) belongs in the server `instructions` field or in a skill, not copied into every description.

### Security bar

Official tool rules (2025-11-25) and the OWASP MCP cheat sheet agree on these:

- Validate every argument in the server. The schema is not optional, and it is not sufficient on its own. Check authorization again inside the handler.
- Enforce least privilege at the data source. A read-only database role or API token. Filtering the model's SQL after the fact has already failed in the field (OWASP cites a read-only mode that never reached the database).
- Rate-limit tool calls. Cap concurrency, payload size, and runtime.
- Sanitize output. Do not return secrets, raw stack traces, or other users' rows.
- Scope each server's credentials to that server. A payment server does not share a token with a search server.
- Human approval for destructive, financial, or data-sharing calls. Show the arguments, not only the tool name. Bind the approval to that exact call so it cannot be replayed.
- Annotations (`readOnlyHint`, `destructiveHint`) are untrusted unless you trust the server. Do not let a hint skip an approval.
- Pin a hash of the full tool definition (`inputSchema`, `outputSchema`, annotations, description). Review the diff when the hash changes. A flipped hint changes client behavior with no visible description change.
- Log tool name, version, principal, allow/deny, target id, and outcome. Redact secrets and customer payloads.
- Isolate the process. Non-root, read-only filesystem where you can, no network unless the tool needs it, an allowlist when it does, and CPU/memory caps. A local `stdio` server can still read the user's files if the process can.

Remote and proxy servers, from the MCP security guidance:

- Do not pass through tokens. Accept only tokens whose audience is this server. Call downstream APIs with credentials you issued or stored for that API. Token passthrough hides who called, skips your rate limits, and can confuse the downstream service about who it is trusting.
- If the server is an OAuth proxy to a third-party API, store consent per `client_id`, show the client name, scopes, and exact redirect URI, and use a single-use `state` value that is stored only after the user consents.
- Treat any tool argument that becomes a URL, path, shell argument, or host as an injection and SSRF boundary. Allowlist hosts and paths. Do not build shell commands by string concatenation.
- State that outlives one request (a cart, a job, a draft) is an opaque random handle returned by a create tool and sent back as a normal argument. Bind it to the authenticated user. Possession of the handle is not authentication. Say in the tool description when it expires, and return an `isError` result when it has.

### Tool contract template

Copy this into the design doc for each tool before writing the handler.

```
name:
purpose:
side effect: none | read | write | irreversible
authz: which principal, which tenant, which rows
arguments:
  - name, type, pattern, required
not found behavior:
validation error text (field + valid shape):
rate limit:
timeout:
logged fields (no secrets, no free-text customer content):
approval required: yes | no
```

For this lab the contract for `get_order` is already small enough to keep in the docstring: one order id, an explicit not-found string, no write. A production refund tool would add the approval line and a tenant check the catalog does not have.

### Tool checklist

- [ ] The handler re-checks identity and tenant. It does not trust the model.
- [ ] Schema sets `additionalProperties: false` and patterns on ids.
- [ ] Bad input and missing records return a model-visible error that names the fix.
- [ ] Output cannot include another tenant's data or a secret.
- [ ] Credentials are scoped to this server and are not the user's raw API token.
- [ ] Irreversible actions wait for an approval of the exact arguments.
- [ ] Limits exist for rate, size, and time.
- [ ] Logs can reconstruct who called what, without storing the secret.
- [ ] A second connection with the same token gets the same tool list.

## 4. Agents

An agent is the policy for choosing skills and tools, plus the runtime that remembers the conversation and survives a restart. It is not the place to hide business rules.

This lab's three shapes are the production menu:

| Shape | Use when | This repo |
| --- | --- | --- |
| ReAct | One permission boundary, a handful of tools | `react_agent` |
| Supervisor | Specialists must not see each other's tools or credentials | `multi_agent` |
| Skill-loading | Policy is longer than the prompt budget, or you must prove it was read | `skill_agent` |

Specialists in a supervisor do not talk to each other. The supervisor calls them as tools and writes the answer. That keeps the transcript shorter and the permissions obvious.

### Prompt

- Tell the agent to answer from tool results.
- State the empty case: if the tool says not found, say not found.
- State when not to call a tool. Arithmetic in this lab must not hit the catalog.
- For a skill agent, put names and descriptions in the prompt and an instruction to load the skill before the domain tool. Do not paste the policy in "to be helpful".
- Keep one term for each thing. This lab says `order id`, `sku`, and `skill`. Do not also say "ticket", "product code", and "playbook" for the same fields.
- Put fragile numbers in tools and reference files. A prompt that says "50% after 30 days" will drift from the code.

### Runtime

Every production invocation needs two ids:

| Id | Role |
| --- | --- |
| `thread_id` | The conversation. The checkpointer stores state under it so a follow-up, a crash, or a human approval can resume. Use a business key you can find later (ticket, case), and keep it short enough for the database (Postgres guidance is under 255 characters). A new conversation gets a new id. |
| User or tenant id | Who is allowed to see the result. Pass it beside the thread, in run context, and enforce it inside every tool. The model must not be the source of the tenant id. |

Memory:

| Kind | Store | Example |
| --- | --- | --- |
| This conversation | Checkpointer, keyed by `thread_id` | Messages, the order id already looked up |
| Across conversations | A store keyed by user, separate from the thread | Preference, saved address |
| Shared policy | Skills and code, not the checkpointer | Refund rules |

`InMemorySaver` is for tests. A single-process local tool can use SQLite. Production on more than one machine wants a shared checkpointer (Postgres is what LangSmith runs). Encrypt checkpoint state when it holds customer data, and treat the key like any other secret.

State stays small. Store ids. Do not store catalogs, files, or dataframes in the checkpoint.

Durability, when a run must survive a crash mid-graph:

| Mode | Behavior | Use |
| --- | --- | --- |
| `exit` | Checkpoint when the run ends, errors, or pauses | Long graphs where losing the middle is acceptable |
| `async` | Write checkpoints in the background | Default. Load-test it; slow writes can pile up |
| `sync` | Wait for each checkpoint before the next step | Payments, refunds, anything you cannot safely repeat from scratch |

### Human approval

Pause with a checkpointer and `thread_id` before an irreversible tool. Show the action and the arguments (`order ORD-1003`, `22.50 USD`), then resume with the reviewer's decision.

- Code before the pause runs again on resume. Do the refund in a node after the approval, not before it.
- Do not catch the interrupt exception. That swallows the pause.
- If a node pauses more than once, keep the order stable. Resume values match that order.

### Failures

- Retry idempotent reads with a limit and a timeout. Do not retry a payment because the first response was slow; use an idempotency key.
- Tool errors return text the model can use, as in section 3.
- Cap the tool loop. A production agent that may call forever will, on a bad day.
- Stream tokens or step updates if a person is waiting. Silence reads as failure, and the retry creates a second run.

### Agent checklist

- [ ] One of the three shapes above, chosen for a reason you can say in a sentence.
- [ ] System prompt does not duplicate skill bodies or tool implementations.
- [ ] `thread_id` maps to a business object. Tenant comes from auth, not from the model.
- [ ] Checkpointer is shared and encrypted if more than one process serves traffic.
- [ ] Irreversible steps sit behind a pause, with the side effect after the decision.
- [ ] Timeouts and a max step count exist on model and tool calls.
- [ ] The agent is registered the way you will run it (`langgraph.json` here), with secrets in the environment, not in the graph file.

## 5. Test, then ship, then watch

LangChain's agent lifecycle is the right order: a small dataset before users, experiments when you change a prompt or model, traces after deploy, and production failures copied back into the dataset. A perfect suite on day one is not the goal. A suite that fails the build when the refund rule stops being read is.

### What to assert

| Layer | Asserts | This lab |
| --- | --- | --- |
| Unit | One tool or one node. Not-found, bad id, path escape | Skill loader and refund rules |
| Offline eval | Final answer and the trajectory | `python -m agentic_lab eval --local-only` |
| Experiment | The same cases against a new prompt, model, or skill, with traces | `python -m agentic_lab eval` when LangSmith is configured |
| Online | Live runs with no gold answer: grounded, policy followed, no extra tool, no refusal miss | Add after the first real users |

For an agent, the sentence is not enough. Record the tool calls you require, in order, with arguments for domain tools. This lab uses three checks:

| Check | Passes when |
| --- | --- |
| `must_contain` | Required phrases are in the answer, including ids that exist only in a skill file |
| `tool_calls` | The same calls, in order, with the expected arguments |
| `trajectory_superset` | The run includes at least the reference calls |

Keep a strict argument check for tools you control (`get_order` with `ORD-1001`). Relax arguments for a supervisor's free-text handoff, the way the multi-agent cases do, or a live model will fail for wording.

Start from about 5–10 cases per behavior, not hundreds. Cover:

- the happy path
- a missing record
- a question that must not use a tool or skill
- a multi-step case (status and stock, or skill file then tool)
- the irreversible action, including the denial

Run live-model cases more than once. The same input can take different paths. Exact argument match against a scripted baseline will mark a good live answer as a failure; keep phrase checks, and decide explicitly which argument checks are allowed to be strict.

When a production trace is wrong, add that input to the dataset before you change the prompt. `langsmith-loop` is the small version of that habit: start from a weak prompt, add one instruction per failed round, stop when the cases pass.

### Release gate

Ship a change to a prompt, skill, tool schema, or model only when:

- [ ] Local tests pass on the scripted or mocked model, with no network.
- [ ] The offline set passes for every agent the change can affect.
- [ ] A live-model experiment was compared with the last good experiment, and any new failure is either fixed or accepted in writing.
- [ ] Tool-definition hashes match what was reviewed, if the tool is served over MCP.
- [ ] Secrets stay in `.env` or the platform secret store. `.env` is not committed.
- [ ] The dashboard for the new version shows error rate, latency, token cost, tool-error rate, and approval outcomes.

### Watch production

Turn on tracing where the data is allowed to go. A trace stores prompts and tool payloads. For customer data, confirm redaction and whether the tracer is cloud or self-hosted before you enable it.

Make one id show up in the trace, the checkpoint, and the application log. Then a bad answer can be reconstructed from what the model saw and what the graph stored.

Page on:

- tool error rate and timeout rate
- runs that hit the step cap
- refunds or other writes without a matching approval
- answers that skip a required skill on traffic that should have loaded it
- cost per conversation jumping after a model or prompt change

A technically successful HTTP 200 can still be a wrong refund. Online evaluators and a sample of human review are part of the metric, not a follow-up project.

## 6. Copy this into the next project

```
project/
  agent/
    graph.py              # one agent until a second boundary is justified
    tools.py              # deterministic actions, explicit not-found
    prompt.py             # routing and refusal, not policy text
  skills/
    <name>/SKILL.md
    <name>/references/    # one level down, only if SKILL.md points here
  evals/
    cases.json            # question, required phrases, ordered tool calls
  langgraph.json          # or the host's equivalent
  .env.example            # names only
```

Order of work:

1. Write five cases, including not-found and "do not use a tool".
2. Implement the tool with the contract in section 3. Return not-found as data.
3. Add a skill only if the steps are too long or must be proven loaded. Hide a required id in the file.
4. Wire one agent. Put names and descriptions in the prompt.
5. Run the cases on a fake model so CI does not need a key.
6. Run the same cases on the live model and store the experiment.
7. Add a checkpointer and a real `thread_id` before the first user.
8. Add approval before the first irreversible tool.
9. Expose MCP only when a second client needs the tool. Then do section 3's transport and auth table for real.
10. Copy the first production failure into `evals/` before the next prompt edit.

## 7. Where this lab already matches

| Practice | Where |
| --- | --- |
| Descriptions only in the prompt, body on demand | `agentic_lab/skills_loader.py` |
| Skill file reads jailed to the skill directory | `read_skill_resource` |
| Tools return not-found instead of guessing | `agentic_lab/tools.py` |
| Three control patterns over one catalog | `agentic_lab/agents.py` |
| Phrase, exact tool, and trajectory checks | `agentic_lab/evals.py` |
| Prompt loop that stops when cases pass | `skills/langsmith-loop/` |
| Graphs named for Studio | `langgraph.json` |

What this lab deliberately skips, and a production project should add: tenant checks, a Postgres checkpointer, approval before any refund is issued, MCP auth if a tool leaves the process, and online review of live traces. The catalog is a fixed dict. That is the right scope for the evals. It is not a production order system.

## Sources

- [Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview) and [skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices) (Anthropic). Progressive disclosure, description rules, 500-line body, one-level references.
- [MCP specification, 2025-11-25, tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools). Consent, input validation, access control, rate limits, output sanitization, annotations untrusted.
- [MCP security best practices, 2026-07-28](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices). Confused deputy, token passthrough, SSRF, scope minimization. The [2026-07-28 specification](https://modelcontextprotocol.io/specification/2026-07-28) is the current revision for remote servers.
- [OWASP MCP Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/MCP_Security_Cheat_Sheet.html). Least privilege at the data source, schema pinning, sandboxing, approval bound to the call.
- [MCP server best practices: transport, security, and tool design](https://modelcontextprotocol.info/docs/best-practices/) (community guide keyed to the 2026-07-28 text). Deployment shape, stateless handles, model-visible tool errors.
- [Agent development lifecycle](https://www.langchain.com/blog/the-agent-development-lifecycle) and [LangSmith CI/CD evaluations](https://docs.langchain.com/langsmith/cicd-pipeline-example). Datasets, trajectory evals, experiments, traces.
- [Going to production](https://docs.langchain.com/oss/python/deepagents/going-to-production) (LangChain). `thread_id`, per-run user context, Agent Server.
- [LangGraph in production](https://fwdpod.com/insights/langgraph-in-production) (October 2026, checked against LangChain docs). Checkpointers, durability modes, interrupt resume behavior.
