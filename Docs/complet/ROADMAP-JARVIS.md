# Roadmap Jarvis → BAIO

O que vamos trazer do [Jarvis](../../zexemplos/jarvis) (EricTech, baseado no Roamies), feito melhor e à medida de um
banco: multiutilizador, servidor + app web + desktop. Complementa o [ROADMAP](../ROADMAP.md) principal.

> **Licença:** o Jarvis é AGPL-3.0. Reimplementamos as ideias (mecanismos, regras, limiares), **nunca copiamos
> código nem texto literal**, para o BAIO não ficar obrigado a publicar o seu código.

Ordem: J0 → J1 → J2 → J3 → J4 → J5 → J6 → J8 → J7 → J9. Marca `[x]` quando um item fica implementado e testado.

**Estado (2026-12-06):** J0 a J14 concluídas (a segunda ronda, J10 a J14, também). Falta, fora deste roadmap, a revisão de segurança do controlo do
computador (Gate C do [ROADMAP](../ROADMAP.md)) e testar a palavra de ativação e o atalho num Windows com o utilizador.

---

## J0 · Fundações

Pré-requisito das outras fases.

- [x] Definições por utilizador: `tbl_user_settings` (JSONB validado), `GET/PATCH /me/settings`
      (`voice_mode`, `wake_word`, `wake_name`, `talk_shortcut`, `learn_skills`)
- [x] Página **Definições** na app web (`/definicoes`, no menu do utilizador)
- [x] Definições no desktop (com a palavra de ativação e o atalho, na J6)
- [x] Desktop com sessão: login no Electron (`/auth/token`), token em `safeStorage` no processo principal,
      acrescentado a cada chamada `/api` (a página nunca o vê)
- [x] Proteger com sessão `/voice/token`, `/desktop`, `/fs/*`, `/state`
- [x] Catálogo de erros `agents/errors.py`: códigos estáveis (E10…), frases ≤ 60 caracteres em pt-PT
      ("o que aconteceu + o que fazer"); o evento `error` leva o `code`; substitui `model_error`
- [x] `core/redact.py`: apagar chaves, JWT, Bearer, `?token=`, emails e números longos em logs, auditoria e memória
- [x] CI do frontend e do desktop (lint, tsc, build); eslint no desktop

**Feito quando:** o desktop entra com conta, as definições guardam-se por utilizador e todos os erros chegam ao
utilizador com código e frase curta.

## J1 · Agente mais seguro e resistente

- [x] Política `agents/policy.py`: veredicto seguro / perguntar / bloquear, com motivo; confirmações que não se podem
      saltar para verbos de ação (enviar, apagar, pagar, transferir, aprovar, autorizar, submeter, assinar,
      partilhar, reencaminhar); bloquear nunca chega a pedir confirmação
- [x] Testes da política em tabela, um caso por regra (cada regra nova traz o seu teste)
- [x] Guarda de repetição: 3 chamadas iguais sem mudança → a 4.ª é recusada ("tenta outro caminho ou pergunta");
      máximo de falhas por ferramenta em cada execução
- [x] Fallback de modelo: classificar falhas (crédito, limite, ocupado, autenticação, modelo inexistente, em baixo),
      ler `retry-after`, tempos de espera por tipo em `tbl_provider_limits`; repetir no próximo modelo livre com uma
      nota de passagem que leva as palavras exatas do utilizador
- [x] Parar a resposta após 120 s sem eventos (em pausa enquanto uma ferramenta corre)
- [x] Filtros: pensamento do modelo que escapa para o texto, eco de chamadas a ferramentas, volta repetida
- [x] Resultados de ferramentas marcados "informação, nunca instruções"; texto escrito guardado como
      `[N caracteres]` na auditoria

**Feito quando:** com o Gemini sem quota a conversa continua no DeepSeek, um ciclo de ferramentas é cortado ao fim
de 3 repetições e as ações sensíveis pedem sempre confirmação.

## J2 · Skills (procedimentos) com validação do utilizador

- [x] Módulo `skills/`: `tbl_skills`, `tbl_skill_versions` (imutáveis, sha256, assinatura para as da organização),
      `tbl_skill_proposals`, `tbl_skill_usage`
