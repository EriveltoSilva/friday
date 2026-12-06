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
- [ ] **Desktop com voz** (em parte: o Live pede `daily_brief` e recebe a versão falada pronta; as aprovações
      aparecem no círculo do palco. Falta o cartão no palco enquanto fala):
  - o Jarvis lê o resumo em voz, pelo Live ou pela voz local;
  - o utilizador interrompe, salta secções ("passa à frente") e pede detalhe ("fala-me desse email da Ana");
  - o cartão do resumo fica no palco enquanto fala;
  - também por palavra de ativação ("Olá BAIO, o meu dia").
- [x] **Web: página "O meu dia"** (`/hoje`; o rascunho de resposta a um email e marcar uma tarefa chegam com a
      O3):
  - as secções em cartões, cada item com a sua ação: abrir a reunião, rascunho de resposta ao email (com
    confirmação), marcar tarefa como feita, ver o agente que correu;
  - um botão "Ouvir o resumo";
  - também abre como resposta na conversa quando o utilizador pede.
- [ ] **Fim do dia** (opcional): o que ficou feito, o que passa para amanhã, a primeira coisa de amanhã.
- [ ] **Avisos durante o dia**, só em momentos calmos e respeitando o "não incomodar":
  - "reunião daqui a 10 minutos";
  - "chegou um email importante da Ana";
  - "o agente terminou".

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
- [ ] Modelos prontos como procedimentos: **preparar reunião** (quem vem, o último email com eles, os documentos) e
      **triagem do email** (responder / delegar / arquivar).

**Por fases:**
1. ✅ **Primeiro com as fontes que já temos:** notificações, agentes, trabalhos agendados, clima, notícias (web).
2. **Depois:** agenda, email e tarefas, com os conectores da O3.
3. **Por fim:** mensagens e saúde, com a O4.

## O3 · Conectores do trabalho (Microsoft 365 e Google)

- [ ] **O BAIO de cada um: o utilizador configura, o agente só usa** (web e desktop):
  - uma página "O meu agente" onde cada um liga **conectores, servidores MCP e procedimentos**, e monta-o tão
    simples ou tão completo quanto quiser;
  - quando um conector precisa de uma chave de API ou de um login, a interface pede-a (OAuth com o botão "Ligar", ou
    um campo para a chave, selada no servidor e nunca mostrada de novo);
  - cada conector, servidor MCP e procedimento tem um **interruptor ligado/desligado**;
  - **o que está desligado não chega ao agente**: não entra na lista de ferramentas nem no índice de procedimentos.
    O agente não sabe que existe, embora continue na interface. Hoje uma ligação desligada ainda aparece e dá o
    erro "está desligada"; isso acaba;
  - **o agente não tem nenhuma ferramenta para ligar, desligar, acrescentar ou remover** conectores, MCP ou
    procedimentos: só o utilizador, na interface. Saem do agente `add_connection` e `remove_connection` (hoje
    existem);
  - não há lista de conectores permitidos pelo administrador: a escolha é do utilizador.
- [ ] **Base comum dos conectores** (`src/connectors/`):
  - `tbl_connector_accounts`: utilizador, conector, credenciais seladas (tokens OAuth ou chave), âmbitos (scopes),
    ligado/desligado;
  - renovação automática dos tokens;
  - "apagar tudo" remove a conta e o índice.
- [ ] **Sincronização com marcador de progresso:**
  - `tbl_connector_sync`: cursor (por exemplo, o delta token do Graph), última sincronização, último erro, itens;
  - lotes que retomam onde ficaram;
  - corre no worker que já temos (`FOR UPDATE SKIP LOCKED`), nunca em threads.
- [ ] **Índice pessoal**, por utilizador e nunca partilhado:
  - os itens são deduplicados por id + sha256 do conteúdo;
  - cortados por tipo de documento, com sobreposição;
  - com embeddings (pgvector) e texto (tsvector);
  - pesquisa com **RRF ponderado**, filtros por fonte, data e pessoas, e "o que vem aí" para a agenda.
- [ ] **Microsoft Graph**, a prioridade num banco (o "Outlook" do OpenJarvis é IMAP e não serve):
  - Outlook (correio), Calendário, To Do, OneDrive/SharePoint, contactos;
  - leitura livre; enviar, aceitar convites, criar ou apagar pede sempre o sim do utilizador.
