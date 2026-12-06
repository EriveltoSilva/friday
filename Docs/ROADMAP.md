# Roadmap do BAIO

O que está feito e o que falta, segundo o [PRD](PRD.md). Marca `[x]` quando uma coisa fica
implementada e testada (regra do `backend/CLAUDE.md`). Datas e ordem dentro de cada fase a
validar com a equipa.

O que vamos trazer do Jarvis (voz local, palavra de ativação, skills aprendidas, política das ferramentas,
controlo do PC...) tem roadmap próprio, já concluído: [ROADMAP-JARVIS](complet/ROADMAP-JARVIS.md).

O que vamos trazer do OpenJarvis (o resumo do dia por secções, falado no desktop e na web; conectores do trabalho e
pessoais; canais como o Teams; modelos no banco e custos; segurança dos dados) está em
[ROADMAP-OPENJARVIS](ROADMAP-OPENJARVIS.md). Feito: O0 a O9 (segurança; agente mais robusto; o resumo do dia;
conectores do trabalho e pessoais; canais; memória mais fina; modelos no banco e custos; para onde vão os dados;
qualidade e auditoria). Os canais menores (Google Chat, SMS)
também têm adaptador próprio.

## Fundações

- [x] Repositório: `backend/` (FastAPI), `frontend/` (Next), `desktop/` (Electron), `Docs/`
- [x] Backend por módulos (`core`, `auth`, `identity`, `chats`, `projects`, `agents`, `memories`, `skills`, `devices`, `connections`, `jobs`, `voice`, `stage`) com rotas → serviços → repositórios
- [x] API em `/api/v1`, documentação em `/api/v1/docs`, erros sempre `{"detail"}`
- [x] SQLAlchemy async, um único PostgreSQL, migrações Alembic aplicadas no arranque, tabelas `tbl_*`
- [x] Testes contra PostgreSQL real, modelo falso, cobertura ≥ 95%, verificação de ciclos de imports
- [x] CI do backend (GitHub Actions: formato, lint, testes)
- [x] CI do frontend e do desktop (lint, tsc, build)
- [ ] Observabilidade: traces por execução do agente (OpenTelemetry), custo por utilizador e por direção
- [x] Worker com a tabela `jobs` (`FOR UPDATE SKIP LOCKED`): agentes em segundo plano e tarefas agendadas (`src/jobs/`, J11/J13); os resumos e a memória ainda usam as tarefas do FastAPI

## Fase 1 · Piloto web (núcleo)

**Contas e acesso**
- [x] Contas com username/email e palavra-passe (argon2), sessão JWT
- [x] Restringir a criação de conta por domínio de email; desativar contas
- [x] Administrador criado no arranque; papéis `user`, `admin`, `auditor` definidos
- [ ] SSO OIDC com Microsoft Entra ID
- [x] Rotas de administração (`/admin/users`, `/admin/persona`) protegidas por papel, e a página `/admin`

**Conversas**
- [x] Conversas guardadas: criar, listar, renomear, fixar, apagar
- [x] Resposta em streaming (SSE), também através do proxy do Next
- [x] Título automático na primeira resposta
- [x] Gestão de contexto: persona, quem pergunta, data, resumo das antigas, últimas que cabem
- [x] Resumo automático das mensagens antigas (em segundo plano)
- [x] Debaixo de cada resposta: copiar, ler em voz alta e responder outra vez (`/chats/{id}/retry`)
- [x] Projetos: conversas agrupadas com instruções que entram no contexto
- [x] Interface de projetos no frontend ao estilo do Claude: entrada "Projetos" na barra lateral, página `/projetos` em cartões (procurar, ordenar por atividade ou nome, fixar), novo projeto num diálogo, página do projeto com descrição, instruções, recentes e caminho no topo; projetos fixados na barra lateral; mover conversas
- [ ] Ficheiros do projeto (contexto: anexos e pastas que entram nas conversas do projeto)
- [ ] Anexos nas conversas (o botão "+" da caixa da pergunta)
- [ ] Memória por projeto (hoje a página do projeto mostra a memória do utilizador)
- [ ] Projetos partilhados: da organização e partilhados comigo
- [ ] Coordenador do projeto: dividir trabalho grande em várias execuções em segundo plano
- [x] Uma execução de agente de cada vez por conversa, com fila ou cancelamento (`agent_runs`)
- [x] `POST /chats/{id}/cancel`
- [x] `search_history`: o modelo procura nas mensagens arquivadas

**Agente**
- [x] Fornecedores Gemini (com pesquisa na web e fontes) e DeepSeek, escolhidos por configuração
- [x] Ciclo de ferramentas (LLM + tools) com três níveis de risco e confirmação explícita (`tbl_tool_calls`)
- [x] Limites por execução: passos, tempo e custo em tokens
- [x] Persona e regras da organização numa tabela versionada, editável pelo administrador
- [x] Escolher o modelo por conversa

