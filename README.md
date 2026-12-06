# BAIO

O assistente virtual interno do Banco BAI: conversa por texto e voz, lembra-se de cada
colaborador, conhece as normas da organização e age em nome do utilizador no email, no
calendário, nos documentos e no próprio PC.

- O que queremos construir: [Docs/PRD.md](Docs/PRD.md)
- O que já está feito e o que falta: [Docs/ROADMAP.md](Docs/ROADMAP.md)
- Como contribuir: [CONTRIBUTING.md](CONTRIBUTING.md)

## Arquitetura

```
 app web (Next)      app desktop (Electron)
        \                  /
         \  /api/* → /api/v1/*  (proxy na própria app)
          \              /
           API backend (FastAPI)  ──  PostgreSQL
           auth · chats · projects · agents · voice · stage
                 │                 │
           modelos (Gemini,   Gemini Live (o browser liga-se
           DeepSeek)          direto, com token efémero)
```

A API é o gateway: os clientes falam só com ela, e é ela que fala com os modelos e com a base de
dados. A única exceção é a voz, em que o browser se liga ao Gemini Live com um token de uso único
emitido pela API.

## Pastas

| Pasta | O quê | Como arrancar |
|---|---|---|
| [`backend/`](backend/README.md) | API, agente, base de dados | `docker compose up -d && uv run task dev` |
| [`frontend/`](frontend/README.md) | app web (login, conversas, voz) | `npm run dev` |
| [`desktop/`](desktop/README.md) | app desktop: o palco, gestos, ficheiros locais | `npm run dev` |
| `agent/` | a persona de voz (`CLAUDE.md`) | — |
| `Docs/` | PRD e roadmap | — |
| `zexemplos/` | projetos abertos de referência; **não fazem parte do BAIO** (ignorados pelo git) | — |

Por omissão a API corre em `http://127.0.0.1:8000` e as duas apps encaminham para lá
(`BACKEND_URL` para mudar).


## References
[EricTech Jarvis](https://github.com/EricTechPro/jarvis)