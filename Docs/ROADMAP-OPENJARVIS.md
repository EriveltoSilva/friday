# Roadmap OpenJarvis → BAIO: o assistente e secretário do dia a dia

O que vamos trazer do [OpenJarvis](../zexemplos/OpenJarvis) (Stanford, "Personal AI, On Personal Devices") para o
BAIO deixar de responder só quando lhe perguntam e passar a **cuidar do dia do utilizador**:
- dizer, de manhã, o que tem pela frente;
- dizer o que precisa da sua atenção e o que ficou a correr;
- falar disso em voz no desktop e mostrá-lo na web;
- ligar-se às aplicações da vida dele, as do trabalho e as pessoais.

Complementa o [ROADMAP](ROADMAP.md) principal e o [ROADMAP-JARVIS](complet/ROADMAP-JARVIS.md) (concluído).

> **Licença:** o OpenJarvis é **Apache-2.0**: podemos copiar código. Em cada ficheiro copiado ou adaptado:
> - mantém-se o aviso de autoria deles no topo, com a indicação "alterado para o BAIO";
> - acrescenta-se uma linha em `THIRD_PARTY.md` (ficheiro de origem, versão, o que mudou).
>
> O Jarvis do Eric continua AGPL: dele, só ideias.

**O OpenJarvis é para uma pessoa num PC.** O BAIO é multiutilizador, num ambiente de trabalho empresarial, com web e desktop. Por
isso, tudo o que vem de lá passa pelas nossas regras:
- tudo é por utilizador;
- as chaves dos serviços ficam seladas no servidor;
- a política de ferramentas decide tudo: o que tem efeito fora pede sempre o sim do utilizador;
- **cada utilizador monta o seu BAIO**: os conectores, os servidores MCP e os procedimentos que liga, e os que
  desliga, são escolha e responsabilidade dele, não do administrador. Quem expõe um sistema por MCP decide o que
  cada papel vê; o BAIO confia nesse filtro.

Ordem: O0 → O1 → O2 → O3 → O4 → O5 → O6 → O7 → O8 → O9. O resumo do dia (O2) começa cedo, com as fontes que já
temos, e cresce a cada fase seguinte. Marca `[x]` quando um item fica implementado e testado.

---

## O0 · Segurança primeiro

- [x] **Endereços que o servidor alcança** (`core/addresses.py`):
  - o **`web_fetch`** (o modelo escolhe a página) só alcança endereços públicos, depois de resolver o nome e a cada
    redirecionamento, incluindo o IPv4 escondido em IPv6 (NAT64, 6to4, Teredo, `::ffff:`) e os números
    disfarçados (`2130706433`, `0x7f.1`);
  - o **MCP é livre**: o utilizador liga-se a qualquer servidor, na internet ou dentro do banco, por https ou
    http. A única recusa é o serviço de metadados da nuvem (endereços link-local como `169.254.169.254`), que
    nunca é um MCP e entrega as credenciais da própria máquina. A verificação corre em cada chamada.
- [x] Mais padrões de segredos no `core/redact.py`: chaves AWS (`AKIA…`, `aws_secret_access_key=`), chaves
      privadas PEM (inteiras ou cortadas), passwords dentro de endereços (`postgres://u:p@…`, `redis://:p@…`),
      tokens do GitHub e GitLab (`github_pat_`, `glpat-`), além dos que já havia (`sk-ant-…`, `ghp_…`, `xoxb-…`).
      Um teste por padrão, e texto normal que não pode ser tocado (`tests/core/test_redact.py`).
- [x] **O que os contentores e o agente de código nunca recebem:**
  - no servidor, o contentor do `run_command` e dos motores só monta uma área do espaço de trabalho de um
    utilizador, pelo caminho real (uma ligação simbólica não leva para fora). Nunca o espaço de trabalho inteiro,
    os ficheiros todos de um utilizador, nem nada do servidor (`.env`, chaves, outros utilizadores):
    `sandbox.mountable`;
  - no PC, não se pode autorizar o disco inteiro, a pasta pessoal, o sistema, nem onde ficam chaves (`.ssh`,
    `.aws`, `.gnupg`, `.azure`, `.kube`, `.docker`, `AppData`, `gcloud`). As Definições recusam, e a app do
    desktop volta a verificar sobre o caminho real, também dentro de uma pasta boa.
- [x] **Limite por utilizador e por ferramenta**, por minuto e por hora, contra agentes descontrolados e recolha
      em massa por `web_fetch`/MCP:
  - contado a partir da auditoria (`tbl_tool_calls`), por isso vale entre processos e workers;
  - os valores por omissão vêm das definições (`BAIO_TOOL_RATE_PER_MINUTE`, `_PER_HOUR`, `BAIO_TOOL_RATES`);
  - o administrador muda-os para um utilizador na página de administração (Utilizadores → Ferramentas). Só o que
    mudou fica na base de dados (`tbl_tool_limits`), e quem não tem alterações segue as definições, também
    quando estas mudam. "Repor o padrão" volta a segui-las;
  - também na voz.
- [x] **CI de segurança** (`.github/workflows/security.yml`, também todas as segundas-feiras):
  - Bandit (falha com severidade e confiança altas);
  - `pip-audit` sobre o `uv.lock`;
  - `npm audit` (alta e crítica) na web e no desktop;
  - exceções com data de fim em `.github/audit-exceptions.json`: passada a data, volta a falhar. Hoje há uma, o
    `tar` do `electron-builder`, que só é usado no build e não vai na app.

## O1 · Agente mais robusto

- [x] **Guarda de repetição mais forte** (`agents/loop.py`). Além da mesma chamada 3 vezes seguidas, apanha:
  - ciclos A-B-A-B e A-B-C-A-B-C nas últimas 6 chamadas (comparando as chamadas e o que deram);
  - chamadas iguais não seguidas (a 4.ª igual é recusada);
  - um orçamento por ferramenta numa execução (`Tool.budget`: 20 por omissão, 6 nas que consultam estados:
    `list_agents`, `agent_report`, `list_jobs`, `pc_screenshot`, `pc_windows`, `pc_look`).

  Avisa no primeiro ciclo (`_aviso` no resultado) e recusa no segundo.
