# team.py: equipe de agentes com escritório

Um agente pai ("chefe", por exemplo o Claude Code da conversa) cria agentes menores ou equivalentes, manda tarefas,
recebe relatórios e deixa os que estão no mesmo assunto conversarem entre si. Tudo aparece numa página local com os
bonequinhos de cada modelo. A página só lê um banco SQLite: **não gasta tokens**.

## Uso pelo chefe

```
python team.py ui                                   # http://127.0.0.1:8765/ (servidor local, sem modelo)
                                                    # não precisa: spawn e ask abrem o escritório sozinhos
python team.py spawn Ada --model haiku --topic build --cwd /caminho/do/projeto "tarefa em texto"
python team.py spawn --model sonnet --topic build --task-file tarefa.md      # nome automático
python team.py status                               # uma linha por agente
python team.py wait [NOMES] [--timeout 540]         # espera sem gastar tokens; imprime relatórios e mensagens
python team.py inbox                                # relatórios e mensagens ao chefe ainda não lidos
python team.py feed [--topic T] [-n 30]             # conversa recente
python team.py send Ada "texto"   |   python team.py send "#build" "texto"
python team.py ask Ada "pergunta de continuação"    # retoma um agente que terminou (Claude mantém o contexto)
python team.py stop Ada | --all        python team.py log Ada        python team.py clear
```

