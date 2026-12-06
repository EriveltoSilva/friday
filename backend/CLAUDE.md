# CLAUDE.md

Architectural directives for the BAIO backend: FastAPI + SQLAlchemy 2.0 (async) + PostgreSQL.
What BAIO is and where it is going: `../Docs/PRD.md`; what is done: `../Docs/ROADMAP.md`.

Keep it simple: plain FastAPI (APIRouter, Depends, pydantic-settings), no DI containers,
plugin registries or event buses. Add structure only when a concrete need appears.

## Stack

- Python 3.12+, managed with `uv` (`pyproject.toml` + `uv.lock`; no requirements.txt)
- FastAPI, pydantic v2 DTOs, pydantic-settings
- SQLAlchemy 2.0 **async** API, PostgreSQL through **psycopg 3** (the same
  `postgresql+psycopg://` URL is used async by the app and sync by Alembic)
- Alembic for migrations, applied automatically at start-up
- argon2 passwords, JWT (HS256) sessions; SSO with Entra ID comes later
- Models: Gemini (text and Gemini Live voice) and DeepSeek (cheap, for development)

## Commands (from `backend/`)

```bash
docker compose up -d          # PostgreSQL on 127.0.0.1:5433 (databases jarvis and jarvis_test)
uv sync                       # install (uv sync --extra voice: the classic voice's models)
uv run task dev               # API with auto-reload on 127.0.0.1:8000; migrates on start
open http://127.0.0.1:8000/api/v1/docs

uv run alembic revision --autogenerate -m "description"
uv run alembic upgrade head   # also done at start-up
uv run alembic check          # do the models match the migrations?

uv run task format            # ruff format + fix
uv run task check             # format-check, lint, tests with coverage: the CI gate
uv run task doctor            # is it ready? the /health/ready checks as JSON (exit 1 on a failure)
uv run task evals             # the regression questions on the default model (--model, --only)
```

## Architecture

```
backend/
├── alembic/                 migrations (env.py imports core/database/models_registry)
├── src/
│   ├── main.py              app composition: routers, exception handlers, lifespan
│   ├── core/                shared infrastructure
│   │   ├── config.py        Settings (config.json, .env, BAIO_*); SettingsDep
│   │   ├── database/        Base, mixins, async engine, get_db/DbSession, migrate(),
│   │   │                    models_registry.py, seeds.py
│   │   ├── exceptions/      AppException and subclasses; handlers.py
│   │   ├── security.py      passwords, JWT, CurrentUser
│   │   ├── redact.py        redact(text), redact_args(args): keys, tokens, emails, long numbers
│   │   ├── search.py        fuse(rankings, weights): weighted reciprocal rank fusion (k=60)
│   │   └── filesystem.py    safe_join, resolve, find_places (paths on this computer)
│   ├── auth/                signup, login, me, password            /auth/*
│   ├── identity/            users, roles, settings                  /admin/users/*, /me/settings
│   ├── brief/               the day's brief by sections (sources, compose: checked against
│   │                        the facts), kept per day; activity; reminders; Open-Meteo
│   │                        /me/brief*, /me/activity, /me/reminders/*
│   ├── chats/               conversations and messages, streaming   /chats/*
│   │                        channels/: Telegram, WhatsApp, Slack, Discord, webhook, Teams,
│   │                        email; others.py: Google Chat, SMS  /channels/*
│   ├── projects/            conversations grouped, with instructions /projects/*
│   ├── agents/              the agent: providers, tools, the loop, runs, memory,
│   │                        the persona (versioned)                 /admin/persona/*
│   ├── memories/            what the BAIO knows about each user     /me/memories/*
│   ├── skills/              procedures: mine, learned (validated), the organisation's
│   │                        (signed), installed from GitHub        /skills/*, /admin/skills/*
│   ├── devices/             PCs paired with a user, their WebSocket /devices/*
│   │                        (hub.py: the protocol; safety.py: apps never touched, risky clicks)
│   ├── connections/         the user's apps through MCP (keys sealed) /connections/*
│   ├── connectors/          the user's accounts (Microsoft 365, Google…): OAuth, sync in the
│   │                        worker with a cursor, the personal index (RRF)   /connectors/*
│   │                        (http.transport: swapped for a fake in tests)
│   ├── jobs/                the worker (tbl_jobs, FOR UPDATE SKIP LOCKED) and what it runs:
│   │                        background agents (crew.py, runner.py, news.py), scheduled jobs
│   │                        (schedule.py), notifications   /agents/*, /scheduled-jobs/*, /notifications
│   ├── voice/               Gemini Live tokens; the classic voice   /voice/*
│   │                        (Whisper + Piper here, `--extra voice`)
│   └── stage/               the desktop stage and this PC: presence, board, notes,
│                            media, file explorer, mouse/keyboard    /config, /fs/*, ...
│                            (/state, /fs/*, /desktop need a session)
└── tests/                   mirrors src/ (tests/<module>/test_*.py)
```