- [x] **Encurtar o contexto em execuções longas** (`agents/compact.py`, para conversas e agentes em fundo).
  Primeiro, sem modelo e a cada volta: os resultados antes dos 4 últimos ficam com 2000 caracteres, e um resultado
  que a mesma ferramenta voltou a dar só aponta para o mais recente. Só se ainda passar de
  `BAIO_AGENT_STEPS_CHARS` (100 000) é que o modelo resume os resultados antigos, uma vez; o resumo fica no lugar
  de um resultado de ferramenta (informação, nunca a voz do utilizador). O histórico guardado não muda.
- [x] **Prompt com prefixo fixo**, para os fornecedores aproveitarem a cache (`agents/context.py`):
  - primeiro o que não muda: persona, regras, ferramentas, orientação de delegação, procedimentos, projeto;
  - no fim o que muda: nome e data, memória, resumo.
- [x] **Ferramenta `calculator`** (`agents/tools/calc.py`). A expressão é lida como árvore (AST), nunca corrida,
      em `Decimal` (arredondamento bancário, metade para cima): juros, prestações (`pmt`), valor futuro (`fv`),
      percentagens, câmbios. O prompt diz para nunca fazer contas de dinheiro "de cabeça".
- [x] **Health check a sério** (`src/health.py`):
  - `/health/ready` responde 200 ou 503 com o estado de cada parte: a base de dados, as migrações em dia, as
    chaves dos fornecedores (só quais, nunca o valor), o worker (trabalhos atrasados e o batimento do `tick`) e o
    relay a ouvir;
  - `uv run task doctor` faz o mesmo na consola, com saída JSON e código de saída 1 se algo falha (o batimento e
    o relay são do processo do servidor: a consola diz que não os vê);
  - `/health` continua a ser só "estou vivo".

## O2 · O resumo do dia (o centro deste roadmap)

O BAIO como secretário. De manhã, ou quando o utilizador pedir, junta tudo o que importa no dia dele e conta-o de
forma curta.

Visto no OpenJarvis:
- `tools/digest_collect.py`: os documentos dos conectores agrupados em secções fixas (MESSAGES, CALENDAR,
  WORLD, MUSIC…), com um formatador por conector.
- `agents/morning_digest.py`: um prompt por secção ("cobre só o que foi dado"), a narrativa escrita pelo modelo e
  a versão falada (sem títulos nem marcadores) por TTS.
- `agents/digest_store.py`: um resumo por dia em SQLite (`get_today` no fuso do utilizador).
- `evals/scorers/daily_digest.py`: frases esperadas e a ordem, e uma nota pedida a outro modelo.

Aproveitámos:
- as secções e a regra de só falar do que foi recolhido;
- o resumo guardado por dia;
- a versão falada.

Melhor aqui:
- o resumo é por utilizador (Postgres), com as secções do banco: agenda, correio, tarefas, agentes, aprovações;
- as horas e os números do texto do modelo são conferidos com os factos, em vez de avaliados por outro modelo; se
  algum não bate, o modelo escreve de novo uma vez, e depois vale o texto feito pelo código;
- serve a web, o desktop (palco e voz) e os canais.

**O que o resumo cobre**, por secções; cada uma só aparece se tiver dados:
- **Agenda:** reuniões de hoje, conflitos, a próxima e o que preparar para ela.
- **Email:** o que precisa de resposta e de quem, o que espera por ele, o que pode ignorar.
- **Pendentes:** tarefas para hoje e em atraso.
- **O BAIO trabalhou:**
  - agentes em fundo (a correr, acabados, falhados);
  - trabalhos agendados para hoje;
  - confirmações e procedimentos à espera do utilizador;
  - tarefas do agente de código.
- **Clima:** na cidade dele, com avisos como chuva ou calor.
- **Mensagens:** menções e não lidas nas apps ligadas.
- **Notícias:** pelos interesses dele.
- **Lembretes e aniversários.**
- **Saúde e sono:** opcional, nunca por omissão.

**Como é feito:**
- [x] **Recolha por secções** (`src/brief/sources.py`):
  - cada fonte é uma função `collect(user, day) -> Section` com itens já factuais (título, hora, de quem, link,
    ação possível) e um formatador próprio;
  - uma fonte que falha não estraga o resumo: a secção diz "não consegui ler o X";
  - as fontes correm em paralelo, com limite de tempo.
- [x] **Escrita pelo modelo**, com regras (`src/brief/compose.py`):
  - só fala do que está nos itens, nunca inventa uma secção vazia, e por ordem de importância;
  - duas formas: **falada** (60 a 90 s, sem listas nem links, cortada por frases) e **escrita** (cartões com
    ações);
  - usa o tratamento que o utilizador escolheu ("Bom dia, Erivelto"), com moderação;
  - **verificado, não confiado** (melhor do que o avaliador do OpenJarvis, que pede a outro modelo uma nota):
    cada hora e número do texto tem de estar nos factos. Se não estiver, escreve de novo uma vez, dizendo o que
    estava errado; se ainda falhar, ou o modelo falhar, o resumo é montado sem modelo, a partir dos mesmos
    factos. Nunca fica vazio nem inventa.
- [x] **Arquivo do dia** (`tbl_daily_briefs`):
  - um por utilizador e por dia, com as secções em JSON, o texto, o texto falado e quando foi feito;
  - pedir outra vez devolve o guardado, e "atualiza" faz de novo;
  - há histórico dos dias anteriores.
- [x] **Definições** do utilizador (Definições → O meu dia; `brief` nas definições):
  - ligado ou desligado, hora e dias da semana, fuso;
  - secções e a ordem delas, a cidade do clima, os interesses para as notícias;
  - falado ou só escrito; o tratamento; começar a primeira conversa do dia por ele. Substitui o `morning_brief`
    (o valor guardado passa para `brief.on_first_chat`).
