# claude-hud

Extras para a interface do Claude Code (CLI), feitos por nós. Nada aqui conversa com o modelo: custo zero de tokens.

- [`mod/ia-hud/`](mod/ia-hud/): um mod do Claude Code que põe uma faixa acima do prompt com:
  - **◂ Tokens**: passe o mouse para ver o uso da janela de 5 horas e da semana (barras coloridas e quando reinicia);
  - **◂ IA**: status dos CLIs instalados (`gemini`, `codex`, `copilot`, `claude`), checados com `--version`, e um botão "Recarregar";
  - **▣ Dash**: botão que abre o dashboard abaixo numa nova aba do Windows Terminal.
- [`dashboard/`](dashboard/): **Claude Dash**, painel em tempo real das sessões do Claude Code (o que cada sessão está
  fazendo, ferramentas usadas, arquivos editados, uso). Lê os transcripts em `~/.claude/projects` e, se configurada, a
  status line abaixo. Teclas: `1`-`9` filtra uma sessão, `0` mostra todas, `q` sai.
  - `statusline.py`: status line curta (`modelo | ctx 40% | 5h 12%`) que também grava o JSON recebido em
    `dashboard/status/` para o dashboard mostrar limites, custo e contexto.
  - `launch.py`: abre o dashboard numa nova aba (Windows Terminal, ou uma janela `start`) se ele ainda não estiver aberto.

Hoje é para **Windows** (o mod chama `cmd /c`, o `launch.py` usa a API do Windows para checar o processo).

## Instalar

Requisitos: Claude Code com suporte a mods, Python 3 e `pip install rich`.

```
# dashboard
mkdir %USERPROFILE%\.claude\dashboard
copy claude-hud\dashboard\*.py %USERPROFILE%\.claude\dashboard\

# mod
xcopy /E /I claude-hud\mod\ia-hud %USERPROFILE%\.claude\mods\ia-hud
```

Depois, em `~/.claude/settings.json`, carregue o mod e (opcional) use a status line:

```json
{
  "env": { "CLAUDE_CODE_PLUGIN_DIRS": "C:\\Users\\<voce>\\.claude\\mods\\ia-hud" },
  "statusLine": { "type": "command", "command": "python \"C:/Users/<voce>/.claude/dashboard/statusline.py\"" }
}
```

Reinicie o Claude. O botão **▣ Dash** procura o dashboard em `%USERPROFILE%\.claude\dashboard\launch.py`; para abrir
sem o mod: `python %USERPROFILE%\.claude\dashboard\claude_dash.py`.

Os tipos da API de mods (`mod/ia-hud/.claude-plugin/types/`) não vêm no repositório: o próprio Claude Code os gera.