Every router is mounted under `settings.api_prefix` (`/api/v1`); `/health` (alive) and
`/health/ready` (database, migrations, keys, worker, relay: `src/health.py`, also
`uv run task doctor`) are the only routes outside it. The web app (Next) and the desktop app (Vite/Electron) proxy their own
`/api/*` to `<backend>/api/v1/*`, so browsers never call the backend cross-origin.

### Domain modules (`src/<domain>/`)

| File | Responsibility |
|---|---|
| `models.py` | SQLAlchemy ORM models |
| `schemas.py` | Pydantic v2 DTOs (request/response) |
| `services.py` | Business logic; never touches the HTTP layer |
| `repositories.py` | Queries and ORM interactions |
| `routes.py` | HTTP layer: thin, delegates to the service |
| `enums.py` | Domain enums (when needed) |
| `README.md` | Only for modules others depend on: their public surface |

A module only has the files it needs.

**Cross-domain imports:** a module may import another's `models`, `repositories`,
`schemas` and `enums`; **never** its `services` or `routes`. Shared logic goes to `core/`.

### `agents/` — the agent

Not a CRUD domain: it is the brain the channels (text, voice, later routines and the
desktop) share.

| File | What |
|---|---|
| `providers/` | one module per model provider (`stream`, `complete`); which one answers. `openai_compat.py` (DeepSeek, `local.py`: the bank's server as `local:<id>`, `pc.py`: the Ollama of the user's PC as `pc:<name>`, through devices/hub, never a cloud fallback) |
| `prompts.py` | the persona and the prompts of small jobs (titles, summaries) |
| `context.py` | pure functions that build what the model sees from a conversation |
| `runtime.py` | `stream_answer`, `complete`, `embed`, `make_title`, `summarize` |
| `errors.py` | the error catalog: stable codes (E10…) and short pt-PT lines; `explain(exc)`, `event(error)` |
| `tools/` | the tools, each with a risk: read, write, irreversible (needs the user's yes) |
| `loop.py` | model → tools → model, within the limits of a run (steps, seconds, tokens, stalls); the loop guard |
| `voice.py` | the tools a voice asks for: the same as text, and the same confirmations (a click, or the yes the client heard) |
| `compact.py` | a long run's context kept small: old results cut, repeats pointed at, then summarised once |
| `policy.py` | the verdict before every tool: safe, ask (confirmation), block |
| `dataflow.py` | tool results' labels (pessoal, segredo, externo); sensitive values followed by fingerprint: a secret never leaves through web/agents/MCP, personal data asks |
| `filters.py` | what the model streams but the user never sees |
| `limits.py` | providers out of quota/credit/down (`tbl_provider_limits`) and the fallback model |
| `routing.py` | a conversation with no model of its own: the simple or the strong model, by plain rules |
| `usage.py` | every model call's tokens, time and cost (`tbl_model_usage`): written by the loop and `runtime.complete` |
| `runs.py` | one run at a time per conversation (queue, cancel, reject), the tool audit; a run's end sets its outcome and duration |
| `audit.py` | the tamper-evident chain (`tbl_audit_log`): every ended run and tool call as a digest, HMAC-sealed over the previous link (`AUDIT_KEY`); `verify` |
| `quality.py` | the admin's Qualidade tab: per tool and per model stats, 👍/👎, runs as timelines (redacted), the audit check |
| `discovery.py` | once a night: tool sequences repeated in good runs become proposals the user validates |
| `evals.py` | `uv run task evals`: `evals/regression.json` asked to a model (first step only), compared with the last time |
| `memory.py` | facts about the user: the relevant ones for an answer (weighted RRF, trusted only), the extraction after it and when a conversation goes quiet; a fact learned after an external tool is untrusted |
| `workspace.py` | each user's files on the server: an area per chat, project or background agent, with a quota; `find` (by name, across all areas: `open_file`, served by `GET /me/files`) |
| `web.py` | `web_fetch` for any model: public addresses only (every redirect checked), the page's text |
| `sandbox.py` | `run_command` in a throwaway container (no network, limits) and the command classifier |
| `pages.py` | `check_page`: a complete page, nothing loaded from outside, before it is delivered |
| `models.py` | `Persona` (versioned), `AgentRun`, `ToolCall`, `ModelUsage`, `AuditEntry` |

It never imports a domain's services; domains call it (`src/jobs/runner.py` drives the same
loop for background agents, with `ToolContext.allowed`, `area` and `inbox`). `learning.py` proposes procedures
learned from a run (src/skills holds them); `tools/skills.py` lets the agent follow them.