- [x] **Quando acontece** (falta o desktop ao abrir/desbloquear o PC):
  - à hora marcada, como trabalho agendado: fica pronto e notifica;
  - quando o utilizador pede, **por voz ou por texto**: "BAIO, briefing", "Jarvis, briefing", "bom dia", "o que
    tenho hoje?", "resumo do dia", "o que há no meu email?". Funciona pela ferramenta
    `daily_brief(sections?, day?)`, com o nome que o utilizador deu ao assistente;
  - no desktop, ao abrir ou desbloquear o PC pela primeira vez no dia, se o utilizador quiser.
- [x] **Aprofundar um ponto**, por voz ou texto (`brief_item`; as ações usam as ferramentas que já existem, com
      confirmação):
  - cada item do resumo guarda a sua origem (o email, a reunião, a tarefa, o agente, com o id no conector);
  - quando o utilizador pergunta por um ponto ("fala-me da reunião das 10", "o que diz o email da Ana?", "porque
    falhou esse agente?"), o BAIO vai buscar o detalhe completo à origem (`brief_item(id)`: o email inteiro, quem
    vem à reunião e os documentos, o relatório do agente) e conversa sobre ele;
  - daí segue naturalmente para uma ação, sempre com confirmação: responder, aceitar, adiar, repetir o agente.
- [x] **Desktop com voz:**
  - o Jarvis lê o resumo em voz, pelo Live ou pela voz local (`daily_brief` dá a versão falada pronta);
  - o utilizador interrompe (a interrupção do Live), salta secções ("passa à frente", regra na persona) e pede
    detalhe ("fala-me desse email da Ana": `brief_item`);
  - o **cartão do resumo fica no palco enquanto fala** (`BriefCard`, quando `daily_brief` devolve `show_brief`);
    na web, o mesmo cartão por cima da conversa;
  - **ao abrir ou desbloquear o PC** pela primeira vez no dia (`powerMonitor`: `unlock-screen`, `resume`, e o
    arranque da app), se o utilizador ligou "Contar-mo ao abrir o PC";
  - também por palavra de ativação ("Olá BAIO, o meu dia": o resto da frase segue como pergunta).
- [x] **Web: página "O meu dia"** (`/hoje`; o rascunho de resposta a um email e marcar uma tarefa chegam com a
      O3):
  - as secções em cartões, cada item com a sua ação: abrir a reunião, rascunho de resposta ao email (com
    confirmação), marcar tarefa como feita, ver o agente que correu;
  - um botão "Ouvir o resumo";
  - também abre como resposta na conversa quando o utilizador pede.
- [x] **Fim do dia** (opcional; `src/brief/evening.py`, `GET /me/brief/evening`, `daily_brief(evening=true)`):
  - secções "Feito hoje", "Fica para amanhã" e "A primeira coisa de amanhã" (a primeira reunião de amanhã, quando
    a agenda está ligada);
  - guardado à parte do da manhã (`tbl_daily_briefs.kind`), à hora escolhida, com notificação;
  - na página O meu dia, botão "Fecho do dia"; nas Definições (web e desktop), ligado e hora.
- [x] **Avisos durante o dia**, só em momentos calmos e respeitando o "não incomodar" (`src/brief/alerts.py`,
  no mesmo minuto do agendador; `tbl_notifications.kind` e `ref` para não repetir):
  - "reunião daqui a 10 minutos";
  - "chegou um email importante da Ana";
  - "o agente terminou" (`jobs/news.py`, `kind="agent"`);
  - nas horas de "não incomodar" (Definições, web e desktop) ficam `silent`: vão para a lista, sem aviso nem voz;
  - na web um aviso no canto, e a voz conta-os num momento calmo; no desktop o palco faz o mesmo
    (`lib/stage/notices.ts`).

- [x] **A voz com as mesmas ferramentas e canais que o texto** (web e desktop):
  - todas as ferramentas do agente vão para o Gemini Live, também as que pedem confirmação. No desktop junta-se às
    do palco (o palco corre as suas; as outras correm no servidor, verificadas e registadas como no texto);
  - o desktop recebe o mesmo contexto do texto: as regras da persona, os factos, os procedimentos;
  - **confirmação por voz** (`agents/voice.py`): a ação fica à espera e o modelo pergunta. O sim só vem do
    utilizador: um clique (o círculo no palco, o cartão na web, com **Aprovo** e **Nego**) ou o que a app OUVIU
    ele dizer, que vai com `confirm_action` num campo que o modelo não escreve. «Sim», «eu aprovo», «confirmo»
    fazem; «não», «eu nego», «cancela» recusam; o que não for claro fica à espera. Expira em 5 minutos.
  - **abrir um ficheiro de trabalhos passados** (`open_file(name)`): procura pelo nome em todas as áreas do
    utilizador (conversas, projetos, agentes), o mais recente primeiro, e mostra-o: no palco (visor numa moldura
    isolada), na web (voz e texto) com `GET /me/files`. Diz de onde veio («a conversa X») e o que mais encontrou.

**Ferramentas que o resumo traz** (servem também sozinhas):
- [x] **`weather(city?, days?)`:** tempo atual, previsão e avisos, por Open-Meteo (sem chave, geocodificação
      incluída). A cidade do utilizador vem das definições; no desktop, a localização do PC só com autorização.
- [x] **`my_activity`** e **"Atividade"** (na página O meu dia, `GET /me/activity`): tudo o que está ou esteve a
      correr em nome do utilizador, no
      mesmo sítio:
  - agentes em fundo, trabalhos agendados e as próximas execuções;
  - tarefas do agente de código, confirmações à espera, procedimentos por validar;
  - erros recentes.
- [x] **`remind_me(when, what)`** e `cancel_reminder`: lembretes simples, mais leves do que um trabalho agendado.
      Avisam no desktop, na
      web e em voz.
- [x] Modelos prontos como procedimentos (`src/skills/catalog.py`, da organização, criados ao arrancar):
      **preparar reunião** (quem vem, o último email com eles, os documentos) e **triagem do email** (responder /
      delegar / arquivar). Cada um pode desligá-los em O meu agente.

