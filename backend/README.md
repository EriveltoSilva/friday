# Assistant backend

Servidor FastAPI do assistente. Para a app web: contas, conversas guardadas e o chat com o
Gemini em streaming. Para o palco: o rosto (o anel), as mãos (o board), as notas e a voz.

## Correr

```bash
docker compose up -d                 # PostgreSQL em 127.0.0.1:5433
cp config.example.json config.json   # nome, pastas de notas, media
uv sync
uv run assistant                     # aplica as migrações e arranca; API em /docs
```

No `.env` (nunca vai para o git):

```bash
GEMINI_API_KEY=...                   # voz; e o chat, se não houver DeepSeek
DEEPSEEK_API_KEY=...                 # opcional: o chat passa a usar a DeepSeek (para desenvolver)
JWT_SECRET=...                       # assina os logins: python -c "import secrets; print(secrets.token_urlsafe(48))"
ASSISTANT_ADMIN_USERNAME=...         # opcional: conta de administrador criada no arranque
ASSISTANT_ADMIN_EMAIL=...
ASSISTANT_ADMIN_PASSWORD=...
ASSISTANT_SIGNUP_DOMAINS='["empresa.ao"]'  # opcional: só estes emails criam conta
```

Testes: `uv run pytest` (os de conversas usam a base `jarvis_test` do docker; sem ela são saltados)
· Lint: `uv run ruff check src tests`

Depois de mudar um modelo em `db.py`: `uv run alembic revision --autogenerate -m "o que mudou"`.

## Conversas

| Rota | O quê |
|---|---|
| `POST /auth/signup` `{username, email, full_name, password}` | criar conta → `{access_token}` |
| `POST /auth/token` `{username, password}` | entrar, com o username ou o email → `{access_token}` |
| `GET /auth/me` · `PUT /auth/me/password` | quem sou · mudar a palavra-passe |
| `GET/POST /chats` | as minhas conversas (mais recentes primeiro) · nova conversa |
| `GET/PATCH/DELETE /chats/{id}` | uma conversa · mudar `title`/`pinned` · apagar |
| `GET /chats/{id}/messages` | as mensagens, por ordem |
| `POST /chats/{id}/messages` `{content}` | perguntar: a resposta chega em SSE (`delta`, `done`, `error`) |
| `GET /chats/models` | os modelos para escolher (por agora só o que está em uso está disponível) |
| `POST /chats/{id}/voice` `{user, assistant}` | guardar uma volta da conversa de voz (as mensagens ficam com `voice: true`) |
| `POST /voice/web-token` `{chat_id?}` | token de uso único para a conversa de voz da app web (precisa de sessão); com `chat_id`, o Jarvis recebe o resumo e as últimas mensagens dessa conversa |

O token é um JWT que vai em `Authorization: Bearer ...`. O contexto é gerido aqui, não no
browser: cada pergunta segue com a persona, o nome de quem pergunta, a data, um resumo da parte
antiga da conversa e as mensagens recentes que couberem em `chat_context_chars`. Quando uma
conversa passa de `chat_fold_after` mensagens por resumir, as mais antigas são resumidas em
segundo plano. A primeira resposta dá o título à conversa.

Quem responde depende de `ASSISTANT_CHAT_PROVIDER`. Por omissão (`auto`) é a DeepSeek (`deepseek_model`,
por omissão `deepseek-flash`) quando há `DEEPSEEK_API_KEY`, e o Gemini (`chat_model`) caso contrário.
Só o Gemini pesquisa na web (Google Search), e as páginas usadas ficam guardadas na mensagem. A
DeepSeek pensa antes de responder, e o anel mostra isso como "a pensar". A voz é sempre Gemini Live.

## Ficheiros

| Ficheiro | O quê |
|---|---|
| `main.py` | a app: junta os routers, serve `stage.html` e `/config`; `run()` migra a base e arranca |
| `config.py` | definições (`config.json` ou variáveis `ASSISTANT_*`) |
| `db.py` | a base de dados: `User`, `Chat`, `Message`; sessões; `migrate()` |
| `migrations/` | as migrações Alembic do esquema |
| `auth.py` | `/auth/*`: contas, login (JWT, argon2), `CurrentUser` para as rotas protegidas |
| `chat.py` | `/chats/*`: conversas, o chat com o Gemini em streaming, a gestão do contexto |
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
