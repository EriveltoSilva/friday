# BAIO · backend

A API do BAIO: o gateway com que falam a app web, a app desktop e a voz. Contas, conversas
guardadas, projetos, o agente (Gemini ou DeepSeek, em streaming), tokens de voz do Gemini
Live e, enquanto o PC não é um "node" emparelhado, o palco e os ficheiros deste computador.

O que queremos construir: [`../Docs/PRD.md`](../Docs/PRD.md) · o que já está feito:
[`../Docs/ROADMAP.md`](../Docs/ROADMAP.md) · regras de código: [`CLAUDE.md`](CLAUDE.md).

## Correr

```bash
docker compose up -d                 # PostgreSQL em 127.0.0.1:5433
cp .env.example .env                 # chaves (nunca vão para o git)
cp config.example.json config.json   # nome, pastas de notas, media
uv sync
uv run task dev                      # aplica as migrações e arranca em 127.0.0.1:8000
```

Documentação interativa: <http://127.0.0.1:8000/api/v1/docs>. Todas as rotas vivem em
`/api/v1`; a app web e a desktop encaminham o seu `/api/*` para lá.

| Tarefa | O quê |
|---|---|
| `uv run task dev` | servidor com recarga automática |
| `uv run task start` | servidor sem recarga |
| `uv run task check` | formato, lint e testes com cobertura (≥ 95%): o mesmo que o CI |
| `uv run task format` | formata e corrige o que o ruff souber |
| `uv run alembic revision --autogenerate -m "..."` | nova migração depois de mudar um modelo |

Os testes usam a base `jarvis_test` do docker (sem ela, os de base de dados são saltados) e
um modelo falso: nunca gastam chamadas reais.

## Módulos

| Pasta | O quê | Rotas |
|---|---|---|
| `src/core/` | configuração, base de dados, erros, segurança (JWT, argon2), caminhos | — |
| `src/auth/` | criar conta, entrar, quem sou, mudar a palavra-passe | `/auth/*` |
| `src/identity/` | utilizadores e papéis (`user`, `admin`, `auditor`) | — |
| `src/chats/` | conversas, mensagens, resposta em streaming (SSE), voltas de voz | `/chats/*` |
| `src/projects/` | conversas agrupadas, com instruções que o agente segue | `/projects/*` |
| `src/agents/` | o agente: fornecedores de modelos, persona, contexto, resumos, títulos | — |
| `src/devices/` | PCs emparelhados com cada utilizador e a ligação deles (WebSocket); o que nunca se toca no PC | `/devices/*` |
| `src/connections/` | as apps de cada utilizador por MCP (Linear, Notion…), com a chave cifrada | `/connections/*` |
| `src/jobs/` | o worker: agentes em segundo plano (a equipa, o revisor), tarefas agendadas, notificações | `/agents/*` `/scheduled-jobs/*` `/notifications` |
| `src/voice/` | tokens de uso único para o Gemini Live (palco e web); a voz clássica local (Whisper, Piper) | `/voice/*` |
| `src/stage/` | o palco e este PC: presença, board, notas, media, ficheiros, rato/teclado | `/config` `/presence` `/tree` `/note` `/props` `/media/*` `/cmd` `/state` `/fs/*` `/desktop` |

Cada módulo segue o mesmo padrão: `routes.py` (HTTP) → `services.py` (lógica) →
`repositories.py` (consultas) sobre `models.py`, com os DTOs em `schemas.py`.

## Rotas principais

| Rota | O quê |
|---|---|
| `POST /auth/signup` `{username, email, full_name, password}` | criar conta → `{access_token}` |
| `POST /auth/token` `{username, password}` | entrar, com o username ou o email → `{access_token}` |
| `GET /auth/me` · `PUT /auth/me/password` | quem sou · mudar a palavra-passe |
| `GET/POST /chats` | as minhas conversas (`?project_id=` para filtrar) · nova conversa |
| `GET/PATCH/DELETE /chats/{id}` | uma conversa · mudar `title`/`pinned`/`project_id` · apagar |
| `GET /chats/{id}/messages` | as mensagens, por ordem |
| `POST /chats/{id}/messages` `{content}` | perguntar: a resposta chega em SSE (`delta`, `done`, `error`) |
| `GET /chats/models` | os modelos para escolher (por agora só o que está em uso está disponível) |
| `GET /chats/engines` | os agentes para tarefas complexas (Claude Code, Codex): no meu PC e no servidor |
| `POST /chats/{id}/voice` `{user, assistant}` | guardar uma volta da conversa de voz |
| `GET /chats/{id}/files` · `GET /chats/{id}/files/{path}` | o que o agente escreveu na pasta da conversa · descarregar |
| `GET /agents?chat_id=` · `GET /agents/{id}` | os meus agentes em segundo plano · um, com o relatório |
| `POST /agents/{id}/answer` `{approve}` · `/tell` `{message}` · `/stop` | o sim que espera · um recado · parar |
| `GET /agents/{id}/files/{path}` · `GET /agents/{id}/zip` | os ficheiros que fez, um a um ou em ZIP |
| `GET /scheduled-jobs` · `PATCH/DELETE /scheduled-jobs/{id}` · `POST .../run` | tarefas agendadas: pausar, apagar, correr já |
| `GET /notifications` · `POST /notifications/read` | o que aconteceu enquanto estava fora · marcar como lidas |
| `GET/PATCH/DELETE /connections[/{id}]` | as ligações MCP (adicionadas a pedir ao agente) |
| `GET/POST /projects` · `GET/PATCH/DELETE /projects/{id}` | projetos: nome, descrição, instruções |
| `POST /devices/pairings` | código de 6 dígitos para emparelhar um PC (10 minutos) |
| `POST /devices/pair` `{username, code, name, platform}` | o PC troca o código pelo seu token (mostrado uma vez) |
| `GET /devices` · `DELETE /devices/{id}` | os meus PCs (e se estão ligados); desemparelhar |
| `POST /devices/stop` | parar o que os meus PCs estão a fazer |
| `WS /devices/connect?token=` | a ligação do PC (protocolo em `src/devices/hub.py`); a API corre com 1 worker |
| `POST /voice/web-token` `{chat_id?}` | token de voz para a app web (precisa de sessão) |
| `POST /voice/token` | token de voz para o palco, com as ferramentas do palco |
| `POST /voice/transcribe` (WAV 16 kHz) | voz clássica: o que foi dito (faster-whisper; `uv sync --extra voice`) |
| `POST /voice/speak` `{text}` | voz clássica: a frase em WAV (Piper pt-PT) |