**Por fases:**
1. ✅ **Primeiro com as fontes que já temos:** notificações, agentes, trabalhos agendados, clima, notícias (web).
2. ✅ **Depois:** agenda, email e tarefas, com os conectores da O3 (secções `agenda`, `inbox`, `tasks`).
3. **Por fim:** mensagens e saúde, com a O4.

## O3 · Conectores do trabalho (Microsoft 365 e Google)

Visto no OpenJarvis (`connectors/`: `base.py` com `Document` e `sync(since, cursor)`, `sync_engine.py` com o
checkpoint por conector, `oauth.py`, `gmail.py`, `gcalendar.py`, `outlook.py` por IMAP, e o índice em
`knowledge_store.py` + `hybrid_search` com RRF). Aproveitámos as ideias (documento comum, cursor guardado depois
de cada página, dedupe por sha256, RRF), não o código: lá corre em threads num processo de um só utilizador e com
SQLite; aqui é multiutilizador, no worker com `FOR UPDATE SKIP LOCKED`, em PostgreSQL com pgvector.

- [x] **O BAIO de cada um: o utilizador configura, o agente só usa** (web e desktop):
  - página **"O meu agente"** (`/meu-agente`, na barra lateral): as contas (Ligar por OAuth, ou um campo para a
    chave, selada e nunca mostrada de novo), os servidores MCP (acrescentar com nome, endereço e chave) e os
    procedimentos; no desktop, a mesma secção em Definições ("Ligar" abre o browser);
  - cada conta, servidor MCP e procedimento tem um **interruptor**; "Ler agora" e "Apagar tudo" nas contas;
  - **o que está desligado não chega ao agente** (`agents/tools/available.py`: `Tool.needs`): as ferramentas de
    uma fonte que não está ligada não vão ao modelo, nem no texto nem na voz, e o ciclo recusa-as; um
    procedimento desligado (`skills_off`) sai do índice; uma ligação MCP desligada é como se não existisse;
  - saíram do agente `add_connection` e `remove_connection`: ligar e desligar é só na interface
    (`POST /connections`, `/connectors/*`).
- [x] **Base comum dos conectores** (`src/connectors/`):
  - `tbl_connector_accounts`: utilizador, conector, credenciais seladas, âmbitos, ligado/desligado, último erro;
  - OAuth com PKCE e estado assinado (`oauth.py`); as apps registam-se em `BAIO_OAUTH_CLIENTS`; tokens renovados
    2 minutos antes de expirarem; um `invalid_grant` marca a conta "volta a ligar";
  - "apagar tudo" remove a conta, o que foi lido e o índice (cascata).
- [x] **Sincronização com marcador de progresso** (`sync.py`):
  - `tbl_connector_sync` por fonte: cursor (delta do Graph, historyId do Gmail, página do Drive…), última leitura,
    último erro, itens;
  - página a página, o cursor guardado depois de cada uma; um lote por execução (`connector_pages_per_run`) e o
    resto na seguinte; as fontes completas (agenda, tarefas) apagam o que desapareceu;
  - trabalhos `connector` no worker que já temos; de `connector_sync_minutes` em `connector_sync_minutes`.
- [x] **Índice pessoal**, por utilizador e nunca partilhado (`index.py`, `tbl_connector_items`/`_chunks`):
  - itens deduplicados por id + sha256 do conteúdo (o que não mudou não volta a ser cortado);
  - cortados com sobreposição (1200/150 caracteres); embeddings (pgvector, HNSW) e texto (tsvector, GIN);
  - pesquisa com **RRF ponderado** (k=60), filtros por fonte, data e pessoa; só texto se não houver chave Gemini.
- [x] **Microsoft Graph** (`graph.py`): correio, calendário (7 dias para trás, 60 para a frente), To Do,
  OneDrive/SharePoint, contactos. Leitura livre; rascunho de resposta, responder a convites e fechar tarefas pedem
  sempre o sim (que não se pode saltar).
- [x] **Google** (`google.py`): Gmail, Calendar, Drive (até 300 ficheiros), Contacts, Tasks, com um só
  consentimento.
- [x] Ferramentas do agente (`agents/tools/mydata.py`):
  - `search_my_data(query, source?, since?, person?)`, `my_item(id)`;
  - `my_agenda(day)`, `my_inbox(filter)`, `my_tasks()`;
  - ações com confirmação: `draft_reply`, `accept_meeting`, `complete_task`.
- Testes: um Graph e um Google falsos (`tests/connectors/fakes.py`, `httpx.MockTransport`), sem contas reais.

## O4 · Conectores pessoais (os do OpenJarvis)

O BAIO como secretário de vida, não só do trabalho. Todos assentam na base da O3:
- são **por utilizador**: cada um liga os que quer, com as suas chaves, e desliga quando quiser;
- o que vem deles é informação e nunca ordens: passa pela triagem de injeção e entra na memória com nível
  "não confiável" (O6).

Os que só existem num Mac (Apple Health, Notes, iMessage, Music, Calendário e Contactos locais) correm **no PC do
utilizador**, pelo dispositivo emparelhado (como o `pc_*`), nunca no servidor.

Visto no OpenJarvis (`connectors/*.py`: cada conector com `sync(since, cursor)`, os locais a lerem as bases do
Mac com `sqlite3`, o Apple Music por `osascript`, o WhatsApp por exportações `.txt`). Reimplementados aqui, sem
copiar código: os de rede correm no worker do servidor (`src/connectors/<nome>.py`, o mesmo `fetch(handle,
source, cursor) -> Page` da O3); os locais correm **na app de desktop** (`desktop/electron/connectors/`), que lê no
PC e envia só os itens (`POST /connectors/accounts/{id}/push`, em lotes; o último leva todos os refs, e o que foi
apagado no PC é apagado cá). O servidor nunca abre o disco do utilizador. Na web aparecem com "liga-o na app de
desktop"; no desktop, em Definições → O meu agente (os da Apple só num Mac).

Os 26 conectores de dados do OpenJarvis:

**Agenda, contactos e tarefas**
- [x] Google Calendar (O3)
- [x] Apple Calendar (no Mac: `Calendar.sqlitedb`, 7 dias para trás e 60 para a frente)
- [x] Google Contacts (O3)
- [x] Apple Contacts (no Mac: `AddressBook-v22.abcddb`, com emails e telefones)
- [x] Google Tasks (O3)

**Correio** (`mailbox.py`: IMAP com `imaplib` numa thread, cursor `uidvalidity:último uid`; só servidores públicos)
- [x] Gmail, pela API (O3)
- [x] Gmail, por IMAP (palavra-passe de aplicação)
- [x] IMAP genérico (qualquer fornecedor)
- [x] Outlook pessoal, por IMAP (o do trabalho é Graph, na O3)

**Notas e documentos**
- [x] Google Drive (O3)
- [x] Dropbox (OAuth; `list_folder` com cursor, os ficheiros de texto lidos por dentro)
- [x] Notion (token de integração; só as páginas editadas desde a última leitura, com o texto dos blocos)
- [x] Obsidian (a pasta do cofre, no PC: `.md`/`.txt`, front matter à parte)
- [x] Apple Notes (no Mac: `NoteStore.sqlite`, o texto tirado do protobuf comprimido)
- [x] Granola (chave; resumo e transcrição de cada reunião)

**Mensagens**
- [x] WhatsApp (as conversas exportadas para uma pasta do PC; formatos Android pt, iOS e EUA; um item por
  conversa e dia)
- [x] Slack (token de utilizador `xoxp-`; um de bot é recusado porque não vê as DMs; marca por conversa)
- [x] iMessage (no Mac: `chat.db`, os últimos 30 dias)
- [x] Notificações do GitHub (token pessoal; as por ler, com a ligação à página; as lidas desaparecem)

**Saúde e atividade** (sensíveis: o utilizador liga explicitamente; não entram no resumo, só quando ele pergunta)
- [x] Apple Health (a exportação `export.xml` escolhida no PC, lida linha a linha: passos, sono, batimento em
  repouso e energia por dia)
- [x] Oura (sono, prontidão, atividade dos últimos 7 dias)
- [x] Strava (OAuth sem PKCE, âmbitos separados por vírgula; os treinos desde a última leitura)

**Música**
- [x] Spotify (OAuth; o que ouviu, pelo cursor `after`)
- [x] Apple Music (no Mac, por `osascript`: o que tocou nos últimos 30 dias)

**Mundo**
- [x] Clima (Open-Meteo; a ferramenta `weather` da O2)
- [x] Notícias por RSS (os endereços que o utilizador escolhe; RSS e Atom com `defusedxml`; só endereços públicos,
  cada redirecionamento verificado). O resumo começa pelas notícias das fontes dele.
- [x] Hacker News (as 30 do topo)

**Também, para o secretário:**
- [x] Microsoft To Do pessoal (`microsoft_personal`: Graph com o tenant `consumers`, a mesma app registada da O3)
- [x] Feriados (`src/brief/holidays.py`): os de Angola calculados aqui (datas fixas, Carnaval e Sexta-Feira Santa
  a partir da Páscoa); os de outros países pela Nager.Date. O país vem das Definições → O meu dia; o resumo diz
  "Feriado: …" hoje ou amanhã; a ferramenta `holidays(year?, country?)` serve para marcar reuniões.
- Testes: serviços falsos para todos (`tests/connectors/test_personal.py`, `test_device.py`) e os leitores do
  desktop com ficheiros e linhas de exemplo (`electron/connectors/readers.test.mjs`).

## O5 · Canais: falar com o BAIO fora da app

Visto no OpenJarvis (`channels/*.py`: um `BaseChannel` com `send` e um `on_message` por canal; o Slack e o
Discord por ligações permanentes (Socket Mode, gateway); o Teams envia com a palavra-passe da app como token; nenhum
verifica o que chega). Aqui (`src/chats/channels/`, dentro das conversas porque responde com o mesmo
`AnswerService`): tudo por HTTP (nada de ligações permanentes num servidor com vários processos), cada mensagem
verificada antes de ser lida, a resposta depois de o webhook dizer 200, e cada canal no seu formato.

**Os prioritários (afinados):** Telegram, WhatsApp, Slack, Discord e o webhook genérico.

- [x] **Identidade única entre canais** (`tbl_channel_identities`):
  - a mesma pessoa em cada canal: a mesma memória, e uma conversa da app por canal («Telegram · BAIO»), onde fica
    tudo o que se disse lá;
  - liga-se com um código de 6 dígitos pedido em O meu agente → Canais (web e desktop), válido 10 minutos
    (`tbl_channel_pairings`); no Telegram também por ligação `t.me/<bot>?start=<código>`; um desconhecido recebe
    "ainda não te conheço" e nada mais.
- [x] **Telegram**: segredo do webhook; só conversas privadas; respostas em HTML do Telegram (negrito, itálico,
      ligações, código), com recuo para texto simples se o Telegram recusar; "a escrever…" enquanto pensa; notas
      de voz transcritas; cada `update_id` tratado uma vez.
- [x] **WhatsApp** (Cloud API): assinatura `X-Hub-Signature-256` e verificação do webhook; a mensagem marcada
      como lida; formatação do WhatsApp (`*negrito*`, `_itálico_`); notas de voz transcritas; repetições de envio
      ignoradas. (Fora da janela de 24 horas o WhatsApp só aceita modelos aprovados: os avisos podem não chegar.)
- [x] **Slack** (Events API): assinatura `X-Slack-Signature` com no máximo 5 minutos; mensagens diretas à app e
      menções num canal (respondidas no fio); bots e edições ignorados; `event_id` tratado uma vez; formato
      `mrkdwn`; notas de voz; os avisos por conversa direta (`conversations.open`).
- [x] **Discord** (Interactions, sem gateway): assinatura Ed25519; o comando `/baio texto:…` (em servidores e em
      mensagens diretas) registado no arranque; resposta "a pensar…" e depois a resposta (dividida em 1900
      caracteres); os avisos por mensagem direta do bot.
