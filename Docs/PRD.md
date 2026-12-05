# PRD do BAIO — Assistente Virtual Interno do Banco BAI

Dec 5, 2026 · @Erivelto Silva · Versão 0.1 (rascunho)

## Resumo e visão

O BAIO é um assistente virtual interno do Banco BAI que conversa por texto e voz, lembra-se de cada colaborador, conhece as normas da organização e age em nome do utilizador no email, no calendário, nos documentos e no próprio PC. A plataforma tem três partes: uma base na nuvem com um único PostgreSQL, uma API backend que corre o agente, e uma app desktop que dá acesso aos ficheiros locais e ao controlo do computador, incluindo por gestos.

**Problema.** Os colaboradores perdem tempo a procurar normas e manuais, a resumir emails, a preparar reuniões e a produzir documentos repetitivos. As ferramentas de IA públicas não podem receber dados do banco, não conhecem o contexto interno e não deixam rasto auditável.

**Objectivos do produto**

1. Responder a perguntas sobre normas e manuais internos com citações verificáveis.
2. Executar tarefas do dia a dia (email, calendário, documentos, ficheiros) com aprovação explícita do utilizador para acções sensíveis.
3. Dar continuidade entre sessões: o BAIO lembra-se de preferências, projectos e contexto de cada pessoa.
4. Cumprir os requisitos de segurança e auditoria de um banco: SSO, papéis, registo de cada ferramenta executada.

**Métricas de sucesso (propostas, a validar)**

| Métrica | Meta no piloto (90 dias) |
| --- | --- |
| Utilizadores activos semanais no grupo piloto | ≥ 60% |
| Respostas de conhecimento com citação correcta (amostra revista) | ≥ 90% |
| Tarefas concluídas sem intervenção manual | ≥ 70% |
| Tempo médio até à primeira resposta em streaming | < 2 s |
| Acções de ferramentas com registo de auditoria completo | 100% |
| Incidentes de fuga de dados | 0 |

**Fora de âmbito na v1:** atendimento a clientes externos, decisões de crédito automáticas, acesso directo a sistemas core bancários com escrita.

## Utilizadores e casos de uso

O BAIO serve colaboradores internos com conta corporativa; os administradores gerem regras, skills e integrações. As personas abaixo são suposições a validar com as direcções.

| Persona | O que precisa | Casos de uso principais |
| --- | --- | --- |
| Colaborador de balcão ou back-office | Respostas rápidas sobre normas e procedimentos | Perguntar a norma de abertura de conta; resumir um manual; preencher um modelo .docx |
| Gestor ou director | Preparação de reuniões e visão do dia | Briefing matinal de emails, agenda e notícias; rascunho de respostas; criar apresentação .pptx |
| Analista (risco, finanças, compliance) | Trabalhar com ficheiros locais e dados | Analisar um .xlsx local; comparar versões de um documento; gerar relatório |
| Equipa de TI e desenvolvimento | Automatizar tarefas no PC | Abrir aplicações, organizar pastas, correr scripts aprovados |
| Administrador do BAIO | Governo e controlo | Definir persona e regras; aprovar skills; rever auditoria; gerir PCs registados |

**Histórias de utilizador prioritárias (v1)**

1. Como colaborador, quero perguntar "qual é o limite de transferência sem aprovação?" e receber a resposta com a citação da norma.
2. Como gestor, quero que o BAIO me envie todas as manhãs às 8h um resumo dos emails e da agenda.
3. Como analista, quero arrastar um ficheiro local para a conversa e pedir uma análise, sem o ficheiro sair do PC se for classificado como confidencial.
4. Como utilizador, quero falar por voz e continuar a mesma conversa depois por texto.
5. Como utilizador, quero que o BAIO se lembre de que prefiro respostas curtas e de que trabalho na Direcção de Risco.
6. Como utilizador, quero passar diapositivos ou pausar o BAIO com um gesto da mão em frente à câmara.
7. Como administrador, quero ver quem executou que ferramenta, quando e em que PC.