Skills recomendadas (em `~/.claude/skills` e `~/.codex/skills`; links no [índice](../README.md#índice)): antes de escrever a tarefa de um
agente use `delegation` (objetivo, armadilhas, como provar) e `writing-for-agents` (tarefa curta e com critério de
"pronto"); ao receber o relatório, `delegation` § "When it comes back" (conferir o disco, rodar de novo os testes) e
`agent-run-forensics` (confere o que o agente diz ter feito contra o transcript dele, Claude ou Codex: `claim_checker.py`).
Agentes Claude e Codex enxergam `karpathy-guidelines` (mudança mínima e cirúrgica), `break-ai-fix-loops`,
`diagnosing-bugs`, `crash-out` e as `console-*` (PS2Recomp).

`wait` volta quando todos terminam **ou** quando um agente manda mensagem direta ao chefe (`--ignore-messages`
espera só o fim). Para esperas longas, rode em segundo plano.

### Modelos (`--model`)

| valor | executor |
| --- | --- |
| `haiku`, `sonnet`, `opus`, `fable`, `claude-...` | Claude Code headless (atividade ao vivo, custo, `ask` com contexto) |
| `gemini[:modelo]` | Gemini CLI |
| `codex[:modelo]` | Codex CLI |
| `opencode:<provedor/modelo>` | opencode (modelos grátis, Ollama cloud) |
| `ollama:<modelo>` | Ollama: modelo `...cloud` roda no opencode; modelo local roda no lagent |
| `lagent:<modelo local>` | lagent (o agente para modelos locais do Ollama; `LAGENT_HOME` muda a pasta) |
| `copilot[:modelo]` | Copilot CLI |
| `mock`, `mock:tired`, `mock:gone`, `mock:fail`, `mock:opus`... | sem modelo: roteiro de demonstração, 0 tokens |

**Ordem de preferência:** Codex → opencode nuvem (modelos deles) → Ollama nuvem → Gemini →
Copilot → Claude. Só use `haiku`/`sonnet`/`opus`/`fable` quando nenhum dos outros estiver disponível (sem cota, fora
do ar) ou tiver falhado na tarefa. Quando a cota de um deles voltar, passe o trabalho dos agentes Claude para ele.

### Agente líder com sub-agentes

`spawn ... --can-spawn` (ou `python team.py grant NOME` num agente que já existe; `--off` tira) dá a um agente o
poder de criar sub-agentes. Ele ganha `spawn`, `status`, `wait`, `ask` e `stop`, só sobre os próprios sub-agentes,
que respondem a ele (o chefe também vê os relatórios). Regras: grátis primeiro (Codex → opencode → Ollama nuvem →
Gemini → Copilot), mas o líder pode escolher `haiku`/`sonnet`/`opus` quando achar melhor; `fable` é recusado; no
máximo `TEAM_SUB_MAX` (3) trabalhando ao mesmo tempo; sub-agente não cria outros. O líder continua responsável
pelo resultado e pela ordem de quem compila/roda o jogo.

### Conta pequena

Quando a conta principal do Claude esgota e o trocador de contas passa para a conta secundária
(`TEAM_SMALL_ACCOUNT`, padrão `secundaria`), só **um opus** pode trabalhar nela. `spawn`/`ask` recusam qualquer outro agente Claude, e o `boss_watch.py` para na hora os
agentes Claude que passarem disso (fica o opus nomeado em `runs/keep_on_small.txt`, senão o opus mais antigo). Os
ajudantes grátis (Codex, opencode, Ollama, Gemini, Copilot) seguem normalmente. Código: `team/accounts.py`.

`--tools read` deixa um agente Claude só com leitura + shell Python; o padrão `full` libera edição e shell.
`--budget USD` limita o gasto de um agente Claude.

## O que cada agente sabe fazer

O executor entrega ao agente o papel, os comandos e a tarefa. No shell dele:

```
python team.py say "texto"         # para todos do mesmo assunto
python team.py tell NOME "texto"   # para um agente, ou "boss"
python team.py read                # mensagens ainda não vistas
python team.py who                 # quem está no assunto e fazendo o quê
```

A última mensagem do agente é o relatório ao chefe (gravado e mostrado em `inbox`/`wait`).

## O escritório

A sala é um palco fixo de 1600x900 que se ajusta à tela (monitor, TV, 4K) sem rolagem; o botão **Painel**
mostra ou esconde as conversas (em telas estreitas ele começa escondido). O escritório abre sozinho quando um
agente começa a trabalhar e nenhuma página está aberta (`TEAM_NO_UI=1` desliga). Os bonecos entram pela porta e
andam entre os lugares; a animação é só CSS no navegador.

- **Mesas por assunto** (tapetes coloridos): quem está trabalhando; a linha sob o boneco é a ferramenta em uso.
- **Sala de reunião** (direita, em cima): quem falou no assunto nos últimos 20 s vai até a mesa, com o balão da fala.
- **Cantinho do café** (direita, embaixo): quem terminou ou foi parado toma café no sofá.
- **Dormitório** (esquerda, camas vazias): quem esgotou (limite de uso, cota, créditos, orçamento, serviço
  recusando) anda até uma cama e deita; em cima, `volta em 2h14m` quando a mensagem do CLI diz quando o limite
  reinicia, ou `talvez não volte` quando não há previsão. Um CLI que fica tentando de novo para sempre é parado
  depois de 3 recusas do serviço, e todo agente tem um teto de 60 min (`TEAM_TIMEOUT_MIN`).
- Quem terminou vai embora da sala 30 min depois (`TEAM_GONE_MIN`); continua em `status`, `log` e `ask`.
- A página só reabre sozinha se nenhuma aba pediu o estado nos últimos 15 min.
- Falar com o chefe: no campo de mensagem escolha **Chefe (Claude)**; a mensagem interrompe o `wait` do chefe na hora.
- Cor do boneco = família do modelo (haiku verde, sonnet laranja, opus roxo, fable rosa, gemini azul, ...).
- Painel lateral: conversas, detalhes do agente (tarefa, tokens, custo, relatório), parar um agente e mandar
  mensagem como chefe para um agente ou `#assunto`.

### No celular

`python team.py ui` imprime também o endereço para outro aparelho na mesma rede Wi-Fi, por exemplo
`http://<ip-do-pc>:8765/?k=CHAVE`. A chave (`runs/office-key.txt`) é exigida de tudo que não for o próprio PC,
porque a página pode mandar mensagens e parar agentes. Em tela estreita a sala fica em cima e o painel embaixo, com
a aba **Equipe** (lista dos agentes; toque para ver tarefa e relatório). `TEAM_UI_LAN=0` volta a atender só o PC.

## Arquivos

```
team.py            CLI do chefe e dos agentes
boss_watch.py      vigia sem modelo: uma linha para cada coisa que o chefe precisa ver (rode em segundo plano)
team/store.py      banco (runs/team.db): agentes, mensagens
team/backends.py   linha de comando de cada CLI, leitura do stream do Claude, detecção de esgotamento
team/runner.py     vida de um agente (processo próprio, runs/team/<nome>/)
team/office.py     abre o escritório sozinho (servidor + navegador)
team/server.py     servidor HTTP local da página
team/ui/index.html a página
```

Testes: `python -m unittest tests.test_team`.
