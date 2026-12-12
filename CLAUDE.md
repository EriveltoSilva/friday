# CLAUDE.md

Regras para quem desenvolve no `frontend/` (app web, Next.js) e no `desktop/` (app Windows, Electron
+ Vite). Cada pasta tem também o seu `CLAUDE.md` e o seu README.

## Dois projetos independentes

O `frontend/` e o `desktop/` vão ter repositórios e equipas próprios.

- Nenhum importa nada da pasta do outro, e não há pasta partilhada (o antigo `shared/` saiu de
  propósito). Não voltar a criar nenhuma das duas coisas.
- Cada um tem os seus pacotes, o seu CI (`.github/workflows/frontend.yml`, `desktop.yml`) e, no caso
  da web, o seu Docker (`frontend/Dockerfile`).
- Código igual nos dois projetos é intencional. Muda-se nos dois, à mão.

## Uma funcionalidade nova vai para os dois

Uma funcionalidade nova entra na web **e** na vista normal do desktop, com o mesmo aspeto e o mesmo
comportamento, na mesma alteração. Só fica num deles quando só pode funcionar lá:

- **Só no desktop:** o palco (gestos, anel, modo computador), este PC (ficheiros locais, Este PC,
  ajudante do Windows), a voz local, a palavra de ativação, o atalho de falar, tudo o que usa o
  Electron ou o `window.jarvis`.
- **Só na web:** nada, por agora. Se aparecer algo do servidor Next (server actions, cookies,
  rotas de API do Next), o desktop não o tem: lá faz-se o mesmo a chamar a API do backend.

## Onde fica cada coisa no desktop

| Web (`frontend/`) | Desktop (`desktop/src/`) |
|---|---|
| `components/`, `components/ui/`, `hooks/` | `components/`, `components/ui/`, `hooks/` |
| `lib/` | `lib/` (exceto `lib/auth.ts`: a sessão do desktop é outra) |
| `lib/common/` (voz, erros, Novidades) | `lib/common/` |
| `lib/ring/ring.ts`, `lib/voice/live.ts` | `lib/stage/ring.ts`, `lib/stage/live.ts` (os do palco) |
| `app/<rota>/page.tsx` | a rota em `web/route-paths.ts` e a página em `web/routes.tsx` |
| `app/login`, `app/criar-conta` | `web/pages/` |
| `app/globals.css` | `web/web.css` |
| `next/link`, `next/navigation` | `@/web/link`, `@/web/navigation` |

No desktop não há `"use client"`.

## Antes de dar por feito

- **Novidades:** juntar a entrada às Novidades dos dois (`lib/common/whatsnew.json`).
- **Web:** `npm run lint && npx tsc --noEmit && npm test && npm run build` (em `frontend/`).
- **Desktop:** `npm run lint && npx tsc --noEmit && npm test && npm run build` (em `desktop/`).
