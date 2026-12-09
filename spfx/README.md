# BAIO — web part SPFx

O BAIO dentro da intranet. É uma web part SPFx (React 18, TypeScript, Tailwind CSS 4) com o aspeto do `frontend/`. **Não fala com o backend**: o que o FastAPI fazia para o frontend foi traduzido para TypeScript e corre no browser:

- o motor do agente, com ferramentas, confirmações, limites e erros;
- as conversas, a memória e os títulos;
- as chamadas ao modelo, por `fetch`.

Os dados ficam em listas de um site SharePoint dedicado ao BAIO. Não há página de login: quem abre a intranet já se autenticou no Entra, e a web part usa essa sessão (`SPHttpClient`).

## Estado

| Fase | Conteúdo | Estado |
| --- | --- | --- |
| 1 | Base: barra lateral, anel, início, conversa com streaming e markdown, motor do agente com ferramentas e confirmações, listas | feita |
| 2 | Voz, com confirmações ditas | feita |
| 3 | Dados pessoais: Hoje/resumo, lembretes, memória, projetos, procedimentos, M365 via Graph | feita |
| 4 | Meu agente, definições, administração (papéis, limites, uso e custos, qualidade, auditoria) | feita |

Ferramentas da fase 1:

- `calculator`: aritmética decimal;
- `search_history`: procura nas conversas;
- `remember`;
- `forget`: é irreversível, por isso pede confirmação.

Voz (fase 2):

- O microfone, no composer, abre uma conversa de voz.
- O browser ouve com `SpeechRecognition` (Edge e Chrome; o Firefox não tem).
- A pergunta vai para o mesmo agente do texto e fica na conversa marcada «por voz». O modelo é avisado de que a resposta vai ser ouvida.
- A resposta é dita frase a frase enquanto chega (`speechSynthesis`, com uma voz pt-PT quando o sistema a tem). «Saltar» corta o que está a ser dito.
- Uma ação que precisa de sim é pedida em voz alta. O sim ou o não vêm só do que o browser ouviu («aprovo», «nego»; o que não for claro volta a ser perguntado), ou do cartão no ecrã. O modelo nunca responde pelo utilizador.
- Sem nada dito ou ouvido durante 2 minutos, a conversa de voz termina.
- Na página inicial, a primeira pergunta dita cria a conversa; quando a voz termina, essa conversa abre.

Atenção: no Edge e no Chrome, o reconhecimento de fala é feito na cloud do fabricante do browser (Microsoft ou Google), não no PC. Com o MS Foundry, a ideia é trocar o reconhecimento por um modelo de transcrição do Foundry; o motor (`src/app/lib/voice/browser-voice.ts`) recebe o reconhecedor de fora.

Dados pessoais (fase 3):

- **O meu dia** (`#/hoje`): agenda (com feriados), o que espera por ti (confirmações pendentes), caixa de entrada, tarefas, lembretes e o tempo. Cada secção vem da sua fonte em paralelo; o modelo escreve o resumo e tudo o que ele diz (números, horas) é verificado contra os factos; se falhar, fica o texto simples. Há o resumo da manhã e o fecho do dia, guardados por dia. «Ouvir» lê a versão falada.
- **Lembretes**: «lembra-me às 15h de…». São avisados no canto da página, que verifica a cada 30 s.
- **Memória** (`#/memoria`) e **Projetos** (`#/projetos`), como no frontend.
- **Procedimentos** (`#/procedimentos`): instruções com nome que o agente segue quando a situação aparece. Os pessoais são teus; os da organização são lidos por todos e escritos pelos donos do site. Antes de serem guardados, passam por uma verificação (nada de segredos, de pedidos para ignorar regras ou de ferramentas que não existem).
- **Microsoft 365** via Graph, com o token Entra de quem está na página: `search_my_data`, `my_agenda`, `my_inbox`, `my_tasks` e `my_item` leem; `draft_reply` (deixa um rascunho, não envia), `accept_meeting` e `complete_task` pedem sempre o teu sim.
- Tempo: Open-Meteo. Feriados: os de Angola são calculados na página (incluindo os que dependem da Páscoa); os de outros países vêm do Nager.Date.

Limites da fase 3:

- Os lembretes só são avisados enquanto a página do BAIO está aberta. Avisar com a página fechada (Teams, email) é trabalho para Power Automate, a ler a lista BaioReminders.
- O resumo não é agendado: faz-se quando abres «O meu dia» ou o pedes. Agendá-lo também passa para Power Automate.
- Não vieram: notícias, agentes em segundo plano, propostas de procedimentos aprendidos e versões de procedimentos.

Meu agente, definições e administração (fase 4):