- [ ] **Google:** Gmail, Calendar, Drive, Contacts, Tasks, com um só consentimento para os cinco.
- [ ] Ferramentas do agente:
  - `search_my_data(query, source?, since?)`;
  - `my_agenda(day)`, `my_inbox(filter)`, `my_tasks()`;
  - ações com confirmação: `draft_reply`, `accept_meeting`, `complete_task`.

## O4 · Conectores pessoais (os do OpenJarvis)

O BAIO como secretário de vida, não só do trabalho. Todos assentam na base da O3:
- são **por utilizador**: cada um liga os que quer, com as suas chaves, e desliga quando quiser;
- o que vem deles é informação e nunca ordens: passa pela triagem de injeção e entra na memória com nível
  "não confiável" (O6).

Os que só existem num Mac (Apple Health, Notes, iMessage, Music, Calendário e Contactos locais) correm **no PC do
utilizador**, pelo dispositivo emparelhado (como o `pc_*`), nunca no servidor.

Os 26 conectores de dados do OpenJarvis:

**Agenda, contactos e tarefas**
- [ ] Google Calendar (O3)
- [ ] Apple Calendar (no Mac)
- [ ] Google Contacts (O3)
- [ ] Apple Contacts (no Mac)
- [ ] Google Tasks (O3)

**Correio**
- [ ] Gmail, pela API (O3)
- [ ] Gmail, por IMAP
- [ ] IMAP genérico (qualquer fornecedor)
- [ ] Outlook pessoal, por IMAP (o do trabalho é Graph, na O3)

**Notas e documentos**
- [ ] Google Drive (O3)
- [ ] Dropbox
- [ ] Notion
- [ ] Obsidian (pasta local ou cofre sincronizado)
- [ ] Apple Notes (no Mac)
- [ ] Granola (notas de reuniões)

**Mensagens**
- [ ] WhatsApp
- [ ] Slack
- [ ] iMessage (no Mac)
- [ ] Notificações do GitHub

**Saúde e atividade** (sensíveis: o utilizador liga explicitamente e escolhe o que entra no resumo)
- [ ] Apple Health (no Mac/iPhone, por exportação)
- [ ] Oura (sono, prontidão)
- [ ] Strava (treinos)

**Música**
- [ ] Spotify
- [ ] Apple Music (no Mac)

**Mundo**
- [ ] Clima (Open-Meteo; a ferramenta da O2)
- [ ] Notícias por RSS (fontes escolhidas pelo utilizador)
- [ ] Hacker News

**Também, para o secretário:**
- [ ] Microsoft To Do pessoal, pela conta Microsoft pessoal (Graph)
- [ ] Feriados de Angola e do país do utilizador, para o resumo e para marcar reuniões

## O5 · Canais: falar com o BAIO fora da app

- [ ] **Identidade única entre canais** (`tbl_channel_identities`):
  - o mesmo utilizador no Teams, no Telegram ou no WhatsApp é a mesma pessoa, com a mesma memória e as mesmas
    conversas;
  - liga-se com um código de emparelhamento, como os PCs.
- [ ] **Microsoft Teams** (Bot Framework), a prioridade no banco: falar com o BAIO dentro do Teams e receber lá o
      resumo do dia.
- [ ] **Email**: escrever ao BAIO e receber o resumo por email.
- [ ] **Telegram** e **WhatsApp** (Cloud API) para uso pessoal, ligados por cada utilizador.
- [ ] As confirmações num canal sem botões são um "sim" escrito com código de uso único. As ações irreversíveis
      ficam só na app.
- [ ] Outros canais do OpenJarvis, sem prioridade:
  - Slack, Google Chat, Signal, SMS (Twilio), Discord, Matrix, Mattermost;
  - Rocket.Chat, Zulip, XMPP, Webhook genérico.

## O6 · Memória mais fina

- [ ] **Pesquisa com RRF ponderado** (vetores + texto, k=60), em vez de completar os lugares vazios só com a
      pesquisa por texto. Depois, o mesmo nas conversas e no índice da O3.
- [ ] **Nível de confiança por facto:**
  - um facto que a triagem marca, ou que veio de um email ou de um conector, fica "não confiável" e **nunca** entra
    no prompt;
  - um nível desconhecido também não entra;
  - o utilizador pode rever e promover um facto.
