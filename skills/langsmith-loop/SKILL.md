---
name: langsmith-loop
description: Run the shop question set on the ReAct agent, rewrite the system prompt from the failures, and repeat until every case passes. Use when a prompt should be improved against the LangSmith cases.
agent: loop
---

# LangSmith loop

This skill runs the loop. It does not add an agent. Each round asks the existing ReAct agent the questions in references/cases.md, then rewrites that agent's system prompt.

Run it with:

```powershell
python skills/langsmith-loop/scripts/run_loop.py --local-only
```

Leave off `--local-only` to upload the final prompt as a LangSmith experiment after the loop.

## Steps

1. Start from a prompt with no tool instructions. The first round fails.
2. Ask the ReAct agent every question in references/cases.md.
3. A case passes only when the answer contains every required phrase and the tool calls match, in order.
4. If every case passed, stop and report the prompt.
5. If any case failed, open references/revision-rules.md. Add the first instruction whose cases still fail and that is not already in the prompt. Add one instruction per round. Keep every instruction already in the prompt.
6. Run the full question set again on the ReAct agent with the revised prompt.
7. Repeat until every case passes. Stop after 4 rounds even if a case still fails, and report the remaining failures.

## Report

For each round, give the round number, how many cases passed, the instruction added before that round, and the failing case names. End with the final system prompt.
