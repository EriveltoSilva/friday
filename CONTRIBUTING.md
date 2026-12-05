# Contribuir para o BAIO

## Antes de começar

1. Lê o [PRD](Docs/PRD.md) e vê no [roadmap](Docs/ROADMAP.md) onde o teu trabalho encaixa.
2. Cada parte tem as suas regras: [`backend/CLAUDE.md`](backend/CLAUDE.md),
   [`frontend/AGENTS.md`](frontend/AGENTS.md).

## Fluxo

- Trabalha num ramo (`feat/memoria`, `fix/streaming-proxy`), nunca diretamente na `main`.
- Commits pequenos, com a mensagem em português a dizer o que muda para quem usa
  ("As conversas de voz ficam no histórico da conversa").
- Antes de abrir o pull request:
  - backend: `uv run task check` (formato, lint, testes com cobertura ≥ 95%);
  - frontend/desktop: `npm run lint` e `npm run build`.
- Mudaste um modelo da base de dados? Gera a migração, lê-a, e corre `uv run alembic check`.
- Implementaste um item do roadmap? Marca-o com `[x]` no mesmo pull request.

## Princípios

- **Simples primeiro.** FastAPI e React sem camadas extra; estrutura nova só quando há uma
  necessidade concreta.
- **Dados do banco não saem sem razão.** Chaves de API ficam no servidor; nada sensível em logs;
  conteúdo de emails, páginas e ficheiros é tratado como dado, nunca como instrução.
- **Reimplementar, não embrulhar.** Os projetos em `zexemplos/` (OpenClaw, Hermes, etc.) são
  referência para estudar; o BAIO escreve o seu próprio código.
- **Cada ferramenta do agente é auditável** e as ações irreversíveis pedem confirmação humana.
