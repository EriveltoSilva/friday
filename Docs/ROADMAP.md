# Roadmap do BAIO

O que está feito e o que falta, segundo o [PRD](PRD.md). Marca `[x]` quando uma coisa fica
implementada e testada (regra do `backend/CLAUDE.md`). Datas e ordem dentro de cada fase a
validar com a equipa.

## Fundações

- [x] Repositório: `backend/` (FastAPI), `frontend/` (Next), `desktop/` (Electron), `Docs/`
- [x] Backend por módulos (`core`, `auth`, `identity`, `chats`, `projects`, `agents`, `voice`, `stage`) com rotas → serviços → repositórios
- [x] API em `/api/v1`, documentação em `/api/v1/docs`, erros sempre `{"detail"}`
- [x] SQLAlchemy async, um único PostgreSQL, migrações Alembic aplicadas no arranque, tabelas `tbl_*`
- [x] Testes contra PostgreSQL real, modelo falso, cobertura ≥ 95%, verificação de ciclos de imports
- [x] CI do backend (GitHub Actions: formato, lint, testes)
- [ ] CI do frontend e do desktop (lint, tsc, build)
- [ ] Observabilidade: traces por execução do agente (OpenTelemetry), custo por utilizador e por direção
- [ ] Worker com a tabela `jobs` (`FOR UPDATE SKIP LOCKED`) em vez das tarefas em segundo plano do FastAPI

## Fase 1 · Piloto web (núcleo)

**Contas e acesso**
- [x] Contas com username/email e palavra-passe (argon2), sessão JWT
- [x] Restringir a criação de conta por domínio de email; desativar contas
- [x] Administrador criado no arranque; papéis `user`, `admin`, `auditor` definidos
- [ ] SSO OIDC com Microsoft Entra ID
- [ ] Rotas de administração (`/admin/...`) protegidas por papel

**Conversas**
- [x] Conversas guardadas: criar, listar, renomear, fixar, apagar
- [x] Resposta em streaming (SSE), também através do proxy do Next
- [x] Título automático na primeira resposta
- [x] Gestão de contexto: persona, quem pergunta, data, resumo das antigas, últimas que cabem
- [x] Resumo automático das mensagens antigas (em segundo plano)
- [x] Projetos: conversas agrupadas com instruções que entram no contexto
- [ ] Interface de projetos no frontend
- [ ] Uma execução de agente de cada vez por conversa, com fila ou cancelamento (`agent_runs`)
- [ ] `POST /chats/{id}/cancel`
- [ ] `search_history`: o modelo procura nas mensagens arquivadas

**Agente**
- [x] Fornecedores Gemini (com pesquisa na web e fontes) e DeepSeek, escolhidos por configuração
- [ ] Ciclo de ferramentas (LLM + tools) com três níveis de risco e confirmação explícita
- [ ] Limites por execução: passos, tempo e custo em tokens
- [ ] Persona e regras da organização numa tabela versionada, editável pelo administrador
- [ ] Escolher o modelo por conversa

**Memória**
- [ ] `user_memories` com pgvector; extração de factos no fim da conversa (padrão Mem0)
- [ ] Ferramenta `remember`; página "O que o BAIO sabe sobre mim"
- [ ] Categorias sensíveis excluídas

**Conhecimento**
- [ ] Indexar SharePoint/normas em `kb_documents` + `kb_chunks` (pgvector + `tsvector`)
- [ ] `search_knowledge` com citações e permissões herdadas do SharePoint
- [ ] Reindexação incremental por hash

**Voz**
- [x] Gemini Live com token efémero: a chave nunca sai do backend
- [x] Voz na app web dentro de uma conversa, que conhece o que foi dito
- [x] As voltas de voz ficam guardadas na conversa (`voice = true`)
- [ ] Ferramentas pedidas durante a voz executadas pela API (auditoria igual à do texto)

**Segurança e auditoria**
- [ ] `audit_log` só de inserção com hash encadeado; exportação para o SIEM
- [ ] Row-Level Security em conversas, mensagens, memórias e anexos
- [ ] Mascaramento de dados sensíveis antes de enviar ao modelo
- [ ] Gate A: aprovação de Segurança e Compliance

## Fase 2 · App desktop e integrações

- [x] App desktop (Electron) com o palco, anel de presença e ficheiros servidos pela própria app
- [x] Explorador de ficheiros e controlo do rato/teclado do Windows (modo local, via backend)
- [ ] Emparelhamento do PC (`devices`, `device_pairings`) e capacidades declaradas
- [ ] `WS /devices/connect`: o servidor pede ferramentas ao PC (substitui o modo local)
- [ ] Pastas autorizadas; ferramentas locais com confirmação para escrever/mover/apagar
- [ ] Regra de ficheiros classificados (Purview)
- [ ] Skills: `SKILL.md` versionadas e assinadas, catálogo aprovado pelo administrador
- [ ] Documentos .docx/.xlsx/.pptx gerados na nuvem
- [ ] Email e calendário via Microsoft Graph
- [ ] Rotinas estilo heartbeat (`routines`) e notificações
- [ ] Gate B: metas do piloto

## Fase 3 · Controlo do computador e gestos

- [x] Gestos com MediaPipe no palco (local, sem enviar vídeo)
- [ ] Árvore de acessibilidade (Windows UI Automation)
- [ ] Controlo por visão como último recurso, com indicador visível e paragem imediata
- [ ] Lista de aplicações bloqueadas
- [ ] Gate C: revisão de segurança do controlo do computador
