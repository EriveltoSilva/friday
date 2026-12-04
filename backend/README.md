# Assistant backend

Servidor FastAPI do assistente. Por agora serve a interface de mãos do
barehands (`stage.html`) e dá ao assistente um rosto (o anel) e mãos (o board).

## Correr

```bash
cp config.example.json config.json   # nome, pastas de notas, media
uv sync
uv run assistant                     # abre http://127.0.0.1:8794/stage.html no Chrome
```

Testes: `uv run pytest` · Lint: `uv run ruff check src tests` · API: http://127.0.0.1:8794/docs

## Ficheiros

| Ficheiro | O quê |
|---|---|
| `main.py` | a app: junta os routers, serve `stage.html` e `/config` |
| `config.py` | definições (`config.json` ou variáveis `ASSISTANT_*`) |
| `presence.py` | `GET /presence`: estado do assistente lido de `data/state/` |
| `notes.py` | `GET /tree`, `GET /note`: pastas de notas markdown |
| `media.py` | `GET /props`, `GET /media/...`: imagens e modelos 3D |
| `board.py` | `POST /cmd` (pôr coisas no ecrã), `POST/GET /state` (heartbeat da UI) |
| `paths.py` | `safe_join`: impede ler ficheiros fora das pastas configuradas |

## Exemplos

```bash
# o anel mostra THINKING
printf thinking > data/state/state

# pôr um cartão no ecrã
curl -X POST localhost:8794/cmd -H 'Content-Type: application/json' \
     -d '{"a":"present","title":"O PLANO","body":"..."}'

# ver o que está no ecrã
curl localhost:8794/state
```

Para adicionar uma funcionalidade: cria `src/assistant/<nome>.py` com um
`router = APIRouter()` e junta-o em `main.py` com `app.include_router(...)`.

> `pyproject.toml` limita `opentelemetry<1.46`: o fastapi 0.165 dá erro em
> todos os pedidos com a 1.46.
