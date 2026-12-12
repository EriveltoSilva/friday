# Jarvis desktop (Electron)

O Jarvis como programa do Windows. Abre na **vista normal**, com as mesmas páginas, botões e
funcionalidades da app web. Tem também o **palco** das mãos (gestos, anel,
explorador de ficheiros, modo computador, voz), que se abre com o botão **Palco** no topo da barra
lateral ou com **🤘** para a câmara. 🤘 também volta à vista normal, tal como o botão **← Jarvis** no
palco.

## Vista normal e palco

- **Um projeto independente:** as páginas da vista normal vivem aqui, em `src/components/`,
  `src/hooks/` e `src/lib/`, copiadas da app web (`frontend/`) e mantidas por este projeto. Este
  projeto não importa nada de fora da sua pasta; o mesmo vale para a voz e os erros
  (`src/lib/common/`). Uma mudança na web só chega aqui se for trazida de propósito. O que é só do
  desktop: a sessão (`src/lib/auth.ts`), o botão Palco (`src/components/stage/StageButton.tsx`) e o
  router (`src/web/`: History API em vez do Next.js; os caminhos estão em `route-paths.ts`).
- **A câmara está sempre ligada** enquanto há sessão: o palco arranca com a app e fica por baixo da
  vista normal. Nessa altura só conta o 🤘: as teclas do palco, o rato e os outros gestos ficam
  desligados (as teclas são da escrita na app web), não se desenha nada e o modo computador termina.
- O 🤘 conta assim: indicador e mindinho esticados, médio e anelar dobrados, parado ~8 frames. Não
  conta no modo computador, porque aí a mão é o rato.

A janela que:
- nunca abranda quando fica escondida atrás de outras apps (no modo computador é aí que está);
- tem a câmara e o microfone autorizados sem perguntar;
- toca som sem precisar de um clique primeiro.

## Quem faz o quê

| Parte | Onde | Porquê |
|---|---|---|
| Ficheiros deste computador (explorador, ler, abrir) | a própria app (`electron/files.mjs`, Node) | uma API num servidor não consegue ver os ficheiros de quem a usa |
| Notas, props, board, presença do anel, tokens de voz | a API backend (`BACKEND_URL`, por omissão `http://127.0.0.1:8000`) | são dados e serviços partilhados |

Os ficheiros chegam ao palco por dois caminhos, ambos dentro da app:
- **IPC:** o `preload.cjs` expõe `window.jarvis.fs` com `places`, `list`, `stat`, `text` e `open`.
- **Protocolo `jarvis-file://f/?path=...`:** os bytes de imagens, vídeos, PDFs e modelos 3D, com
  suporte de Range para poderes avançar e recuar nos vídeos.

Não há nenhum servidor local de propósito. Uma porta em `localhost` pode ser usada por qualquer
programa do computador e por qualquer site aberto no browser; o IPC e o protocolo só existem dentro
desta app. Só a página do próprio palco os pode usar.

## Sessão

A app abre com as páginas de login e de criação de conta da app web. O token que o login recebe
passa para o processo principal (`session:adopt` em `electron/session.mjs`), que o confirma no
`/auth/me` e o guarda cifrado com o `safeStorage` do sistema, na pasta de dados da app. É o processo
principal que o junta a cada chamada `/api` (em dev pelo `webRequest`, em produção no proxy
`app://`); a página não o guarda (`src/lib/auth.ts`). Para sair, usa o menu do utilizador na barra
lateral, como na web. O backend pede sessão para o `/state`, `/fs/*`, `/desktop` e
`/voice/token`.

O `src/lib/stage/api.ts` escolhe o caminho sozinho: dentro da app usa o `window.jarvis`. Os caminhos
são os do Windows (`C:\Users\...`). Os caminhos do WSL (`/mnt/c/...`) e o `~` também são aceites.

## Este PC nas mãos do BAIO (Windows)

Em **Definições → Este PC** o PC emparelha-se com a conta (sem escrever código: a app usa a própria
sessão) e fica ligado ao backend por WebSocket (`electron/device/connect.mjs`). O agente pode então
ver as janelas, ler uma janela e agir nela com um plano curto (ferramentas `pc_*` do backend).

- **Ajudante** `electron/device/helper.cs`: UI Automation, compilado no próprio PC com o `csc.exe` que
  vem com o Windows (uma vez por versão do código, na pasta de dados da app). Um comando por execução;
  o resultado em JSON e o progresso em linhas `@` (como o `hands-win` do Jarvis do Eric, reescrito).
  OCR do Windows (`ocr.ps1`) só quando um botão não aparece na UI Automation.
- **Nunca** em terminais, PowerShell, regedit, gestores de palavras-passe, ambiente remoto… (a mesma
  lista do backend, `src/devices/safety.py`); nunca escreve palavras-passe; cliques que apagam, pagam
  ou enviam só com o sim do utilizador.
- **Parar:** o botão PARAR (aparece enquanto age), Ctrl+Alt+P, ou simplesmente mexer no rato.
- **Ver antes:** uma sobreposição transparente (fora das capturas) mostra o alvo de cada passo e as
  guias do `pc_guide`.
- **Ficheiros:** só nas pastas autorizadas em Definições, sempre com o sim.

Teste num Windows a sério: `npm run smoke:hands` (abre uma janela de teste, lê, preenche, relê, OCR,
e confirma as recusas). O CI corre-o no `windows-latest`.

