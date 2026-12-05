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
| `desktop.py` + `desktop_helper.cs` | `GET/POST /desktop`: mexe no rato e no teclado reais do Windows |
| `voice.py` | `POST /voice/token`: token de uso único para a conversa de voz (Gemini Live), com persona, voz e ferramentas fechadas lá dentro |
| `files.py` | `GET /fs/places\|list\|stat\|text\|raw`, `POST /fs/open`: o explorador, todo o computador |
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

# o assistente abre uma pasta ou ficheiro no ecrã (caminhos Windows também servem)
curl -X POST localhost:8794/cmd -H 'Content-Type: application/json' \
     -d '{"a":"open","path":"C:\\Users\\eu\\Downloads"}'
```

O explorador vê tudo debaixo de `files_root` (por omissão `/`, o computador
inteiro). Para o limitar, por exemplo à tua pasta pessoal:
`"files_root": "/home/eu"` no `config.json`. O servidor só escuta em
`127.0.0.1`, por isso não o exponhas na rede: quem chegar a ele lê os teus ficheiros.

Para adicionar uma funcionalidade: cria `src/assistant/<nome>.py` com um
`router = APIRouter()` e junta-o em `main.py` com `app.include_router(...)`.

> `pyproject.toml` limita `opentelemetry<1.46`: o fastapi 0.165 dá erro em
> todos os pedidos com a 1.46.

## Controlo do computador

`desktop.py` arranca uma vez o `powershell.exe`, que compila o
`desktop_helper.cs` e fica a ler comandos (mover, clicar, scroll, teclas,
escrever texto). Funciona no WSL e no Windows e não precisa de instalar nada.
O assistente também o pode usar:

```bash
curl -X POST localhost:8794/desktop -H 'Content-Type: application/json' \
     -d '{"events":[{"t":"keys","keys":"win+r"},{"t":"type","text":"notepad\n"}]}'
```

Para desligar: `"desktop_control": false` no `config.json`. O Windows não deixa
controlar janelas de administrador (UAC) a partir de um programa normal.

## Voz (Gemini Live)

Põe a chave em `backend/.env` (nunca no git):

```
GEMINI_API_KEY=...
```

O browser pede `POST /voice/token` e fala diretamente com o Gemini Live. A chave
nunca sai do backend: o token só abre uma sessão, tem de ser usado em 1 minuto e
morre ao fim de 30. O modelo, a persona (`persona_file`, por omissão
`../agent/CLAUDE.md`), a voz, a língua e as ferramentas ficam fechados no token,
por isso o browser não os pode mudar.

| Definição | Por omissão |
|---|---|
| `voice_model` | `gemini-4-live` |
| `voice_language` | `pt-PT` |
| `voice_name` | vazio, a voz por omissão do modelo (ex.: `Charon`, `Kore`, `Puck`) |

As ferramentas (`TOOLS` em `voice.py`) são executadas pelo browser, em
`runTool` no `engine.ts`. Os nomes têm de ser iguais nos dois sítios.

| Ferramenta | O que faz |
|---|---|
| `open_path` | abre uma pasta ou ficheiro |
| `list_folder` | lista uma pasta |
| `read_file` | lê um ficheiro de texto |
| `show_card` | mostra um cartão |
| `clear_screen` | limpa o ecrã |
| `press_keys` | carrega em teclas |
| `type_text` | escreve texto |
| `desktop_mode` | liga ou desliga o modo computador |
| `end_conversation` | termina a conversa |

Custo aproximado: 0,5 cêntimos por minuto de áudio teu e 1,8 cêntimos por
minuto de resposta. A conversa fecha sozinha ao fim de 2 minutos sem ninguém
falar.