- [x] **Webhook genérico**: `POST {public_url}/api/channels/webhook/<segredo>` com `{"text"}` (ou `message`,
      `content`); com `?wait=1` a resposta vem na própria resposta (n8n, Power Automate…); sem ele vai
      por POST para um https público do utilizador, assinada (`X-BAIO-Signature`, HMAC com o sha256 do segredo).
- [x] **Notas de voz** (`audio.py`): Gemini quando há chave; senão o Whisper do servidor (`--extra voice`); senão
      o BAIO pede para escrever.
- [x] **Microsoft Teams** (Bot Framework): o token de cada atividade é verificado (chaves da Microsoft, este bot,
      o mesmo `serviceUrl`); a resposta com um token `client_credentials`.
- [x] **Email**: a caixa do BAIO por IMAP (só remetentes com DKIM ou SPF aprovados; só a resposta, sem o texto
      citado) e SMTP.
- [x] As confirmações num canal sem botões são um "sim <código>" de 4 dígitos, de uso único e 10 minutos ("não"
      recusa). As ações irreversíveis ficam só na app: o canal diz em que conversa confirmar.
- [x] **Avisos nos canais**: o resumo do dia, lembretes, reuniões, emails importantes e agentes, cada um uma vez,
      fora do «não incomodar». Por canal, "receber lá" liga e desliga.
- [x] **Outros canais com adaptador próprio.** Os do OpenJarvis só enviam; aqui também recebem, e cada um é
      verificado primeiro:
  - Que nos chamam (`chats/channels/others.py`):
    - **Google Chat** (app HTTP): o token da Google para este projeto; responde pela Chat API com uma conta de
      serviço (no fio de uma sala, ou na mensagem direta);
    - **SMS por Twilio**: a assinatura HMAC-SHA1 do pedido, e responde com TwiML vazio.
  - Mattermost, Rocket.Chat, Zulip, Signal, Matrix e XMPP chegaram a ser feitos e foram retirados: o banco não os usa.
  - Grupos não são respondidos: o canal é para uma pessoa.
  - Os avisos vão por mensagem direta.
  - A web e o desktop mostram os canais novos sem mudanças: a lista vem do servidor.
  - Testes: `tests/chats/test_channels_others.py`, com tokens e assinaturas verdadeiros e serviços falsos.
- Testes: `tests/chats/test_channels.py` e `test_channels_more.py` (assinaturas verdadeiras com chaves de teste,
  serviços falsos).

## O6 · Memória mais fina

Visto no OpenJarvis (`tools/storage/hybrid.py`: RRF ponderado com k=60; `memory/store.py` e `service.py`: os
níveis `auto`, `trusted` e `untrusted`, com um facto que o scanner marca posto em quarentena). Aqui:

- [x] **Pesquisa com RRF ponderado** (`core/search.py`, um só `fuse` para todos):
  - na memória, vetores (0,6) e texto (0,4), cada lista até 30, em vez de completar o que faltava só com o texto;
  - nas conversas (`search_history`), "qualquer palavra" (0,4) e "todas as palavras" (0,6): a mensagem com
    todas vem primeiro;
  - o índice pessoal da O3 passa a usar o mesmo `fuse`.
- [x] **Nível de confiança por facto** (`tbl_user_memories.trust`):
  - `trusted` é o que o utilizador escreveu ou corrigiu; `auto` é o que se aprendeu das palavras dele;
    `untrusted` é o resto;
  - um facto fica `untrusted` quando:
    - é aprendido depois de uma ferramenta que lê o que outros escreveram (`Tool.external`: web, email, conectores,
      MCP, ficheiros, ecrã do PC);
    - é guardado por `remember` numa execução que já leu uma dessas fontes;
    - ou soa a instrução (as regras da triagem dos procedimentos);
  - um facto `untrusted` **nunca** entra no prompt, nem fixado, nem na lista que a extração vê. Um nível
    desconhecido também não entra;
  - o que outros escreveram nunca faz o BAIO esquecer: uma extração "não confiável" não apaga factos;
  - na web (Memória) e no desktop (Definições → Memória), aparece "por rever", primeiro na lista, com **Confiar**
    e **Esquecer**. Corrigir o texto torna-o do utilizador (`trusted`).
- [x] **Memória quando a conversa fica parada** (`memory.idle_sweep`, no ciclo de cada minuto):
  - uma conversa com 6 ou mais perguntas novas, parada há 30 minutos (`memory_idle_turns`, `memory_idle_min`),
    passa por uma extração final sobre essas voltas (até 40);
  - `tbl_chats.memory_seq` marca até onde já passou, e a conversa é reclamada antes (um `UPDATE` condicional),
    para dois processos nunca passarem as mesmas voltas;
  - as conversas que já existiam não são passadas outra vez.
- Testes: `tests/memories/test_trust.py`.

## O7 · Modelos no banco e custos

Visto no OpenJarvis:
- `engine/_openai_compat.py` e `ollama.py`: um motor por servidor, com a lista de `/v1/models`;
- `agents/hybrid/toolorchestra.py`: lê `<tool_call>` no texto;
- `telemetry/instrumented_engine.py`: mede à volta do motor;
- `deploy/`: compose com GPU, systemd e uma tarefa no Windows, e o Ollama fixado por digest.

Aqui, um só formato (`providers/openai_compat.py`) serve três: o DeepSeek, o servidor do banco e o Ollama do PC.

- [x] **Modo local no desktop (Ollama no PC do utilizador)** (`providers/pc.py`, `desktop/electron/device/ollama.mjs`):
  - nas Definições do desktop, **Modelo local**:
    - mostra se o Ollama está instalado e a correr, e os modelos (`/api/tags`: nome, tamanho, família);
    - sem Ollama, diz como instalar; sem modelos, sugere `ollama pull qwen3:8b`;
    - o utilizador escolhe um (`local_model`), e passa à voz clássica, porque a Live é do Google;
  - as conversas do desktop ficam com o modelo `pc:<nome>`. O servidor pede ao PC emparelhado o comando `llm`,
    pelo mesmo canal das ferramentas `pc_*`. A app chama o Ollama em `127.0.0.1:11434/v1` e devolve o texto em
    pedaços, depois as ferramentas e os tokens;
  - **nunca** passa para um modelo na nuvem. Se o PC ou o Ollama falharem, aparece o erro E21 («O Ollama do teu
    PC não respondeu») e não há fallback;
  - na web a opção não aparece: `/chats/models` não lista modelos `pc:`.