**Memória**
- [x] `user_memories` com pgvector; extração de factos depois de cada resposta (padrão Mem0)
- [x] Ferramentas `remember` e `forget`; página "O que o BAIO sabe sobre mim"
- [x] Categorias sensíveis excluídas

**Conhecimento**
- [ ] Indexar SharePoint/normas em `kb_documents` + `kb_chunks` (pgvector + `tsvector`)
- [ ] `search_knowledge` com citações e permissões herdadas do SharePoint
- [ ] Reindexação incremental por hash

**Voz**
- [x] Gemini Live com token efémero: a chave nunca sai do backend
- [x] Voz na app web dentro de uma conversa, que conhece o que foi dito
- [x] As voltas de voz ficam guardadas na conversa (`voice = true`)
- [x] Ferramentas pedidas durante a voz executadas pela API (auditoria igual à do texto)

**Segurança e auditoria**
- [ ] `audit_log` só de inserção com hash encadeado; exportação para o SIEM
- [ ] Row-Level Security em conversas, mensagens, memórias e anexos
- [ ] Mascaramento de dados sensíveis antes de enviar a um modelo na nuvem (detalhe abaixo)
- [ ] Gate A: aprovação de Segurança e Compliance

## Fase 2 · App desktop e integrações

- [x] App desktop (Electron) com o palco, anel de presença e ficheiros servidos pela própria app
- [x] Login no desktop com a conta do BAIO; as rotas que mexem no PC pedem sessão
- [x] Definições por utilizador (`/me/settings`, página `/definicoes`)
- [x] Explorador de ficheiros e controlo do rato/teclado do Windows (modo local, via backend)
- [x] Emparelhamento do PC (`tbl_devices`, `tbl_device_pairings`), com a plataforma declarada (J7)
- [x] `WS /devices/connect`: o servidor pede ferramentas ao PC (`pc_*`); o modo local fica só para o palco no PC do servidor
- [x] Pastas autorizadas; ferramentas locais com confirmação para escrever/mover/apagar
- [ ] Regra de ficheiros classificados (Purview)
- [x] Instalador do desktop, testado no CI (instala e arranca) e lançamento por tag em rascunho; `SECURITY.md` interno
- [x] Skills: procedimentos versionados, aprendidos (validados pelo utilizador) ou escritos; os da organização aprovados e assinados pelo administrador; instalar de GitHub/skills.sh
- [ ] Documentos .docx/.xlsx/.pptx gerados na nuvem (detalhe na fase 4)
- [ ] Email e calendário via Microsoft Graph
- [x] Rotinas e notificações: tarefas agendadas feitas por um agente no servidor, notificações, resumo da manhã (J13)
- [ ] Gate B: metas do piloto

## Fase 3 · Controlo do computador e gestos

- [x] Gestos com MediaPipe no palco (local, sem enviar vídeo)
- [x] Árvore de acessibilidade (Windows UI Automation): controlos numerados e planos de ações (J7)
- [x] Controlo por visão como último recurso (OCR do Windows), com indicador visível (sobreposição) e paragem imediata (PARAR, Ctrl+Alt+P, mexer no rato)
- [x] Lista de aplicações bloqueadas, verificada no servidor e no PC antes de cada passo e na janela do clique
- [ ] Gate C: revisão de segurança do controlo do computador

## Fase 4 · Artefactos e documentos

O que o agente faz e o utilizador vê, edita e leva, na web e no desktop. O Jarvis do Eric não tem nada disto
(só gera HTML/CSV e mostra markdown). O trabalho em segundo plano, as páginas verificadas com pré-visualização
isolada e a descarga dos ficheiros (um a um ou em ZIP) já estão feitos: [ROADMAP-JARVIS](complet/ROADMAP-JARVIS.md),
J10 a J14. O resto desta fase ainda não é para implementar.

**Office (no servidor, bibliotecas livres)**
- [ ] Word: criar (`python-docx`: títulos, tabelas, estilos da marca) e analisar (texto, tabelas, comentários,
      alterações registadas)
- [ ] Excel: criar (`openpyxl`: folhas, fórmulas, formatos, gráficos) e analisar (ler folhas e fórmulas, resumir,
      encontrar erros; cálculos com pandas na caixa de areia)
- [ ] PowerPoint: criar (`python-pptx`: modelo do banco, títulos, gráficos, notas) e analisar (texto e notas por
      diapositivo)
- [ ] PDF: ler (texto, tabelas) e gerar a partir de markdown/HTML
- [ ] Modelos do banco (Word, Excel, PowerPoint) geridos pelo administrador; o agente usa-os por omissão
- [ ] Skills próprias do BAIO para cada formato (escritas por nós: as da Anthropic não são de código aberto)