- **O meu agente** (`#/meu-agente`): o estado da ligação ao Microsoft 365, que pode ser desligada (o agente e o resumo deixam de a ler), e cada procedimento ligado ou desligado. Um procedimento desligado fica guardado, mas não é seguido.
- **Definições** (`#/definicoes`): a voz do browser que lê as respostas e a velocidade, com um exemplo para ouvir; as preferências do «O meu dia»; «Copiar último erro», sem chaves, emails nem números de conta.
- **Administração** (`#/admin`, só para os donos do site):
  - **Utilizadores**: quem já abriu o site. Administrador é dono do site, e mudar o papel junta a pessoa ao grupo de donos ou tira-a de lá. Também se define o departamento, se a pessoa está ativa e quantas vezes pode usar cada ferramenta por minuto e por hora.
  - **Persona e regras**: cada gravação é uma nova versão e fica ativa; qualquer versão, incluindo a original, pode voltar a ser a ativa. As páginas abertas recebem a mudança dentro de um minuto.
  - **Uso**: chamadas, tokens, tempo e custo por departamento, pessoa, modelo e dia, e o gasto do mês contra os orçamentos (aviso a 80%).
  - **Qualidade**: por modelo e por ferramenta, as últimas execuções passo a passo, e a auditoria.

Limites da fase 4:

- Tudo corre no browser, com a chave do modelo lá dentro. Desativar uma pessoa ou limitar as ferramentas é uma regra que a página cumpre, não um cadeado: quem souber pode chamar o modelo à parte.
- O backend selava cada execução numa cadeia HMAC, mas um browser não guarda segredos. Aqui a prova é o histórico de versões da BaioRuns: a auditoria mostra execuções alteradas depois de terminar e execuções apagadas. Apanha alterações descuidadas, mas não quem apague também as versões (quem tem Contribuir pode fazê-lo nos seus itens). Para um registo que ninguém no site consegue mexer, usa o registo de auditoria do Microsoft Purview.
- O uso de cada pessoa é somado numa linha por dia e por modelo. Duas abas da mesma pessoa a escrever no mesmo segundo podem perder uma chamada: os números servem para acompanhar custos, não para faturar.
- Não vieram, porque precisam de servidor: o Gemini Live, a palavra de ativação, os agentes em segundo plano, o agente de código, as rotinas, os canais, as outras contas, os servidores MCP, as propostas de procedimentos à organização e a instalação a partir do GitHub.

Modelos: por agora só DeepSeek, para desenvolver e testar. A camada de fornecedores fala o protocolo OpenAI-compatível (`src/agents/providers/`), por isso os modelos do MS Foundry entram como outro `Endpoint`. O Gemini foi removido.

Ficou de fora o que não corre num browser: ficheiros locais, a "mão" no Windows, tarefas agendadas no servidor e canais. O que fizer sentido passa para Power Automate.

## Instalar

### 1. O site do BAIO

Cria um site SharePoint só para o BAIO, por exemplo `https://<tenant>.sharepoint.com/sites/baio`.

- Os **utilizadores** precisam de permissão **Contribuir** nesse site.
- Os **donos** do site são os administradores do BAIO. Veem os itens de todos.

Na primeira vez que um dono abre a página, a web part cria as listas e colunas que faltam:

| Lista | Para quê |
| --- | --- |
| BaioConfig | configuração (Title = nome, Value = valor), quando não há tenant properties |
| BaioChats | conversas |
| BaioMessages | mensagens |
| BaioRuns | execuções do agente, com a confirmação pendente |
| BaioMemories | factos lembrados |
| BaioProjects | projetos |
| BaioUserSettings | preferências de cada pessoa |
| BaioReminders | lembretes |
| BaioBriefs | resumos do dia (um por dia e tipo) |
| BaioSkills | procedimentos pessoais |
| BaioOrgSkills | procedimentos da organização (escritos pelos donos) |
| BaioUsage | uso dos modelos, uma linha por pessoa, dia e modelo |
| BaioUsers | o que a administração decide sobre cada pessoa (escrita pelos donos) |
| BaioPersona | versões da persona e das regras (escrita pelos donos) |

A BaioRuns e a BaioPersona têm o histórico de versões ligado: a auditoria lê-o.

Cada pessoa só lê e altera os seus próprios itens. A BaioConfig é lida por todos e alterada só pelos donos. Se um utilizador sem permissões abrir a página antes de as listas existirem, vê "Pede a um dono do site".

### 2. Configuração ("variáveis de ambiente")

A web part lê primeiro as **tenant properties**, depois a lista **BaioConfig** (Title/Value) e, por fim, os valores por omissão.

