# ai-tools

Nossas ferramentas de IA num lugar só.

- [`team/`](team/): **team.py**, a equipe de agentes. Um agente chefe cria agentes (Claude, Codex, opencode, Ollama,
  Gemini, Copilot), manda tarefas, recebe relatórios e deixa os do mesmo assunto conversarem. Uma página local
  (o "escritório") mostra tudo lendo só um SQLite, sem gastar tokens.
- [`skills/`](skills/): skills nossas, sem repositório próprio: `console-*` (portar jogos de PS2 com PS2Recomp),
  `crash-out` (modo anti-alucinação) e `diagram-generator`. Copie a pasta para `~/.claude/skills`, `~/.codex/skills`
  ou `~/.config/opencode/skills`.
- [`INDICE.md`](INDICE.md): as skills e ferramentas de terceiros que usamos, com o link do GitHub de cada uma.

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