## Instalador e lançamentos

`npm run dist` gera o instalador do Windows em `release/` (electron-builder: NSIS, instala por utilizador
em `%LOCALAPPDATA%\Programs\BAIO`). O endereço do backend vem de `--backend=URL` ou da variável
`BAIO_BACKEND_URL` (por omissão `http://127.0.0.1:8000`). `BAIO.exe --smoke=<ficheiro>` abre a app,
prepara o ajudante do Windows e escreve o resultado: é o que o CI corre depois de instalar.

Lançar uma versão: subir `version` no `package.json` e juntar a entrada em `src/lib/common/whatsnew.json` (as
Novidades), depois `git tag desktop-vX.Y.Z && git push origin desktop-vX.Y.Z`. O workflow
`desktop-release` confere que tag, versão e Novidades batem certo, instala, arranca e deixa o
instalador num lançamento em **rascunho** para rever e publicar.

## Correr

O código vive no WSL, mas a app corre no Windows, porque é lá que estão a câmara, o microfone, o
rato e os ficheiros. Os scripts tratam disso: descarregam uma vez o Electron para Windows para
`%LOCALAPPDATA%\jarvis-desktop` e arrancam-no a partir de lá.

```bash
# 1. a API backend tem de estar a correr (por omissão em http://127.0.0.1:8000)

# 2. a app
npm install        # também prepara o detetor de mãos em public/mediapipe
npm run dev        # Vite no WSL + a app no Windows, com hot reload; fechar a janela pára tudo
npm start          # ou: build + a app a correr o build (sem Vite)
```

Outra API: `BACKEND_URL=https://... npm run dev`.

## Teclas

Na vista normal, as teclas são as da app web. No palco:

| Tecla | O quê |
|---|---|
| **V** | conversa de voz (Gemini Live), ligar e desligar |
| **Z** | resumir o item da frente |
| **M** | modo computador (a mão controla o rato do Windows) |
| **F** | explorador de ficheiros |
| **S** | som de "a pensar", ligar e desligar |
| **R** | repor o palco |
| **C** | trocar de câmara |
| **D** | painel de debug |
| ⌫ / Alt+← → | voltar / avançar no explorador |
| PgUp / PgDn | página anterior / seguinte |
| **F11** | ecrã inteiro |
| **F12** | ferramentas de programador |
| **Ctrl+R** | recarregar |

## Gestos

| Gesto | O quê |
|---|---|
| toque (pinça rápida) | carregar em botões, abrir pastas e ficheiros; no anel, abre as orbs |
| pinça e arrastar na lista | scroll; soltar a meio do movimento continua com inércia |
| pinça na barra de cima | mover a janela |
| mão aberta a varrer → / ← sobre o explorador | voltar / avançar |
| mão aberta a varrer ↑ / ↓ sobre uma janela | página seguinte / anterior |
| duas mãos | escalar; espremer um cartão ou ficheiro para menos de metade pede o resumo |
| segurar parado ~1 s | rodar um modelo 3D |
| palmas | anel ao centro |
| ✌ parado | repor o palco |
| duas mãos abertas paradas ~1 s | modo computador, ligar e desligar |
| 🤘 parado | vista normal ⇄ palco (também na vista normal) |

No modo computador: a palma move o rato; a pinça polegar + indicador é o clique (segurar arrasta); a
pinça polegar + médio é o clique direito; o punho a subir ou descer faz scroll; o punho sacudido para
→ ou ← volta ou avança; ✌ parado abre o teclado no ecrã.

## Ficheiros

| Ficheiro | O quê |
|---|---|
| `electron/main.mjs` | a janela, as permissões, as flags para não abrandar; no build, serve `dist/` em `app://jarvis/` e encaminha `/api/*` para a API |
| `electron/files.mjs` | o sistema de ficheiros: IPC `fs:*` e o protocolo `jarvis-file://` |
| `electron/preload.cjs` | `window.jarvis`: o que a página pode pedir à app |
| `src/main.tsx`, `src/DesktopApp.tsx` | arranca o React: o login, ou a vista normal com o palco por baixo |
| `src/web/` | o router da vista normal, os caminhos e as páginas, o login (`pages/`), a vista atual (`mode.ts`), o CSS (`web.css`) |
| `src/components/`, `src/hooks/`, `src/lib/` | as páginas da vista normal (as da app web), a sessão (`lib/auth.ts`) e o botão Palco (`components/stage/StageButton.tsx`) |
| `src/lib/common/` | o cliente de voz (Gemini Live e a voz clássica), a palavra de ativação, os erros e as Novidades |
| `src/components/stage/` | o esqueleto do palco e o visual |
| `src/lib/stage/` | o motor: gestos, física, explorador, voz, modo computador |
| `vite.config.ts` | o build e, em dev, o proxy de `/api` para a API |
| `scripts/win.sh` | põe o Electron para Windows e a app em `%LOCALAPPDATA%\jarvis-desktop` e arranca-a |
| `scripts/dev.mjs` | `npm run dev`: o Vite e depois a app apontada para ele |
| `scripts/vendor-mediapipe.sh` | prepara o detetor de mãos em `public/mediapipe` (corre no `npm install`): o wasm vem do pacote npm, o modelo das mãos é descarregado uma vez |

Para ligar a depuração remota: `bash scripts/win.sh prod "" --remote-debugging-port=9222`. Tudo o que
vem depois do segundo argumento é passado ao Electron.