## Key patterns

### Services as DI classes

```python
class ChatService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.chats = ChatRepository(db)

def get_chat_service(db: DbSession, settings: SettingsDep) -> ChatService:
    return ChatService(db, settings)
```

The provider function lives at the bottom of `services.py`. Routes take it as
`Service = Annotated[ChatService, Depends(get_chat_service)]`.

Modules without a database (`stage/`) use plain functions in their services.

### Settings

Routes and services get settings through `SettingsDep` (never a module-level global),
so tests swap them with `app.dependency_overrides[get_settings]`. Code outside a request
(background tasks, start-up) calls `get_settings()` or receives settings as an argument.

### Routes ↔ services contract

- Routes pass request DTOs to services; services return response DTOs
  (`EntityResponse.model_validate(orm)`), never ORM instances.
- Routes never read ORM attributes. HTTP-only concerns (SSE framing, headers,
  `FileResponse`, background tasks) stay in the route.
- Services raise `core.exceptions` (`BadRequestException` 400, `UnauthenticatedException`
  401, `UnauthorizedException` 403, `NotFoundException` 404, `ConflictException` 409,
  `UnsupportedMediaTypeException` 415, `NotConfiguredException` 501, `UpstreamException`
  502), **never** `HTTPException`. They all render as `{"detail": "..."}`, FastAPI's own
  shape, which the clients read.

### Responses

Endpoints return the resource or a plain list (`ChatResponse`, `list[ChatResponse]`):
that is the contract the web and desktop apps already use. When a list needs paging,
add `limit`/`offset` query params in a `<Entity>Query`, and a page wrapper then, not before.

### Streaming

`POST /chats/{id}/messages` (and `/retry`, `/tool-calls/{id}/confirm`) answer in
server-sent events: `delta`, `tool`, `confirm`, `error` (`detail` + `code`), `done`. The service saves the question,
then returns an async iterator of event dicts; the route frames them (`data: ...\n\n`)
with `Cache-Control: no-transform` so proxies don't buffer. Anything written after the
response started uses its own session (`get_sessionmaker()()`), never the request's.

### Models