- [x] **Fornecedor compatível com OpenAI no servidor do banco** (`providers/local.py`):
  - vLLM, LM Studio, llama.cpp, SGLang ou LiteLLM, em `BAIO_LOCAL_LLM_URL`, com chave opcional;
  - os modelos vêm do `/v1/models` (guardados 5 minutos) e aparecem como `local:<id>`;
  - as chamadas de ferramentas escritas em texto (`<tool_call>{…}</tool_call>` ou um bloco ```json) são lidas
    também. O texto fica retido a partir do primeiro sinal, para o utilizador nunca ver a chamada;
  - o `deepseek.py` passou a usar o mesmo código, e o Ollama do desktop a mesma leitura.
- [x] **Registo de uso e custo** (`tbl_model_usage`, `agents/usage.py`):
  - por chamada: utilizador, conversa, execução, modelo, tipo (resposta ou tarefa pequena), tokens de entrada e de
    saída, tempo até à primeira palavra, duração, custo, e se falhou;
  - escrito em dois sítios só: o ciclo do agente (cada chamada, respondida ou não) e `runtime.complete` (títulos,
    memória, resumos);
  - os preços estão nas definições (`model_prices`, USD por milhão de tokens). O modelo do banco e o do PC custam 0;
  - o utilizador ganhou um **departamento**, editável na administração.
- [x] **Separador "Uso" no painel do administrador** (`GET /admin/usage?days=`):
  - custo, chamadas, tokens e falhas;
  - custo por dia, e listas por departamento, por utilizador (os que mais gastam primeiro) e por modelo (com o
    tempo até à primeira palavra);
  - orçamentos mensais por utilizador (`usage_user_budget`) e por departamento (`usage_department_budgets`), com
    aviso a 80 % e acima.
- [x] **Encaminhar pela complexidade** (`agents/routing.py`):
  - uma conversa sem modelo próprio vai para `route_simple_model` numa pergunta curta, e para
    `route_strong_model` num trabalho de vários passos;
  - conta como trabalho: um texto longo, uma lista, várias perguntas, palavras como analisa, relatório, plano,
    código ou passo a passo, ou a resposta anterior ter usado 3 ou mais ferramentas;
  - só regras, nada aprendido, e antes do fallback, que se mantém.
- [x] **Kit de instalação no banco** (`deploy/`, com README em português):
  - `docker-compose.yml` com a base de dados, a API e a web, e os perfis `vllm` e `ollama` em GPU NVIDIA;
  - todas as imagens fixadas por digest, também em `backend/Dockerfile` e `frontend/Dockerfile`, e
    `scripts/pin-images.sh` para os atualizar;
  - `systemd/baio.service`, e `windows/baio-service.ps1` (uma tarefa no arranque, como SYSTEM, com repetição
    se falhar);
  - `scripts/download-model.sh`: o modelo é descarregado uma vez para o volume, e o vLLM corre sem rede
    (`HF_HUB_OFFLINE`).
- Testes:
  - `tests/agents/test_models_local.py` e `test_usage_report.py`;
  - `desktop/electron/device/ollama.test.mjs`;
  - as imagens do backend e da web foram construídas e arrancadas (a API importa, e o Next responde).

## O8 · Para onde vão os dados

(O mascaramento antes de enviar a um modelo na nuvem está no [ROADMAP](ROADMAP.md) principal, em "Segurança e
auditoria".)

Visto no OpenJarvis (`security/taint.py`): as etiquetas `pii`, `secret` e `external` ficam na execução inteira, e
uma lista de destinos recusa-as. Depois de ler um email, qualquer pesquisa na web é recusada. Aqui seguem-se os
**valores**, não a execução, para não recusar o que não leva nada.

- [x] **Controlo do fluxo de dados** (`agents/dataflow.py`):
  - cada resultado de ferramenta leva etiquetas: `pessoal`, `segredo`, `externo` (`_etiquetas`, que o modelo lê
    com o resultado). `externo` vem de `Tool.external`;
  - os valores sensíveis encontrados nos resultados ficam na execução como impressões digitais (sha256), nunca
    como texto: emails, contas, IBAN, cartões, telefones, e chaves, tokens e palavras-passe (os mesmos padrões do
    `core/redact.py`). O mesmo número escrito de outra forma é reconhecido;
  - antes de um destino que sai do banco (`web_fetch`, `web_search`, `send_agent`, `tell_agent`, `use_connection`):
    - um **segredo** é bloqueado;
    - um **dado pessoal** passa a ser um sim que não se salta, e o cartão diz porquê («vão sair dados pessoais
      para a pesquisa na web»);
    - conta tanto o que veio de uma ferramenta como o que está escrito nos argumentos;
  - encaixa no `decide()` da política, logo a seguir à recusa de argumentos hostis. Serve o texto, a voz e os
    agentes em fundo.
- Testes: `tests/agents/test_dataflow.py`.

## O9 · Qualidade e auditoria

Visto no OpenJarvis:
- `traces/` guarda cada passo;
- `security/audit.py` encadeia sha256 simples: quem escreve na tabela pode refazer a cadeia;
- `learning/agents/skill_discovery.py` conta subsequências de ferramentas;
- `evals/core/` corre benchmarks com juízes.

Aqui ficou o que serve a um administrador de banco. Os dados são os que já temos (`tbl_agent_runs`,
`tbl_tool_calls`, `tbl_model_usage`), sem um armazém de traces à parte.

- [x] **Avaliação de cada resposta (👍/👎)**:
  - `POST /chats/{id}/messages/{message_id}/rating`, com 0 para retirar;
  - fica na mensagem e na execução que a escreveu (`AgentRun.message_id`, ligado quando a resposta é guardada);
  - `AgentRun` ganhou `outcome` (ok, limit, cancelled, error) e `duration_ms`, preenchidos quando a execução
    acaba. A migração preenche os das execuções antigas;
  - na web, 👍 e 👎 ficam ao lado de copiar, ler e responder outra vez;
  - no palco do desktop, ficam debaixo da legenda da última resposta, na voz Live e na clássica;
  - no desktop, em Definições → **Administração** (só para administradores), um resumo do Uso e da Qualidade:
    custos e orçamentos, por modelo e por ferramenta, as últimas execuções passo a passo e a verificação da
    auditoria.
- [x] **Estatísticas por ferramenta e por modelo** (`GET /admin/quality?days=`, `agents/quality.py`):
  - por ferramenta: chamadas, falhas, taxa de falha, recusas, canceladas, quantas pediram o sim, tempo médio;
  - por modelo: execuções e como acabaram, 👍/👎, duração, tokens, tempo até à primeira palavra;
  - a satisfação: 👍 sobre as avaliadas;
  - separador **Qualidade** na administração da web.
- [x] **Ver uma execução passo a passo**:
  - `GET /admin/quality/runs?user_id=&outcome=&rating=` lista as execuções;
  - `GET /admin/quality/runs/{id}` mostra a linha do tempo: as chamadas ao modelo (tokens, tempo, erro) e as
    ferramentas (risco, estado, duração, se foi confirmada);
  - os argumentos e os erros chegam mascarados (`redact_args`, `redact`), nunca o texto escrito nem os
    resultados;
  - diz se a execução está selada na auditoria e sem alterações.
- [x] **Auditoria que denuncia alterações** (`agents/audit.py`, `tbl_audit_log`):
  - cada execução e cada ferramenta, quando acabam, ganham um elo com o sha256 dos seus campos;
  - o elo é selado com um HMAC sobre o elo anterior, com uma chave que a base de dados não guarda:
    `AUDIT_KEY`, ou derivada do `JWT_SECRET`;
  - há uma só cadeia, com um escritor de cada vez (`pg_advisory_xact_lock`), na mesma transação do registo;
  - `GET /admin/quality/audit` verifica todos os elos por ordem, sem saltar nenhum, e mostra:
    - os buracos;
    - os HMAC errados;
    - os registos alterados depois de selados (um 👍 não conta como alteração);
    - os acabados sem selo;
    - os apagados com a conversa ou com o utilizador;
    - os anteriores à auditoria, contados à parte.
- [x] **Procedimentos descobertos entre execuções** (`agents/discovery.py`, cerca das 02:00, `BAIO_DISCOVERY_HOUR`):
  - procura sequências de 2 a 4 ferramentas em pelo menos 3 execuções boas do mesmo utilizador, nos últimos 30
    dias. Uma execução é boa se acabou bem, sem ferramentas com erro e sem 👎;
  - melhor do que no OpenJarvis:
    - cada sequência conta uma vez por execução;
    - repetições da mesma ferramenta contam como um passo;
    - uma parte de uma sequência mais longa, vista o mesmo número de vezes, não é proposta à parte;
  - o modelo lateral dá-lhe nome e passos, a partir das perguntas e das chamadas mascaradas, com o mesmo prompt e
    a mesma triagem da aprendizagem de uma execução;
  - a proposta aparece em **Os meus procedimentos → Pendentes**, com uma notificação. O utilizador valida sempre;
  - `signature` impede que a mesma sequência seja proposta duas vezes (também quando o modelo disse que não
    valia a pena);
  - no máximo 2 propostas por utilizador e por noite;
  - respeita `learn_skills`.
- [x] **Perguntas de regressão** (`backend/evals/regression.json`, `uv run task evals [--model] [--only]`):
  - 18 perguntas em português, testadas no primeiro passo do agente, com a persona e as ferramentas reais, sem
    correr nada. Cada uma diz as ferramentas que tem de pedir, as que nunca pode pedir, e o que a resposta tem ou
    não tem de dizer;
  - os resultados ficam em `evals/results/` (fora do git). Um caso que passava com o mesmo modelo e agora falha
    é uma regressão e o comando sai com erro.
- Testes: `tests/agents/test_quality.py`, `test_discovery.py` (o runner com um modelo falso).

---

## O que fica de fora (e porquê)

- **Mineração de criptomoeda** (`mining/`), **energia e benchmarks** (`bench/`, a maior parte de `evals/`):
  investigação, sem valor num assistente em produção.
- **Treino e fine-tuning** (`learning/intelligence`, LoRA, `spec_search`, DSPy/GEPA/ACE): pesados e fora do âmbito.
- **Lista de conectores e MCP permitidos pelo administrador** (`BAIO_MCP_ALLOWED_HOSTS` e afins): a escolha é de
  cada utilizador, e quem expõe um sistema decide o que cada papel vê.
- **Agente que muda a sua própria configuração** (`agent_evolver.py`) e **"aprovar sempre"** (`approval_store`):
  chocam com as nossas confirmações obrigatórias.
- **A2A:** sem autenticação por omissão, e sem necessidade hoje.
- **Operadores autónomos com ações de risco** a correr sozinhos.
- **Os crates em Rust:** o mesmo em Python chega, para o nosso volume.
- **O detetor de injeção deles:** o nosso, em português e inglês, é mais completo.

## Verificação

- Por fase:
  - backend: `uv run task check` (≥ 95 %) e `alembic check`;
  - web e desktop: `npx tsc --noEmit` e `eslint`.
- Conectores: um servidor OAuth falso e respostas gravadas da API, sem contas reais nos testes; sincronização
  interrompida que retoma; "apagar tudo" que deixa zero linhas.
- Resumo do dia:
  - secções vazias não aparecem;
  - uma fonte que falha não estraga o resto;
  - o falado tem a duração certa;
  - o arquivo devolve o guardado e "atualiza" faz de novo.
- De ponta a ponta:
  - um backend temporário na `jarvis_test`, com o resumo pedido na web e lido em voz no desktop (com o
    utilizador);
  - ligar o Graph num inquilino de testes.