**Artefactos**
- [ ] `tbl_artifacts` (dono, conversa/projeto, tipo, versão, ficheiro no armazenamento); cada alteração é uma
      versão nova
- [ ] Descarregar qualquer artefacto (o original e, quando faz sentido, em PDF); ligações com validade curta
- [ ] Anexos e artefactos entram no contexto da conversa (liga a "Anexos nas conversas" e "Ficheiros do projeto")

**Ecrãs adaptativos**
- [ ] Painel ao lado da conversa que escolhe o visualizador pelo conteúdo: markdown, código, HTML (iframe
      isolado), imagem, PDF, docx, xlsx (grelha), pptx (diapositivos)
- [ ] Editar no painel: markdown e texto (editor), folhas (células), e pedir alterações ao agente sobre uma
      seleção; guardar cria uma versão nova, com histórico e voltar atrás
- [ ] O mesmo painel no desktop (palco) e na web


---

## Detalhe: mascarar dados antes de irem para um modelo na nuvem

**Hoje** o `core/redact.py` só mascara o que fica guardado: registos, auditoria, argumentos das ferramentas e o que
vai para os modelos laterais (memória, aprendizagem). A conversa em si segue sem máscara para o Gemini ou o
DeepSeek.

**Como o OpenJarvis faz** (`zexemplos/OpenJarvis/src/openjarvis/security/`):
- `boundary.py` (`BoundaryGuard`) fica nas "saídas do dispositivo": o texto que vai para um motor na nuvem
  (`scan_outbound(content, destination)`) e os argumentos das chamadas a ferramentas externas (`check_outbound`);
- passa o texto por dois detetores de expressões regulares (`scanner.py`):
  - `SecretScanner`: chaves de API, tokens, chaves privadas;
  - `PIIScanner`: email, cartões Visa/Mastercard/Amex, telefone e SSN dos EUA, IPv4;
- três modos:
  - `redact`: troca cada achado por `[REDACTED:tipo]`;
  - `warn`: só regista;
  - `block`: lança `SecurityBlockError`;
- emite um alerta com o destino e os primeiros 80 caracteres.

```python
guard = BoundaryGuard(mode="redact")
prompt = guard.scan_outbound(prompt, destination="cloud:deepseek")
```

**O que não serve para nós:**
- os padrões são dos EUA;
- a troca é de sentido único: o modelo recebe `[REDACTED:email]` e a resposta fica sem o dado, por isso o
  utilizador recebe uma resposta pior;
- o alerta guarda 80 caracteres do conteúdo, ou seja, o próprio dado sensível.

**Como fazer no BAIO:**
1. **Detetores de Angola e do banco** em `core/redact.py`, cada um com testes:
   - IBAN `AO06…`, números de conta e de cartão (com verificação Luhn, para não apanhar qualquer número);
   - NIF, número do BI, telefones `+244`, emails;
   - os segredos que já temos.
2. **Marcadores reversíveis por execução:**
   - cada valor encontrado vira um marcador estável, como `⟦IBAN_1⟧` ou `⟦EMAIL_2⟧`;
   - o mapa marcador → valor vive só em memória durante a execução, nunca é guardado nem registado;
   - o mesmo valor dá sempre o mesmo marcador, para o modelo poder raciocinar ("o IBAN_1 é o da conta de origem").
3. **Um só ponto de passagem**, à volta dos fornecedores em `agents/providers/`:
   - mascara o sistema, o histórico e os resultados das ferramentas antes de enviar;
   - na volta, repõe os valores no texto em streaming, com cuidado para um marcador cortado entre dois pedaços;
   - repõe também nos argumentos das chamadas a ferramentas antes de as executar, para a ferramenta receber o
     IBAN verdadeiro.
4. **Modo por fornecedor** nas definições (`provider_privacy`):
   - `mask` por omissão para os modelos na nuvem;
   - `block`: recusa e explica que o pedido tem dados que não podem sair;
   - `off` para os modelos do banco e o Ollama do desktop, onde nada sai.
5. **Auditoria sem conteúdo:** só quantos achados de cada tipo e o destino (`tbl_tool_calls` / execução), nunca o
   valor.
6. **Nomes de clientes:** as expressões regulares não chegam. Numa segunda fase, os nomes vêm das ferramentas que
   os devolvem (a etiqueta "dado pessoal" do controlo de fluxo, ROADMAP-OPENJARVIS O8) ou de um reconhecedor de
   entidades local.
7. **Testes:** uma conversa com IBAN e email chega ao fornecedor falso só com marcadores, e o utilizador vê os
   valores verdadeiros; uma ferramenta recebe o valor verdadeiro; o modo `block` recusa; nada sensível aparece nos
   registos.
