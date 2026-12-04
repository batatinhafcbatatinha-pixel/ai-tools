# ai-tools

[Português (Brasil)](../README.md) | **English**

- [`team/`](../team/): **team.py**, the agent team (full manual in [`team/README.md`](../team/README.md)). A lead agent creates agents (Claude, Codex, opencode, Ollama,
  Gemini, Copilot), assigns tasks, receives reports and lets agents on the same topic talk to each other. A local page
  (the "office") shows everything by reading only a SQLite database, without spending tokens.
- [**agentseat**](https://github.com/batatinhafcbatatinha-pixel/agentseat) (its own repository): our computer-use MCP, in Rust, for Windows. The AI uses one window (an app, a game) in the background while you use the rest;
  it replaces Windows-MCP, Open Computer Use and computer-use-mcp.
- [`claude-hud/`](../claude-hud/) (manual in Portuguese): extras for the Claude Code UI: a mod with a token counter
  (5h/week), the status of the installed AI CLIs and a button that opens **Claude Dash**, a live dashboard of your
  sessions. No tokens spent.
- [**claude-accounts**](https://github.com/batatinhafcbatatinha-pixel/claude-accounts) (our fork of
  [SrDarf/claude-accounts](https://github.com/SrDarf/claude-accounts)): switch the Claude Code account without logging
  in again (`claude --accounts`, `claude --account <account>`, `/conta`). The fork adds `claude --conta <account>`,
  which opens another account in a separate profile without changing the account of the Claude sessions already
  running, and shows each account's plan (Pro/Max).
- [`skills/`](../skills/): skills without their own repository (currently: `diagram-generator`). Copy the folder to `~/.claude/skills`, `~/.codex/skills`
  or `~/.config/opencode/skills`.

## team.py

Python 3.10+, standard library only. The CLIs of the models you plan to use must be on the PATH.

```
cd team
python team.py spawn Ada --model codex --topic build --cwd /caminho/do/projeto "tarefa"
python team.py status
python team.py wait
python team.py ui            # escritório em http://127.0.0.1:8765/
python -m unittest tests.test_team
```

`python team.py --help` lists all commands and models. State lives in `team/runs/` (ignored by git).
Variables: `TEAM_DB`, `TEAM_EFFORT`, `TEAM_SUB_MAX`, `TEAM_SMALL_ACCOUNT`, `LAGENT_HOME`, `TEAM_NO_UI`.

## Index

Third-party skills and tools we use: just the title and the link, the code stays in each author's repository.

### Third-party skills (Claude Code, Codex, opencode)

| Skill | Link |
| --- | --- |
| agent-run-forensics | https://github.com/alirezarezvani/claude-skills/tree/main/engineering/skills/agent-run-forensics |
| benchmark-optimization-loop | https://github.com/affaan-m/ECC/tree/main/skills/benchmark-optimization-loop |
| break-ai-fix-loops | https://github.com/twoicewoo/awesome-copilot |
| console-* (11 skills: porting PS2 games to PC) | https://github.com/Jakeschincariol/console-skill |
| crash-out | https://github.com/Jakeschincariol/claude-illegal-codes/tree/main/crash-out |
| claudeception | https://github.com/blader/Claudeception |
| delegation | https://github.com/phuryn/product-engineering/tree/main/agent-teams/skills/delegation |
| diagnosing-bugs | https://github.com/mattpocock/skills/tree/main/skills/engineering/diagnosing-bugs |
| handoff | https://github.com/mattpocock/skills/tree/main/skills/productivity/handoff |
| karpathy-guidelines | https://github.com/multica-ai/andrej-karpathy-skills/tree/main/skills/karpathy-guidelines |
| memory-review | https://github.com/alirezarezvani/claude-skills/tree/main/engineering-team/self-improving-agent/skills/memory-review |
| pdf | https://github.com/anthropics/skills/tree/main/skills/pdf |
| reverse-engineer-anything | https://github.com/morluto/rea |
| skill-retro | https://github.com/alirezarezvani/claude-skills/tree/main/engineering/skill-retro |
| skill-security-auditor | https://github.com/alirezarezvani/claude-skills/tree/main/engineering/skills/skill-security-auditor |
| writing-for-agents | https://github.com/mattpocock/skills/tree/main/skills/productivity/writing-for-agents |
| Superpowers (plugin with several skills) | https://github.com/obra/superpowers |

### Third-party tools (MCPs and utilities)

| Tool | Link |
| --- | --- |
| REA (reverse engineering with agents, MCP) | https://github.com/morluto/rea |
| claude-accounts (switch the Claude Code account) | https://github.com/SrDarf/claude-accounts (our fork: https://github.com/batatinhafcbatatinha-pixel/claude-accounts) |
| RTK (fewer tokens in commands) | https://github.com/rtk-ai/rtk (our fork: https://github.com/batatinhafcbatatinha-pixel/rtk) |
| context-mode (tool output kept out of context) | https://github.com/mksglu/context-mode (our fork: https://github.com/batatinhafcbatatinha-pixel/context-mode) |
| Ghidra | https://github.com/NationalSecurityAgency/ghidra |
| GhydraMCP (Ghidra via MCP) | https://github.com/starsong-consulting/GhydraMCP |
| IDA Pro MCP | https://github.com/mrexodia/ida-pro-mcp |
| PS2Recomp (used by the `console-*` skills) | https://github.com/ran-j/PS2Recomp |