## O que aproveitar do OpenClaw, do Hermes Agent e de outros projectos abertos

Os projectos abertos mais usados convergem em cinco padrões que o BAIO deve adoptar: um gateway único com sessões em fila, skills em Markdown com divulgação progressiva, memória em camadas com pesquisa híbrida, um ciclo de “heartbeat” para tarefas proactivas, e dispositivos que se ligam ao gateway como periféricos com capacidades declaradas. A diferença principal é que o BAIO corre centralizado na nuvem do banco, com multiutilizador, SSO e auditoria, enquanto o OpenClaw e o Hermes são pensados para uma pessoa no seu próprio hardware.

| Padrão | Onde aparece | Como o BAIO o aplica |
| --- | --- | --- |
| Gateway único como plano de controlo (WebSocket + HTTP, auth obrigatória) | [OpenClaw](https://github.com/openclaw/openclaw) | A API é o gateway: web, desktop e voz ligam-se a ela; nenhum cliente fala directamente com ferramentas. |
| Sessões com chave estruturada e fila em série por sessão; “lanes” paralelas para cron e subagentes | OpenClaw ([análise da arquitectura](https://dev.to/ialijr/lessons-from-openclaws-architecture-for-agent-builders-1j93)) | Chave `utilizador:dispositivo:conversa`; uma execução de agente de cada vez por conversa; jobs e subagentes numa fila separada (tabela `jobs`). |
| Skills como pasta com `SKILL.md` e frontmatter YAML; só nome e descrição entram no contexto até serem precisas | OpenClaw, [Hermes Agent](https://hermes-agent.nousresearch.com/docs) (compatível com agentskills.io) | Mesmo formato. Catálogo central aprovado pelo administrador, versionado na base de dados e sincronizado para o desktop. |
| Skills criadas pelo próprio agente a partir da experiência | Hermes Agent | Fase 3: o BAIO propõe uma skill nova; só fica activa depois de revista e aprovada. |
| Memória em camadas: núcleo curto sempre no contexto, histórico pesquisável, arquivo de longo prazo | [Letta/MemGPT e Mem0](https://hindsight.ai/articles/mem0-vs-letta), Hermes | Factos do utilizador (núcleo), resumos e mensagens arquivadas (histórico), pgvector + pesquisa de texto do Postgres (arquivo). |
| Pesquisa híbrida: vectores + palavras-chave | OpenClaw (sqlite-vec + FTS5), Hermes (FTS5 + resumo por LLM) | pgvector + `tsvector` no mesmo Postgres; no desktop, SQLite com sqlite-vec para o índice local de ficheiros. |
| Heartbeat: a cada N minutos o agente lê uma lista de verificação e só avisa se houver algo | OpenClaw (`HEARTBEAT.md`, 30 min por omissão) | Rotinas por utilizador na tabela `routines`; o worker executa-as e envia notificação apenas quando há conteúdo. |
| Dispositivos como “nodes” emparelhados, com capacidades declaradas e invocadas via gateway | OpenClaw (`node.pair`, `node.invoke`) | Cada PC regista-se, declara capacidades (ficheiros, ecrã, gestos, apps) e o servidor pede-lhe a execução; o modelo nunca fala directamente com o PC. |
| Personalidade num ficheiro (`SOUL.md`) separada do contexto do projecto | Hermes Agent | Persona e regras da organização numa tabela versionada, editável só pelo administrador. |
| Ferramentas externas via MCP com filtragem | Hermes Agent, Agent TARS | Integrações novas entram como servidores MCP internos, com lista de ferramentas permitidas por papel. |
| Controlo do computador por visão: captura de ecrã → modelo de visão → acções com coordenadas | [UI-TARS Desktop](https://themenonlab.blog/blog/ui-tars-desktop-open-source-gui-agent) | Usado como último recurso; primeiro tenta-se a árvore de acessibilidade do sistema operativo, que o OpenClaw prefere por ser mais barata e precisa. |
| Gestos com 21 pontos da mão e 7 gestos pré-definidos, extensível com gestos próprios | [MediaPipe Gesture Recognizer](https://developers.google.com/edge/mediapipe/solutions/vision/gesture_recognizer) | Reconhecimento local na app desktop, sem enviar vídeo para a nuvem. |

**Lições de segurança que o BAIO evita desde o início**

- **Origem do WebSocket não validada.** O OpenClaw teve uma falha de execução remota (CVE-2026-25253) porque qualquer site conseguia ligar-se ao gateway local. O BAIO valida `Origin`, exige token em todas as interfaces e não abre portas locais sem autenticação.
- **Skills de terceiros maliciosas.** Auditorias ao registo ClawHub terão encontrado instruções maliciosas em 12 a 20% das skills publicadas. O BAIO só aceita skills do catálogo interno, assinadas e aprovadas.
- **Credenciais em texto simples.** O OpenClaw guarda tokens em ficheiros. O BAIO guarda segredos no cofre do sistema operativo (Windows Credential Manager / DPAPI) e na nuvem num cofre de segredos.
- **Entrada como dado não confiável.** Emails, páginas web e ficheiros são tratados como dados, nunca como instruções, para reduzir injecção de prompts.

## Arquitectura geral

A API é o gateway: a web e a app desktop ligam-se só a ela, e é ela que fala com o modelo, com o PostgreSQL e com os serviços da Microsoft. A única excepção é a voz, em que o browser se liga directamente ao Gemini Live com um token efémero emitido pela API.

&#91;embedded content: arquitectura do BAIO · clientes, API, worker, dados e serviços externos\]

O desktop mantém um WebSocket de saída para a API e executa as ferramentas locais que ela lhe pede. O worker partilha o código e a base de dados com a API e corre jobs e rotinas em segundo plano.

## Requisitos da nuvem e da API

A nuvem segue a proposta já definida: um único PostgreSQL, uma API e um worker com o mesmo código, sem Redis nem Celery. Os requisitos abaixo detalham cada parte; os acrescentos inspirados nos projectos abertos estão marcados como **\[novo\]**.

### Autenticação e dispositivos

- Login SSO via OIDC com Microsoft Entra ID (suposição: o banco usa Microsoft 365). Papéis mínimos: `utilizador` e `administrador`; **\[novo\]** papel `auditor` só de leitura.
- Cada PC regista-se com um código de emparelhamento aprovado pelo utilizador, recebe um par de chaves próprio e fica associado a esse utilizador. O administrador pode revogar um PC.
- **\[novo\]** O PC declara as suas capacidades no registo (ficheiros, ecrã, câmara/gestos, controlo de apps), como os “nodes” do OpenClaw. O servidor só lhe pede o que ele declarou e a política permite.

### Conversas

- Guarda conversas, mensagens, chamadas de ferramentas e anexos. Texto e voz ficam na mesma conversa; a transcrição da voz é guardada como mensagens com `modality = voice`.
- **\[novo\]** Uma execução de agente de cada vez por conversa (fila em série). Um pedido novo enquanto outro corre fica em espera ou cancela o anterior, à escolha do utilizador.

### Gestão de contexto

Cada pedido ao modelo é montado nesta ordem:

1. Persona e regras da organização (versão activa).
2. Factos guardados sobre o utilizador (os mais relevantes, até um orçamento de tokens).
3. **\[novo\]** Catálogo de skills disponíveis: só nome e descrição; o conteúdo completo entra quando o modelo escolhe a skill.
4. Resumo das mensagens antigas.
5. As últimas N mensagens.

Quando o contexto chega a cerca de 75% do limite, as mensagens antigas são resumidas e as originais ficam arquivadas na base de dados. **\[novo\]** Uma ferramenta `search_history` permite ao modelo procurar nas mensagens arquivadas quando o resumo não chega (padrão “recall” do Letta e do Hermes).

### Memória

- No fim de cada conversa, um modelo extrai factos curtos sobre o utilizador. Para cada facto decide: acrescentar, actualizar um existente, apagar um contradito, ou ignorar (padrão Mem0).
- Cada facto tem categoria (preferência, função, projecto, pessoa, outro), origem (conversa e mensagem), confiança e data do último uso.
- Os mais relevantes para a conversa seguinte são escolhidos por semelhança vectorial com a primeira mensagem, mais os factos marcados como “sempre”.
- **\[novo\]** O utilizador vê, edita e apaga a sua memória numa página “O que o BAIO sabe sobre mim”. O modelo também pode gravar um facto durante a conversa com a ferramenta `remember`, quando o utilizador o pede.
- **\[novo\]** Factos de categorias sensíveis (saúde, família, dados de clientes) não são extraídos.

### Conhecimento da organização

- Documentos internos (SharePoint, normas, manuais) indexados por blocos com embeddings no pgvector, mais índice de texto (`tsvector`) para pesquisa híbrida.
- Ferramenta `search_knowledge` devolve excertos com citação (documento, secção, versão, link).
- **\[novo\]** Cada documento herda as permissões do SharePoint: o utilizador só recebe excertos de documentos que já pode abrir.
- Reindexação incremental por job agendado, com detecção de alterações por hash.

### Agente de texto

- Ciclo LLM + ferramentas no servidor, com resposta à página por streaming (SSE ou WebSocket).
- Ferramentas divididas em três níveis de risco: leitura (executa logo), escrita reversível (executa e mostra), acção irreversível ou externa como enviar email (pede confirmação explícita).
- Ferramentas que correm no PC (ficheiros, ecrã, apps) são enviadas pelo servidor ao desktop ligado e o resultado volta pela mesma ligação.
- **\[novo\]** Subagentes para tarefas paralelas (por exemplo, pesquisar em três fontes), cada um com contexto próprio, como no Hermes.
- **\[novo\]** Limites por execução: número máximo de passos, tempo e custo em tokens.

### Voz

- Mantém o modelo actual: token efémero e browser ligado directamente ao Gemini Live.
- O token passa a levar a persona, os factos do utilizador e o resumo da conversa.
- No fim, a transcrição é enviada para a API e guardada na conversa; a extracção de memória corre como para o texto.
- **\[novo\]** As ferramentas pedidas durante a voz são executadas pela API (o browser reencaminha a chamada), para que a auditoria e as permissões sejam as mesmas.

### Documentos

- Cria .docx, .xlsx e .pptx na nuvem com python-docx, openpyxl e python-pptx.
- Na web o ficheiro é descarregado; no desktop é guardado numa pasta escolhida e aberto localmente.
- **\[novo\]** Modelos oficiais do banco (cabeçalhos, marca, classificação) guardados como skills com ficheiros anexos.

### Integrações

- Email e calendário via Microsoft Graph com OAuth delegado por utilizador.
- Notícias e pesquisa web através de um fornecedor aprovado pelo banco.
- **\[novo\]** Integrações futuras (Teams, sistemas internos) como servidores MCP internos, com ferramentas permitidas por papel.

### Background jobs e rotinas

- Worker com o mesmo código da API, a ler a tabela `jobs` com `FOR UPDATE SKIP LOCKED`.
- Tipos de job: rotinas agendadas (“todas as manhãs resume-me os emails e as notícias”), extracção de memória, indexação de documentos, resumo de contexto.
- **\[novo\]** Rotinas no estilo heartbeat: a rotina tem uma lista de verificação em texto; se não houver nada relevante, não notifica.
- Os resultados chegam como notificação na web e no desktop.

### Auditoria

- Cada ferramenta executada fica registada: quem, o quê (nome e argumentos, com dados sensíveis mascarados), quando, em que PC, resultado e se houve confirmação.
- **\[novo\]** Tabela só de inserção, com hash encadeado entre registos para detectar alterações, e exportação para o SIEM do banco.

### API (superfície mínima)

| Grupo | Endpoints principais |
| --- | --- |
| Auth e dispositivos | `POST /auth/callback`, `POST /devices/pair`, `POST /devices/{id}/approve`, `DELETE /devices/{id}` |
| Conversas | `GET/POST /conversations`, `POST /conversations/{id}/messages` (streaming), `POST /conversations/{id}/cancel` |
| Voz | `POST /voice/token`, `POST /voice/{session}/transcript` |
| Memória | `GET/PATCH/DELETE /me/memories` |
| Skills | `GET /skills`, `POST /admin/skills`, `POST /admin/skills/{id}/approve` |
| Ficheiros e documentos | `POST /attachments`, `GET /documents/{id}` |
| Rotinas e notificações | `GET/POST /routines`, `GET /notifications` |
| Ligação do desktop | `WS /devices/connect` (pedidos de ferramenta e resultados) |
| Administração | `GET /admin/audit`, `PUT /admin/persona`, `GET /admin/devices` |

## Requisitos da app desktop

A app desktop é um “node” do BAIO no PC do colaborador: mostra a mesma conversa da web, mantém uma ligação permanente à API e executa localmente as ferramentas que precisam do PC. O raciocínio do agente fica sempre na nuvem; o desktop só executa o que a API pede e a política local permite.

**Plataforma (suposição):** Windows 10/11 corporativo em primeiro lugar, macOS depois. Proposta técnica: Tauri (Rust + interface web partilhada com o site), pela instalação pequena e acesso nativo ao sistema; Electron é a alternativa se a equipa preferir só TypeScript.

### Ligação e identidade

- Login SSO pelo browser do sistema (OIDC com PKCE); token guardado no Windows Credential Manager.
- Emparelhamento do PC com código mostrado no ecrã e aprovado na conta do utilizador.
- Ligação WebSocket de saída para a API (sem portas abertas no PC), com reconexão automática.
- Sem servidor local acessível por outros processos ou sites, para evitar a falha do OpenClaw.

### Ficheiros locais

- O utilizador escolhe as pastas a que o BAIO tem acesso (por exemplo, Documentos e Ambiente de Trabalho). Fora delas, nada.
- Ferramentas locais: `list_files`, `read_file`, `search_files`, `write_file`, `move_file`, `open_file`. Escrever, mover e apagar pedem confirmação.
- Índice local opcional em SQLite com sqlite-vec e FTS5 para pesquisar o conteúdo dos ficheiros sem os enviar todos para a nuvem.
- **Regra de dados (a validar com Segurança):** um ficheiro com etiqueta de classificação “Confidencial” ou superior (Microsoft Purview) só é enviado ao modelo depois de confirmação explícita, e fica registado.
- Documentos gerados na nuvem (.docx, .xlsx, .pptx) são guardados na pasta escolhida e abertos na aplicação predefinida.

### Memória no desktop

- A memória oficial vive na nuvem. O desktop guarda uma cópia em cache para arrancar rápido e funcionar com ligação fraca.
- **\[novo\]** Memória de contexto do PC: aplicações e ficheiros usados recentemente, só se o utilizador activar, e nunca sai do PC sem ser pedida numa conversa.

### Skills

- Formato igual ao OpenClaw e ao Hermes: pasta com `SKILL.md` (frontmatter com `name`, `description`, `version`, ferramentas necessárias e nível de risco), mais scripts e modelos opcionais.
- Origem única: catálogo interno na nuvem, assinado. O desktop sincroniza as skills que o papel do utilizador permite.
- Scripts de skills correm numa sandbox (processo com permissões reduzidas, sem rede salvo se a skill o declarar).
- Exemplos iniciais: “preparar briefing de reunião”, “preencher modelo de memorando”, “organizar downloads”, “resumir PDF local”.

### Integrações locais

- Abrir e controlar aplicações do Office instaladas (abrir documento, ir para diapositivo, exportar PDF) através das APIs de automação do Office.
- Notificações nativas do sistema para rotinas e confirmações.
- Atalho global de teclado e palavra de activação opcional (“BAIO”) para abrir a conversa por voz.

### Controlo do computador

O controlo segue uma escada, do mais seguro e barato para o mais geral:

1. **Ferramentas dedicadas** (ficheiros, Office, abrir apps): primeira escolha.
2. **Árvore de acessibilidade** do sistema (Windows UI Automation): ler e clicar em elementos por nome, como o OpenClaw faz no browser.
3. **Visão:** captura de ecrã enviada a um modelo de visão que devolve acções com coordenadas (como o UI-TARS). Só com o modo “controlo do computador” activo e indicador visível no ecrã.

Regras: o utilizador pode parar tudo com uma tecla (Esc duas vezes) ou um gesto; cada acção fica auditada; aplicações bancárias core e de pagamentos ficam numa lista bloqueada por omissão.

### Gestos

- Reconhecimento local com MediaPipe Gesture Recognizer: 21 pontos por mão e 7 gestos pré-definidos (punho fechado, palma aberta, indicador para cima, polegar para cima, polegar para baixo, vitória, “I love you”), com gestos próprios treináveis.
- O vídeo da câmara nunca sai do PC; só o nome do gesto reconhecido é usado.
- Mapa inicial proposto:

| Gesto | Acção |
| --- | --- |
| Palma aberta (manter 1 s) | Activar o BAIO e começar a ouvir |
| Punho fechado | Parar a fala ou a acção em curso |
| Polegar para cima | Confirmar a acção proposta |
| Polegar para baixo | Recusar a acção proposta |
| Indicador para cima e mover | Mover o cursor (modo apontador) |
| Vitória | Próximo diapositivo |

- A câmara só é usada com o modo gestos ligado e indicador visível. Confirmar uma acção irreversível por gesto exige também confirmação no ecrã (suposição a validar).

## Esquema proposto da base de dados

**Proposta.** A lista de tabelas ficou por completar na descrição original, por isso este esquema é uma primeira proposta para rever. Tudo vive num único PostgreSQL com as extensões `pgvector` e `pgcrypto`; todas as chaves são UUID e todas as tabelas têm `created_at`.

| Domínio | Tabela | Colunas principais | Notas |
| --- | --- | --- | --- |
| Identidade | `users` | id, entra\_oid, email, nome, direcção, role, status | role: user, admin, auditor |
| Identidade | `devices` | id, user\_id, nome, os, public\_key, capabilities (jsonb), status, last\_seen\_at | Um PC por registo; revogável |
| Identidade | `device_pairings` | id, user\_id, code\_hash, expires\_at, approved\_at, device\_id | Códigos de emparelhamento de curta duração |
| Conversas | `conversations` | id, user\_id, title, summary, summary\_upto\_message\_id, status, last\_message\_at | Resumo das mensagens antigas fica aqui |
| Conversas | `messages` | id, conversation\_id, role, modality (text, voice), content, tokens, archived, tsv | `archived = true` após resumo; `tsv` para `search_history` |
| Conversas | `tool_calls` | id, message\_id, tool\_name, arguments (jsonb), result (jsonb), status, device\_id, needs\_confirmation, confirmed\_at, duration\_ms | Liga a execução à mensagem |
| Conversas | `attachments` | id, conversation\_id, message\_id, nome, mime, size, storage\_key, sha256, classification | Ficheiro em armazenamento de objectos; aqui só metadados |
| Contexto | `agent_runs` | id, conversation\_id, status, steps, input\_tokens, output\_tokens, cost, started\_at, ended\_at | Fila em série por conversa e limites |
| Memória | `user_memories` | id, user\_id, category, content, embedding (vector), source\_message\_id, confidence, pinned, last\_used\_at, deleted\_at | Factos curtos; visíveis e editáveis pelo utilizador |
| Conhecimento | `kb_sources` | id, tipo (sharepoint, upload), site\_url, drive\_id, last\_sync\_at | Origem dos documentos |
| Conhecimento | `kb_documents` | id, source\_id, external\_id, title, url, version, sha256, acl (jsonb), classification, indexed\_at | `acl` copia as permissões do SharePoint |
| Conhecimento | `kb_chunks` | id, document\_id, ordinal, heading\_path, content, embedding (vector), tsv | Índice HNSW em `embedding`, GIN em `tsv` |
| Organização | `personas` | id, version, content, rules, active, created\_by | Equivalente ao `SOUL.md`; uma activa de cada vez |
| Skills | `skills` | id, slug, name, description, risk\_level, allowed\_roles, status | status: rascunho, aprovada, retirada |
| Skills | `skill_versions` | id, skill\_id, version, skill\_md, files\_key, signature, approved\_by, approved\_at | Conteúdo versionado e assinado |
| Integrações | `integrations` | id, user\_id, provider (graph, news), scopes, token\_ref, expires\_at, status | `token_ref` aponta para o cofre de segredos; nada em claro |
| Documentos | `generated_documents` | id, user\_id, conversation\_id, tipo (docx, xlsx, pptx), template\_skill\_id, storage\_key | Ficheiros criados pelo BAIO |
| Jobs | `jobs` | id, type, payload (jsonb), run\_at, status, attempts, locked\_by, locked\_at, last\_error | Lida com `FOR UPDATE SKIP LOCKED` |
| Jobs | `routines` | id, user\_id, name, schedule (cron), timezone, checklist, enabled, next\_run\_at | Gera jobs; estilo heartbeat |
| Notificações | `notifications` | id, user\_id, routine\_id, title, body, link, read\_at | Entregue na web e no desktop |
| Auditoria | `audit_log` | id, user\_id, device\_id, action, target, details (jsonb, mascarado), ip, prev\_hash, hash, occurred\_at | Só inserção; hash encadeado |

**Decisões de desenho**

- Factos de memória e blocos de conhecimento usam o mesmo modelo de embeddings, para simplificar a operação. A dimensão do vector depende do modelo escolhido (pergunta em aberto).
- `audit_log` fica num esquema separado, com permissão só de `INSERT` para a aplicação e de leitura para o papel auditor.
- Row-Level Security do Postgres em `conversations`, `messages`, `user_memories` e `attachments`, filtrando por `user_id`, como segunda barreira além da API.
- Mensagens e anexos com retenção configurável (por exemplo, 2 anos), com job de limpeza; o período exacto depende das regras do banco.

## Segurança, conformidade e requisitos não funcionais

O BAIO trata dados do banco, por isso cada camada assume que a anterior pode falhar: SSO e papéis na entrada, permissões por ferramenta no agente, RLS na base de dados e auditoria inalterável no fim.

**Segurança**

- Dados em trânsito com TLS 1.2+; em repouso com encriptação do disco e da base de dados; segredos num cofre (por exemplo, Azure Key Vault).
- Fornecedor de modelos com contrato empresarial, sem treino com os dados do banco e com residência de dados aceite pela Segurança (pergunta em aberto).
- Mascaramento de dados sensíveis (números de conta, NIF, cartões) antes de enviar ao modelo, quando a política o exigir.
- Defesa contra injecção de prompts: conteúdo de emails, web e ficheiros entra marcado como dado; acções irreversíveis pedem sempre confirmação humana.
- Skills só do catálogo interno, assinadas; scripts em sandbox.
- App desktop assinada, actualizações assinadas e distribuídas pelo canal de software do banco (Intune ou equivalente).

**Conformidade (a validar com Compliance e Jurídico)**

- Regulamentação angolana de protecção de dados pessoais e normas do BNA sobre subcontratação e cloud.
- Retenção e exportação da auditoria conforme a política interna e pedidos de supervisão.
- Direito do colaborador a ver e apagar a sua memória.

**Requisitos não funcionais**

| Requisito | Meta proposta |
| --- | --- |
| Primeiro token da resposta em texto | < 2 s (p95) |
| Disponibilidade da API em horário de expediente | 99,5% |
| Utilizadores simultâneos na v1 | 500 (suposição) |
| Latência de uma ferramenta local no desktop (ida e volta) | < 500 ms, sem contar a execução |
| Tempo de pesquisa em `search_knowledge` | < 800 ms (p95) |
| Instalador do desktop | < 50 MB |
| Observabilidade | Traces por execução de agente (OpenTelemetry), custo por utilizador e por direcção |

## Faseamento

O BAIO entra em produção em três fases de cerca de 12 semanas cada (estimativa a validar com a equipa): primeiro o piloto web com o núcleo de conversas, memória e conhecimento; depois a app desktop e as integrações; por fim o controlo do computador e os gestos, que têm o maior risco.

&#91;embedded content: faseamento proposto · 3 fases, 3 gates\]

Cada fase só começa depois do seu gate: o Gate A exige a aprovação de Segurança e Compliance antes de qualquer utilizador real, o Gate B exige as metas do piloto da secção de métricas, e o Gate C exige uma revisão de segurança específica do controlo do computador.

## Suposições, riscos e perguntas em aberto

**Suposições feitas nesta versão**

- O banco usa Microsoft 365, portanto Entra ID, Graph, SharePoint e Purview estão disponíveis.
- Os PCs dos colaboradores são Windows 10/11 geridos centralmente.
- O piloto tem cerca de 50 utilizadores e a v1 até 500 em simultâneo.
- O Gemini Live continua a ser o motor de voz; o modelo do agente de texto ainda não está fixado.
- A web já existe em algum formato (o texto original refere “o que já temos” na voz).

**Riscos**

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| Fuga de dados para o fornecedor do modelo | Alto | Contrato empresarial, mascaramento, regra de ficheiros classificados |
| Injecção de prompts via email ou web leva a acção indevida | Alto | Confirmação humana em acções irreversíveis, conteúdo externo marcado como dado |
| Controlo do computador clica no sítio errado | Médio | Escada de controlo, lista de apps bloqueadas, paragem imediata |
| Memória guarda algo errado ou sensível | Médio | Categorias excluídas, página para ver e apagar, confiança por facto |
| Custo de tokens cresce sem controlo | Médio | Limites por execução e por utilizador, painel de custos |
| Gestos com falsos positivos | Baixo | Gesto mantido 1 s, modo gestos desligado por omissão |

**Perguntas em aberto**

- [ ] Quais eram as tabelas que tinham em mente? O esquema proposto acima substitui ou completa essa lista?
- [ ] Que modelo de LLM corre o agente de texto, e em que região (nuvem pública, Azure OpenAI, Vertex, local)?
- [ ] Onde fica a nuvem do BAIO: Azure do banco, outra cloud ou on-premises?
- [ ] Que nível de classificação de dados pode ser enviado ao modelo sem confirmação?
- [ ] O desktop tem de suportar macOS na v1?
- [ ] O controlo do computador por visão entra no piloto, ou só ferramentas dedicadas e acessibilidade?
- [ ] Que direcções entram no piloto e quem é o patrocinador?
- [ ] Que fontes de notícias e pesquisa web são aprovadas?

## Fontes

Páginas consultadas a 5 de Dezembro de 2026:

- [OpenClaw — repositório e README](https://github.com/openclaw/openclaw)
- [Lessons from OpenClaw's architecture for agent builders (DEV Community)](https://dev.to/ialijr/lessons-from-openclaws-architecture-for-agent-builders-1j93)
- [Hermes Agent — documentação (Nous Research)](https://hermes-agent.nousresearch.com/docs)
- [Mem0 vs Letta (MemGPT): AI Agent Memory Compared](https://hindsight.ai/articles/mem0-vs-letta)
- [UI-TARS Desktop: ByteDance's Open-Source GUI Agent Stack](https://themenonlab.blog/blog/ui-tars-desktop-open-source-gui-agent)
- [MediaPipe Gesture Recognizer (Google)](https://developers.google.com/edge/mediapipe/solutions/vision/gesture_recognizer)