O token de sessão é um JWT que vai em `Authorization: Bearer ...`. O contexto é gerido aqui,
não no browser: cada pergunta segue com a persona, quem pergunta, a data, as instruções do
projeto, um resumo da parte antiga da conversa e as mensagens recentes que couberem em
`chat_context_chars`. Quando uma conversa passa de `chat_fold_after` mensagens por resumir,
as mais antigas são resumidas em segundo plano. A primeira resposta dá o título à conversa.

Quem responde depende de `BAIO_CHAT_PROVIDER`. Por omissão (`auto`) é a DeepSeek quando há
`DEEPSEEK_API_KEY`, e o Gemini caso contrário. Qualquer modelo pesquisa na web (`web_search`, pelo
Gemini com Google Search) e lê páginas públicas (`web_fetch`); os comandos correm numa caixa de areia
docker sem rede (`run_command`). O trabalho longo vai para agentes em segundo plano, num worker que
arranca com a API (`BAIO_WORKER_ENABLED`). A voz é sempre Gemini Live.

### Escalar (muitas instâncias)

- **API e workers:** quantas instâncias forem precisas. Os agentes saem da fila com `SKIP LOCKED`
  (`BAIO_WORKER_CONCURRENCY` por processo); podes ter instâncias só de API (`BAIO_WORKER_ENABLED=false`)
  e outras só de trabalho.
- **PCs (app desktop):** cada PC liga-se a uma instância qualquer. Um agente noutra instância chega
  ao PC pelo Postgres (`devices/relay.py`: uma mensagem na tabela e um `NOTIFY` para essa instância),
  sem broker. Uma instância que morre deixa de renovar os seus PCs e, ao fim de 3 minutos, contam
  como desligados.
- **Agente para tarefas complexas:** no PC do utilizador, o trabalho e a conta são dele. No
  servidor, corre num contentor por tarefa, no máximo `BAIO_ENGINE_CONCURRENCY` por processo de
  worker. Para crescer, junta workers.
- **Ficheiros de trabalho** (`BAIO_WORKSPACE_DIR`): com mais de uma máquina, têm de estar num
  volume partilhado. O agente escreve no worker e a API serve os ficheiros a partir de outra
  máquina. O docker de cada worker monta-os a partir desse volume.

## Voz (Gemini Live)

O browser pede um token e fala diretamente com o Gemini Live. A chave nunca sai do backend:
o token abre uma única sessão, tem de ser usado em 1 minuto e morre ao fim de 30. O modelo, a
persona (`persona_file`, por omissão `../agent/CLAUDE.md`), a voz, a língua e as ferramentas
ficam fechados no token. As ferramentas do palco (`src/voice/tools.py`) são executadas em
`runTool` no `desktop/src/lib/stage/engine.ts`: os nomes têm de ser iguais nos dois sítios.

| Definição | Por omissão |
|---|---|
| `voice_model` | `gemini-4-live` |
| `voice_language` | `pt-PT` |
| `voice_name` | vazio, a voz por omissão do modelo (ex.: `Charon`, `Kore`, `Puck`) |

## O palco e este PC

`src/stage/` lê e mexe neste computador: o explorador vê tudo debaixo de `files_root` (por
omissão `/`), e `/desktop` controla o rato e o teclado reais do Windows (através do
`powershell.exe`, que compila `desktop_helper.cs` uma vez). Por isso o servidor só escuta em
`127.0.0.1`: não o exponhas na rede. Quando o PC passar a ser um "node" emparelhado (PRD),
isto muda-se para a app desktop.

```bash
printf thinking > data/state/state                   # o anel mostra THINKING
curl -X POST localhost:8000/api/v1/cmd -H 'Content-Type: application/json' \
     -d '{"a":"present","title":"O PLANO","body":"..."}'   # um cartão no ecrã
curl localhost:8000/api/v1/state                     # o que está no ecrã
```

> `pyproject.toml` limita `opentelemetry<1.46`: o fastapi 0.165 dá erro em todos os pedidos
> com a 1.46.