| Nome | Valor |
| --- | --- |
| `BAIO_DEEPSEEK_API_KEY` | a chave do DeepSeek |
| `BAIO_DEEPSEEK_URL` | `https://api.deepseek.com` (por omissão) |
| `BAIO_DEFAULT_MODEL` | o modelo das conversas novas |
| `BAIO_MODELS` | JSON `[{"id","name","description","provider"}]` |
| `BAIO_SETTINGS` | JSON com outros limites, ex.: `{"agentMaxSteps": 10}` |

Dentro de `BAIO_SETTINGS` também estão:

| Chave | Valor |
| --- | --- |
| `modelPrices` | preços em USD por milhão de tokens, `[entrada, saída]`: `{"deepseek-flash": [0.27, 1.1]}`. Um modelo sem preço custa 0. |
| `usageUserBudget` | orçamento mensal por pessoa, em USD (0: nenhum) |
| `usageDepartmentBudgets` | orçamentos mensais por departamento: `{"DSI": 300}` |
| `toolRatePerMinute`, `toolRatePerHour` | os limites de ferramentas de toda a gente; cada pessoa pode ter os seus em Administração |

O departamento de cada pessoa é o que a administração lhe deu ou, se não tiver nenhum, o do Entra (Microsoft 365).

Com PnP PowerShell, no app catalog:

```powershell
Connect-PnPOnline -Url https://<tenant>.sharepoint.com/sites/appcatalog -Interactive
Set-PnPStorageEntity -Key BAIO_DEEPSEEK_API_KEY -Value "sk-..." -Description "BAIO"
```

> **Atenção:** qualquer pessoa da intranet consegue ler a chave, seja ela uma tenant property ou um valor da BaioConfig, porque o pedido ao modelo sai do browser. Com o MS Foundry, a ideia é trocar a chave por um token Entra (`AadHttpClient`) ou por um proxy (APIM).

### 3. Permissões do Microsoft Graph

A solução pede ao Graph, em nome de quem usa a página: `User.Read`, `Mail.ReadWrite`, `Calendars.ReadWrite`, `Tasks.ReadWrite`, `Files.Read.All` e `Sites.Read.All`.

Depois de carregar o `.sppkg`, um administrador do tenant aprova-as em **SharePoint admin center → Advanced → API access**.

> **Atenção:** estas permissões ficam dadas ao principal partilhado "SharePoint Online Web Client Extensibility". Qualquer solução SPFx do tenant passa a poder usá-las, não só o BAIO.

Sem aprovação, o resto do BAIO funciona na mesma. As ferramentas do Microsoft 365 respondem que falta a aprovação do administrador, e «O meu dia» mostra as outras secções e diz uma vez que o Microsoft 365 não respondeu.

### 4. Compilar e publicar

Precisas de Node 22.

```bash
npm install
npm run build     # CSS + testes + sharepoint/solution/baio-spfx.sppkg
```

1. Carrega `sharepoint/solution/baio-spfx.sppkg` no app catalog e confia na solução.
2. No site do BAIO, cria uma página (de preferência **página inteira**, ou uma secção a toda a largura) e adiciona a web part **BAIO**.
3. A propriedade **Site do BAIO** só é precisa se a página estiver noutro site. Em branco, a web part usa o site da página.

## Desenvolver

```bash
npm start         # heft start com o workbench alojado
npm run check     # tipos
npx heft test     # testes (jest, ambiente node)
npm run css       # só o Tailwind (gera src/app/styles/generated.ts)
```

Organização:

- `src/core/`: SharePoint REST, configuração, listas e arranque.
- `src/agents/`: o motor:
  - `loop.ts`, as políticas, os limites e os erros;
  - `providers/`, os fornecedores;
  - `tools/`, as ferramentas;
  - `voice.ts`, o sim e o não ditos e a forma de responder a uma pergunta dita.
- `src/chats/`, `src/memories/`, `src/projects/`, `src/identity/`: os domínios, como no backend.
- `src/api/client.ts`: o `BaioApi` que a interface usa, no lugar das chamadas HTTP do frontend.
- `src/app/`: a interface, com componentes copiados do `frontend/`. A voz está em `lib/voice/` (o motor e o corte em frases), `hooks/use-voice.ts` e `components/voice.tsx`.
- `src/testing/`: um SharePoint falso e um modelo falso para os testes de ponta a ponta.

Notas sobre o CSS:

- O Tailwind está confinado a `.baio-root`.
- O reset de base só se aplica dentro da web part.
- As camadas `@layer` são desembrulhadas, para que o CSS do SharePoint não ganhe.
- Os portais do Radix (menus, tooltips, diálogos) são desenhados dentro da web part.