- Inherit `UUIDPrimaryKeyMixin, TimestampMixin, Base`.
- Table names: `tbl_<plural_snake>`; foreign keys `<entity>_id` → `tbl_<entities>.id`.
- `DateTime` columns are timezone-aware (`Base.type_annotation_map`).

### DTO naming

| Kind | Pattern | Example |
|---|---|---|
| Create | `Create<Entity>Request` | `CreateChatRequest` |
| Partial update | `Patch<Entity>Request` | `PatchChatRequest` |
| Action | `<Action><Entity>Request` | `SendMessageRequest`, `ChangePasswordRequest` |
| Response | `<Entity>Response` | `ChatResponse` |
| List item | `<Entity>Summary` | `PlaceSummary` |
| Query params | `<Entity>Query` | `ChatQuery` |

Never `*DTO`, `*Model`, `*VO`, `*Data`. Response schemas built from ORM declare
`model_config = ConfigDict(from_attributes=True)`.

## Testing

- `uv run task test` runs pytest (pytest-asyncio, one event loop for the session) with
  coverage; it fails under 95%.
- API tests call the real app with `httpx.AsyncClient` + `ASGITransport` (base URL
  `http://test/api/v1`). Fixtures in `tests/conftest.py`: `client`, `settings` (database
  tests), `stage_settings` + `workspace` (stage tests), `agent` (the fake model), `signup()`.
- Database tests use a **real PostgreSQL** (`jarvis_test`, or `BAIO_TEST_DATABASE_URL`),
  migrated once and emptied (`TRUNCATE tbl_users CASCADE`) before each test; without it
  they are skipped. Real commits, because the streaming answer and the background
  summary use sessions of their own.
- The model is always fake: monkeypatch `src.agents.runtime.stream_answer` / `complete`
  (the `agent` fixture). Call module functions through the module (`runtime.complete(...)`,
  `desktop_services.unavailable_reason(...)`) so monkeypatching reaches them.
- Coverage counts greenlet concurrency (SQLAlchemy's async bridge). Don't pad coverage:
  truly unreachable lines get `# pragma: no cover` with the reason.
- CI (`.github/workflows/backend.yml`) runs `task check` against a Postgres service.

## Adding a new domain

1. `src/<domain>/` with the files it needs (`__init__.py`, `models.py`, `schemas.py`,
   `repositories.py`, `services.py`, `routes.py`).
2. Models inherit the mixins; register them in `core/database/models_registry.py`.
3. Service class + `get_<domain>_service` at the bottom of `services.py`.
4. Add the router to the list in `main.py` (mounted under `/api/v1`).
5. `uv run alembic revision --autogenerate -m "add_<domain>"`, read it, then `alembic check`.
6. Tests in `tests/<domain>/`.
7. Tick the item in `../Docs/ROADMAP.md`.

## File size rule

When a file passes **500 lines**, split it by feature inside the module:
`services/<feature>_services.py`, `routes/<feature>_routes.py`, `models/<entity>.py`
(see `stage/services/`).

## Hard rules

1. **Routes never access ORM attributes.** All shaping happens in the service.
2. **Services never raise `HTTPException`.** Use `core.exceptions`.
3. **No cross-domain imports of `services` or `routes`.**
   Future `agents/tools/*` import domain services **lazily, inside the handler**, never at
   module level: the runtime imports the tools, and a service that reaches the runtime
   would close an import cycle that only shows when that service is imported first.
   `tests/test_app.py::test_no_import_cycles` imports each entry module in a fresh
   interpreter to catch exactly this; add new entry modules to it.
4. **Every new model is registered** in `core/database/models_registry.py`.
5. **Response schemas from ORM** declare `ConfigDict(from_attributes=True)`.
6. **Tables** use the `tbl_` prefix, plural snake case.
7. **DTO names** follow the table above.
8. **Files stay under 500 lines.**
9. **The API keys stay on the server.** Clients get short-lived tokens (voice) or
   nothing; a key never appears in a response, a log or the frontend.

After any implementation, update `../Docs/ROADMAP.md` and tick what was done.
