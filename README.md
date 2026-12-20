# ai-tools

**Português (Brasil)** | [English](docs/README.en.md)

- [`team/`](team/): **team.py**, a equipe de agentes (manual completo em [`team/README.md`](team/README.md)). Um agente chefe cria agentes (Claude, Codex, opencode, Ollama,
  Gemini, Copilot), manda tarefas, recebe relatórios e deixa os do mesmo assunto conversarem. Uma página local
  (o "escritório") mostra tudo lendo só um SQLite, sem gastar tokens.
- [**agentseat**](https://github.com/batatinhafcbatatinha-pixel/agentseat) (repositório próprio): nosso MCP de uso do
  computador, em Rust, para Windows. A IA usa uma janela (um app, um jogo) em segundo plano enquanto você usa o resto;
  substitui Windows-MCP, Open Computer Use e computer-use-mcp.
- [`claude-hud/`](claude-hud/): extras para a interface do Claude Code: um mod com contador de tokens (5h/semana),
  status das IAs instaladas e um botão que abre o **Claude Dash**, painel em tempo real das sessões. Sem gastar tokens.
- [**claude-accounts**](https://github.com/batatinhafcbatatinha-pixel/claude-accounts) (nosso fork de
  [SrDarf/claude-accounts](https://github.com/SrDarf/claude-accounts)): troca a conta do Claude Code sem relogar
  (`claude --accounts`, `claude --account <conta>`, `/conta`). O fork adiciona `claude --conta <conta>`, que abre outra
  conta num perfil separado sem trocar a conta dos Claude que já estão rodando, e mostra o plano (Pro/Max) de cada conta.
- [**ReMynd**](https://remyndai.com) - Aplicativo desktop para macOS que dá ao seu computador memória fotográfica local para você e seus agentes de IA. Captura janelas em foco e faz transcrição local de áudio no seu Mac, salvo no seu computador por padrão.
- [`skills/`](skills/): skills sem repositório próprio (hoje: `diagram-generator`). Copie a pasta para `~/.claude/skills`, `~/.codex/skills`
  ou `~/.config/opencode/skills`.

## team.py

Python 3.10+, só biblioteca padrão. Os CLIs dos modelos que você for usar precisam estar no PATH.

```
cd team
python team.py spawn Ada --model codex --topic build --cwd /caminho/do/projeto "tarefa"
python team.py status
python team.py wait
python team.py ui            # escritório em http://127.0.0.1:8765/
python -m unittest tests.test_team
```

`python team.py --help` lista todos os comandos e modelos. O estado fica em `team/runs/` (ignorado pelo git).
Variáveis: `TEAM_DB`, `TEAM_EFFORT`, `TEAM_SUB_MAX`, `TEAM_SMALL_ACCOUNT`, `LAGENT_HOME`, `TEAM_NO_UI`.

## Índice

Skills e ferramentas de terceiros que usamos: só o título e o link, o código fica no repositório de cada autor.

### Skills de terceiros (Claude Code, Codex, opencode)

| Skill | Link |
| --- | --- |
| agent-run-forensics | https://github.com/alirezarezvani/claude-skills/tree/main/engineering/skills/agent-run-forensics |
| benchmark-optimization-loop | https://github.com/affaan-m/ECC/tree/main/skills/benchmark-optimization-loop |
| break-ai-fix-loops | https://github.com/twoicewoo/awesome-copilot |
| console-* (11 skills: portar jogos de PS2 para PC) | https://github.com/Jakeschincariol/console-skill |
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
| Superpowers (plugin com várias skills) | https://github.com/obra/superpowers |

### Ferramentas de terceiros (MCPs e utilitários)

| Ferramenta | Link |
| --- | --- |
| REA (engenharia reversa com agentes, MCP) | https://github.com/morluto/rea |
| claude-accounts (trocar a conta do Claude Code) | https://github.com/SrDarf/claude-accounts (nosso fork: https://github.com/batatinhafcbatatinha-pixel/claude-accounts) |
| RTK (menos tokens nos comandos) | https://github.com/rtk-ai/rtk (nosso fork: https://github.com/batatinhafcbatatinha-pixel/rtk) |
| context-mode (saída das ferramentas fora do contexto) | https://github.com/mksglu/context-mode (nosso fork: https://github.com/batatinhafcbatatinha-pixel/context-mode) |
| Ghidra | https://github.com/NationalSecurityAgency/ghidra |
| GhydraMCP (Ghidra via MCP) | https://github.com/starsong-consulting/GhydraMCP |
| IDA Pro MCP | https://github.com/mrexodia/ida-pro-mcp |
| PS2Recomp (usado pelas skills `console-*`) | https://github.com/ran-j/PS2Recomp |