- [ ] **Memória quando a conversa fica parada:** uma conversa com 6 ou mais voltas, parada há um tempo, passa por
      uma extração final que apanha o que as extrações de cada resposta deixaram escapar.

## O7 · Modelos no banco e custos

- [ ] **Modo local no desktop (Ollama no PC do utilizador)**, só na app de desktop, nunca na web:
  - a app verifica se o PC tem o Ollama (`http://127.0.0.1:11434`): instalado ou não, a correr ou não, e que
    modelos tem (`/api/tags`: nome, tamanho, família);
  - nas Definições do desktop, o utilizador vê a lista e **escolhe o modelo** que quer. Sem Ollama, a interface
    diz como instalar; sem modelos, sugere um (`ollama pull …`);
  - o pedido ao modelo vai pelo PC emparelhado, como as ferramentas `pc_*`: o servidor pede, a app chama o Ollama
    local e devolve o texto em streaming. O modelo corre no PC e a conversa não sai dele para nenhuma nuvem;
  - com o modo local escolhido, o fallback nunca passa para um modelo na nuvem. Se o Ollama parar, diz-se
    claramente;
  - na web, a opção não aparece.
- [ ] **Fornecedor compatível com OpenAI no servidor do banco** (vLLM, LM Studio, llama.cpp, SGLang, LiteLLM), com
      endereço configurável:
  - os modelos vêm do `/v1/models` dele;
  - as chamadas de ferramentas são lidas também quando vêm em texto;
  - o `deepseek.py` já fala este formato. A mesma leitura serve ao Ollama do desktop.
- [ ] **Registo de uso e custo** (`tbl_model_usage`):
  - por chamada: utilizador, conversa, execução, modelo, tokens de entrada e de saída, tempo até à primeira
    palavra, duração, custo;
  - é escrito num só sítio, à volta do fornecedor, para nenhum se esquecer;
  - a tabela de preços está nas definições.
- [ ] **Separador "Uso" no painel do administrador:** por utilizador, modelo, dia e departamento, os que mais
      gastam, e orçamentos com aviso.
- [ ] **Encaminhar pela complexidade:** conversa simples num modelo barato, trabalho de vários passos num forte,
      antes do fallback que já existe. Só regras simples, nada aprendido.
- [ ] **Kit de instalação no banco:**
  - compose com vLLM/Ollama opcional em GPU NVIDIA;
  - imagens fixadas por digest;
  - serviço systemd e serviço Windows;
  - um script para descarregar o modelo.

## O8 · Para onde vão os dados

(O mascaramento antes de enviar a um modelo na nuvem está no [ROADMAP](ROADMAP.md) principal, em "Segurança e
auditoria".)

- [ ] **Controlo do fluxo de dados:**
  - os resultados de ferramentas levam etiquetas: dados pessoais, segredo, externo;
  - um dado pessoal ou segredo a caminho do `web_fetch`, do `web_search`, de outro agente ou de uma escrita por MCP
    passa a ser um sim que não se salta, ou é bloqueado;
  - encaixa no `decide()` da política.

## O9 · Qualidade e auditoria

- [ ] **Avaliação de cada resposta (👍/👎)** e, em `AgentRun`, colunas de resultado, avaliação e duração. É a base
      das estatísticas.
- [ ] **Estatísticas por ferramenta e por modelo** para o administrador (taxa de erro, duração média, recusas),
      feitas a partir de `tbl_tool_calls`: mostram que conector está a falhar.
- [ ] **Ver uma execução passo a passo** (administrador e suporte): modelo, tokens, ferramenta, duração e
      resultado, em árvore.
- [ ] **Auditoria que denuncia alterações:**
  - cada registo de execução e de ferramenta leva um HMAC que inclui o do anterior (com chave, ao contrário do
    deles);
  - nenhum registo é saltado na verificação;
  - há um endpoint de verificação para a conformidade.
- [ ] **Procedimentos descobertos entre execuções:** um trabalho noturno procura sequências de 2 a 4 ferramentas
      repetidas pelo menos 3 vezes com bom resultado, e propõe-nas pelo cartão que já existe. O utilizador valida
      sempre.
- [ ] Um pequeno conjunto de perguntas de regressão para comparar versões do prompt e dos modelos (a ideia do
      `evals/core/runner.py`, sem os benchmarks).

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
