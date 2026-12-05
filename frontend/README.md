# Frontend

A app web do Jarvis (Next.js), ao estilo do Claude: login, conversas guardadas com respostas em
streaming, e o anel do assistente. Os ecrãs vêm do frontend do wey. O palco das mãos (gestos,
explorador, modo computador, voz) vive na app desktop (`../desktop`).

## Correr

```bash
# 1. o backend (em ../backend): docker compose up -d && uv run assistant

# 2. o frontend
npm install
npm run dev        # http://localhost:3000
```

O frontend fala com o backend só através de `/api/*`, que o Next encaminha para `BACKEND_URL` (por
omissão `http://127.0.0.1:8000`, igual ao `port` do `backend/config.json`).

## Ecrãs

| Rota | O quê |
|---|---|
| `/login` | entrar com username ou email |
| `/criar-conta` | criar conta (entra logo a seguir) |
| `/` | o início: o anel, a saudação e a caixa da pergunta; enviar cria a conversa |
| `/chat/[id]` | uma conversa: mensagens em markdown, a resposta a chegar aos poucos, fontes da web |

Na caixa da pergunta:
- o **microfone** liga e desliga uma conversa de voz (Gemini Live, como no palco do desktop).
  O backend dá um token de uso único (`/voice/web-token`), com a persona e o nome de quem fala
  lá dentro, e o browser fala diretamente com o Gemini. No início, o anel grande ouve e fala com a
  voz verdadeira, e as legendas aparecem por baixo dele. Na conversa, aparece um painel por cima
  da caixa.
  O que se diz fica no histórico: cada volta (o que disseste e a resposta, mesmo cortada a meio) é
  guardada com `POST /chats/{id}/voice` e aparece na conversa marcada "por voz". No início, a
  primeira volta cria a conversa e, quando a voz acaba, a conversa abre. Numa conversa, o token
  leva o resumo e as últimas mensagens, para o Jarvis saber do que se estava a falar;
- o **modelo** mostra o que está em uso; os outros aparecem com cadeado até haver escolha por
  conversa.

A sidebar tem nova conversa, pesquisa, conversas fixadas e recentes (fixar, mudar o nome, apagar
no menu `⋯`) e o utilizador com "Terminar sessão". Ctrl+B esconde-a.

A sessão é o token do backend, guardado no `localStorage`. Por isso as páginas com sessão só são
desenhadas no browser (`use(browser())` no `AppShell`). Sem sessão, ou com o token expirado, a
app volta ao `/login`.

## O anel

Enquanto espera pela resposta, o anel fica em **thinking**. Quando o texto começa a chegar passa a
**speaking**, e cada pedaço de texto faz a onda pulsar. No resto do tempo fica em **idle**. É o
mesmo anel do palco da app desktop (`lib/ring/`), sem microfone nem som.

## Ficheiros

| Ficheiro | O quê |
|---|---|
| `app/login`, `app/criar-conta` | os formulários (`components/auth-form.tsx`) |
| `app/(app)/layout.tsx` | as páginas com sessão: o `AppShell` dentro de um `<Suspense>` |
| `components/app-shell.tsx` | a sessão, a lista de conversas (`useApp()`), sidebar + página |
| `components/app-sidebar.tsx` | a sidebar |
| `components/home.tsx` | o início |
| `components/chat-room.tsx` | a conversa e o streaming |
| `components/composer.tsx` | a caixa da pergunta (Enter envia, Shift+Enter muda de linha) |
| `components/markdown.tsx` | as respostas (markdown com tabelas; blocos de código com copiar) |
| `components/ring.tsx` | o anel como componente React |
| `components/voice-captions.tsx` | as legendas da conversa de voz |
| `hooks/use-voice.ts` | a conversa de voz para uma página: estado, legendas, erros |
| `lib/voice/live.ts` | o Gemini Live: microfone, áudio, interrupções, reconexão (o mesmo do palco) |
| `components/ui/` | os componentes shadcn do wey (sidebar, menus, avatar...) |
| `lib/api.ts` | o cliente do backend: token, erros, leitura do streaming (SSE) |
| `lib/auth.ts` | a sessão no `localStorage` |
| `lib/ring/` | o desenho do anel e o sinal que o anima |