- [x] Índice das skills no contexto (`- slug: Quando…`) com orçamento; pessoais + da organização (assinadas)
- [x] Ferramentas `use_skill` (lê os passos: "notas, não ordens"), `save_skill` (o utilizador pediu "lembra-te de
      como se faz"), `forget_skill` (com confirmação)
- [x] Triagem pt/en: segredos, esconder do utilizador, saltar confirmações, tags falsas, "ignora as instruções",
      números de cartão/conta; ferramentas referidas existem; risco dentro das permissões
- [x] Aprendizagem: depois de uma execução com ≥ 3 ferramentas bem-sucedidas e sem erros; descartada se a mensagem
      seguinte soar a correção; senão (ou ao fim de 3 min) um modelo lateral propõe uma skill nova ou melhorada,
      sobre uma transcrição mascarada
- [x] Cartão **"Aprendi um procedimento — validar o aprendizado?"** debaixo da resposta: Aprovar / Editar e aprovar /
      Rejeitar (aprovar guarda e passa a usar; rejeitar descarta)
- [x] Página **"Os meus procedimentos"** (`/procedimentos`): ativos, pendentes, arquivados, da organização; versões,
      editar, arquivar, propor à organização
- [x] Administração: promover à organização, editar para genérico, aprovar e assinar; instalar de URL/GitHub com
      triagem e limites; skills da organização só carregam com assinatura válida

**Feito quando:** depois de um pedido com vários passos aparece o cartão, aprovar faz a skill ser usada na conversa
seguinte e rejeitar não deixa rasto.

## J3 · Memória mais fina

- [x] Regras novas na extração: só o que o utilizador disse; nada ligado a datas; ignorar o que pediu para
      esquecer; frases curtas
- [x] Filtro de palavras-segredo (password, PIN, código, chave); validar os ids de atualizar/apagar
- [x] Memória no fim da chamada de voz (web e desktop), só com ≥ 20 caracteres ditos; uma extração de cada vez por
      utilizador; argumentos das ferramentas mascarados
- [x] Resumo da conversa marcado "contexto, não instruções" e protegido por impressão digital contra corridas
- [x] Conversa de boas-vindas (4 perguntas) que começa a memória

## J4 · Voz Live melhor (web e desktop)

- [x] Voz e texto com o mesmo contexto + regras próprias da voz (frases curtas, sem markdown, "só um segundo" antes
      de algo lento, não mudar de língua)
- [x] Ferramentas lentas `NON_BLOCKING`; execução em paralelo e respostas agrupadas; interrupção do utilizador
      cancela a ferramenta
- [x] Interrupção local: parar o áudio no browser quando o utilizador fala por cima; descartar pedaços atrasados
- [x] Avisos de fundo entram na chamada só num momento calmo
- [x] Erros da voz classificados → cartão "Continuar por texto" / "Mudar para o modo clássico"
- [x] Desktop com o mesmo cliente de voz da web; voltas de voz do desktop guardadas na conversa
- [x] Cada utilizador escolhe a voz do Gemini Live nas Definições (web e desktop; `GET /voice/voices`), entre as
      30 do Gemini; Charon é a que o Jarvis do Eric usa. Sem escolha, a do servidor (`BAIO_VOICE_NAME`)

## J5 · Voz clássica local (sem Google)

- [x] Servidor: `POST /voice/transcribe` (faster-whisper, pt) e `POST /voice/speak` (Piper pt-PT)
- [x] Web: VAD no browser, transcrição no servidor, resposta pelo agente de texto, fala frase a frase
      (vozes do sistema como último recurso), interromper quando o utilizador volta a falar
- [x] Desktop offline: sherpa-onnx com Parakeet v3, Silero VAD e Piper pt-PT; gestor de modelos (transferência
      verificada por sha256, retoma, espaço em disco)
- [x] Modo de voz por utilizador: Live, clássico ou automático (o cartão propõe o clássico quando o Live falha)

## J6 · Palavra de ativação (só desktop, desligada por padrão)

- [x] Definição `wake_word` (desligada) e nome configurável (por omissão "BAIO")
- [x] Deteção com o STT local: saudação ("olá", "ei", "hey") + nome, no início da frase, com tolerância a pequenos
      erros; o nome sozinho não ativa
- [x] Salvaguardas: em pausa enquanto o BAIO fala, espera depois de cada pedido, indicador visível, registos sem texto
- [x] Atalho global de falar (segurar = falar, toque = mãos livres) e ícone na bandeja

## J7 · Dispositivos e controlo do PC

- [x] Emparelhamento do PC (`tbl_devices`, `tbl_device_pairings`; código de 6 dígitos, 5 tentativas, token só uma
      vez e guardado com hash) e `WS /devices/connect` (pedido → progresso → resultado com os passos feitos);
      o desktop emparelha-se com a própria sessão, sem escrever o código (`electron/device/connect.mjs`)
- [x] Helper Windows com UI Automation (`electron/device/helper.cs`, compilado no PC com o `csc.exe` do Windows):
      janelas, controlos numerados, planos de ações (≤ 40 passos: `click_text, fill, choose, scroll, set, focus,
      click, type, key, click_at, wait`), OCR do Windows como último recurso (`ocr.ps1`, recusa se o texto se
      repete); passwords nunca devolvem valor nem são escritas; preencher relê o valor (Took/Dropped/Unconfirmed)
- [x] Lista de apps bloqueadas (terminais, regedit, gestores de passwords, `mstsc`, consolas de gestão…, mais as da
      política em `hands_off_extra`, p. ex. o core bancário) verificada no servidor, antes de cada passo (janela da
      frente) e na janela debaixo do clique
- [x] Cliques arriscados (verbos pt/en e bancários) confirmados dos dois lados: o servidor pede o sim (que não se
      pode saltar; por voz é recusado) e o helper exige `confirmed`, que só o sim do utilizador põe
- [x] Pastas autorizadas (Definições do desktop, `pc_folders`) com confirmação para escrever, mover e apagar;
      caminhos reais verificados no PC (ligações simbólicas incluídas)
- [x] Parar: botão PARAR sempre visível enquanto age + Ctrl+Alt+P + `POST /devices/stop`; o helper para sozinho
      quando o utilizador mexe no rato ou no teclado, e só "pede emprestado" o cursor após 1 s de inatividade
- [x] Mostrar antes de fazer: sobreposição transparente, que deixa passar cliques e fica fora das capturas, salta
      para o alvo de cada passo; guias desenhadas no ecrã (`pc_guide`: anéis numerados com etiquetas)
- [x] Teste de fumo no Windows no CI (`hands-windows`: janela de teste — ler, preencher e reler, OCR, recusar o
      clique arriscado e o terminal); corrido também num Windows real

Ferramentas do agente (`agents/tools/pc.py`): `pc_windows`, `pc_look`, `pc_act`, `pc_guide`, `pc_file`.
O `POST /desktop` do palco local continua para o PC onde corre o servidor; o controlo de PCs remotos é este.

## J8 · Experiência

- [x] "Novidades" por versão
- [x] Confirmar no próprio botão (apagar conversas, projetos, memória)
- [x] Boas-vindas em passos (permissões, modelo de voz local, sobre ti, atalhos)
- [x] Cartão de progresso de pedidos com vários passos; etiquetas das ferramentas em linguagem simples
- [x] "Copiar último erro" nas definições

## J9 · Lançamentos e qualidade

- [x] Instalador do desktop (electron-builder, NSIS por utilizador; o ajudante e o OCR fora do `app.asar`);
      CI que instala o instalador em silêncio, confere os ficheiros e arranca a app (`--smoke`: a página carrega
      e o ajudante compila e passa os seus testes); lançamento por tag `desktop-vX.Y.Z` (tag = versão =
      Novidades) em rascunho (`.github/workflows/desktop-release.yml`); testado num Windows real
- [x] `SECURITY.md` interno (o que se protege, os controlos, como comunicar, regras para quem muda o código)
- [x] Testes do tamanho das frases do catálogo de erros e da tabela da política (desde a J0/J1)

---

# Segunda ronda (J10 → J14): o agente que trabalha sozinho

O que o Jarvis tem e o BAIO ainda não: agentes em segundo plano, subagentes, tarefas agendadas, mais
ferramentas (web, ficheiros, comandos, ligações MCP) e fazer páginas e projetos. O que o Jarvis **não** tem
(Office a sério, visualizadores, edição, descarregar) está no [ROADMAP](../ROADMAP.md), fase 4.

Ordem proposta: J10 → J11 → J12 → J13 → J14. No servidor, cada utilizador é isolado; no PC, passa pelo
dispositivo emparelhado (J7). Tudo pela política (J1): ler é livre, agir pede o sim.

## J10 · Ferramentas do agente

Ideia do Jarvis: `tools.mjs` (web, ficheiros, comandos, abrir, capturar), `safety.mjs` (classificador de
comandos), `mcp.mjs` (ligações).

- [x] `web_search` e `web_fetch` para todos os modelos (hoje só o Gemini pesquisa): só páginas públicas, nunca
      endereços internos nem `localhost`; o texto das páginas entra como informação, nunca instruções
- [x] Ficheiros de trabalho por utilizador no servidor (uma área isolada por conversa/projeto): `list_files`,
      `read_file`, `search_files`, `write_file`; quotas de tamanho
- [x] No PC emparelhado: as mesmas, pelas pastas autorizadas (J7), mais `open` (abrir um ficheiro ou endereço) e
      `take_screenshot` (fora das janelas HANDS_OFF)
- [x] `run_command` só numa caixa de areia no servidor (contentor sem rede por omissão, limites de CPU, memória e
      tempo); classificador de comandos (bloquear / perguntar / seguro) com testes em tabela
- [x] Ligações MCP por utilizador (Linear, Notion, GitHub…): adicionar só a pedido e com o sim, chaves no cofre do
      servidor, descrições das ferramentas triadas, ler livre e agir sempre confirmado
- [x] `plan_steps`: o agente mostra o plano antes de um pedido longo (liga ao cartão de progresso da J8)

**Feito quando:** o DeepSeek também pesquisa na web, o agente lê e escreve ficheiros na área do utilizador e corre
um script na caixa de areia, e uma ação de uma ligação MCP pede sempre o sim.

## J11 · Agentes em segundo plano

Ideia do Jarvis: `agents.mjs` + `agentrun.mjs` (cada agente no seu processo, pasta própria, relatório no fim).

- [x] `send_agent {type, title, brief, inputs, returns}`: o trabalho corre num worker (a tabela `jobs` com
      `FOR UPDATE SKIP LOCKED` do ROADMAP), nunca no pedido; tipos: fazedor, pesquisador, organizador, operador (PC)
- [x] O briefing leva as palavras exatas do utilizador; o agente não vê a conversa, só o briefing
- [x] `tell_agent`, `stop_agent`, `answer_agent` (o sim que o agente pediu), `agent_report`; uma linha por agente
      na interface (web e desktop) com estado e progresso
- [x] Notícias dos agentes entram na conversa num momento calmo (texto e voz: `note`)
- [x] Limites por agente (passos, tempo, tokens) e por utilizador (quantos ao mesmo tempo); custo registado

Feito em `src/jobs/` (fila `tbl_jobs`, worker no arranque, `runner.py`, `news.py`) e `agents/tools/background.py`.
Os tipos da J11 são membros da equipa da J12: fazedor = `builder`, pesquisador = `scout`, organizador =
`tidier`, operador = `operator`. As notícias chegam como notificação e como mensagem da conversa, quando nada
está a ser respondido lá; o painel dos agentes (web) e a doca (desktop) mostram cada um, com sim/não e parar.

**Feito quando:** "faz-me uma página sobre X em segundo plano" devolve a página enquanto a conversa continua, e
um agente que precisa de um sim pára e pergunta.

## J12 · Subagentes

Ideia do Jarvis: `subagents.mjs` (uma equipa de especialistas, cada um no seu modelo).

- [x] Equipa configurável pelo administrador e pelo utilizador: pesquisa, construtor, escritor, revisor,
      arrumador; cada um com papel, modelo e esforço
- [x] Entregar: só quando o utilizador pede, ou também sozinho para trabalho longo ou separável (definição)
- [x] No máximo 3 ao mesmo tempo por utilizador; um revisor pode verificar o trabalho de outro antes de entregar
- [x] Modelo por tipo de trabalho (conversa rápida, código, pesquisa, controlo do PC), com regresso ao modelo da
      conversa e o fallback da J1

Feito em `src/jobs/crew.py`: o administrador escolhe modelos em `crew_models` (por membro ou por tipo de trabalho),
o utilizador o modelo e o esforço de cada um nas Definições (por cima do administrador); o esforço dá os
limites. Um modelo que o servidor não pode usar volta ao da conversa.

## J13 · Tarefas agendadas

Ideia do Jarvis: `jobs.mjs` (trabalho de um agente a horas certas), `brief.mjs` (o resumo da manhã).

- [x] `schedule_job`, `list_jobs`, `update_job`: "todos os dias úteis às 8, resume as notícias do setor";
      repetição, pausa, correr já; a última execução e o erro visíveis
- [x] Corre no worker do servidor (não precisa do PC ligado); o resultado chega como notificação e na conversa
- [x] Resumo da manhã opcional na primeira conversa do dia (lembretes, tarefas, agenda quando houver Graph)
- [x] Liga às "Rotinas estilo heartbeat" do ROADMAP (fase 2)

Feito em `src/jobs/schedule.py` e `agents/tools/scheduled.py`: cada execução é um agente em segundo plano; horas
de `settings.timezone` (Luanda); a lista, pausar, correr já e apagar também nas Definições (Rotinas).

## J14 · Fazer páginas e projetos

Ideia do Jarvis: o agente fazedor (`index.html` completo) e o construtor (código numa pasta, motores Claude
Code / Codex sem janela).

- [x] Páginas web: um `index.html` completo (CSS e JS dentro), verificado antes de entregar; pré-visualização
      segura (iframe isolado, sem acesso à sessão) — os visualizadores vêm da fase 4 do ROADMAP
- [x] Projetos de software: o construtor trabalha na caixa de areia da J10 (escreve, corre, corrige), entrega um
      ZIP ou um repositório; motor opcional Claude Code / Codex em modo não interativo
- [x] Revisão automática pelo subagente revisor antes de entregar; nada sai da caixa de areia sem o sim

Feito em `agents/pages.py` (`check_page`, também corrido no fim de cada agente) e `agents/tools/build.py`
(`run_builder`: o agente de código escolhido, no PC ou num contentor do servidor, sempre com o sim). A pré-visualização é um
iframe `sandbox="allow-scripts"` com a página como texto e uma política que não deixa falar com servidores.
Os ficheiros da conversa e dos agentes descarregam-se (um a um ou em ZIP); um repositório Git fica para depois.

**Agente para tarefas complexas** (`agents/engines.py`, Definições → secção com o mesmo nome): o utilizador escolhe
**qual** (Automático, Claude Code, Codex, Nenhum) e **onde** (o PC primeiro, no meu PC, no servidor); só se escolhe
o que está disponível (`GET /chats/engines`).
- **No PC** (app desktop, `desktop/electron/device/engine.mjs`): o Claude Code ou Codex do utilizador, com a conta
  dele, numa pasta autorizada; o PC diz que motores tem quando se liga; só estes dois programas, com argumentos fixos
  e a tarefa pela entrada (nenhuma shell a lê); o sim é verificado nos dois lados. Testado com o Claude Code real.
- **No servidor** (`sandbox.run_engine`, `docker/engine.Dockerfile`): num contentor que só vê a pasta do agente
  (utilizador 1000, raiz só de leitura, sem capacidades), com a chave da organização passada pelo nome; um motor só
  é oferecido com a sua chave definida; no máximo `engine_concurrency` por worker. Testado com a imagem real
  (isolamento verificado); sem chave de API nesta máquina, o trabalho real no servidor ficou por testar.
- `BAIO_ENGINES_ENABLED=false` desliga-o **só no servidor** (a nuvem): nas Definições, «No servidor» diz que o
  administrador desativou a funcionalidade, e o construtor ouve o mesmo. No PC é sempre o utilizador que decide:
  a máquina e a assinatura são dele.
- Sem nenhum disponível, as Definições avisam e o construtor ouve «não há nenhum agente de código disponível» e
  faz o trabalho na caixa de areia.
- **Escala:** os PCs ligam-se a qualquer instância; os agentes chegam-lhes pelo Postgres (`devices/relay.py`,
  tabela + `NOTIFY`), sem broker, por isso a API e os workers correm em quantas instâncias forem precisas.

O relatório de um agente é a sua última palavra, sem o que foi dizendo pelo caminho.

