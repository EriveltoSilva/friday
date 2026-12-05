# Frontend

Interface oficial do assistente (Next.js). Para já é o "palco" controlado
com as mãos pela webcam, portado do `stage.html` do barehands.

## Correr

```bash
# 1. o backend (em ../backend)
uv run assistant

# 2. o frontend
npm install
npm run dev        # abre http://localhost:3000 no Chrome e permite a câmara
```

O frontend fala com o backend só através de `/api/*`, que o Next encaminha
para `BACKEND_URL` (por omissão `http://127.0.0.1:8000`, igual ao `port`
do `backend/config.json`).

## Ficheiros

| Ficheiro | O quê |
|---|---|
| `app/page.tsx` | a página: só monta o `<Stage />` |
| `components/stage/Stage.tsx` | o esqueleto (vídeo, camadas, ecrã de arranque, toasts); arranca e pára o motor |
| `components/stage/stage.css` | o visual de vidro |
| `lib/stage/engine.ts` | o motor: gestos, física, explorador, comandos do board, ciclo de frames |
| `lib/stage/desktop.ts` | modo computador: a mão como rato e teclado reais (via backend) |
| `lib/stage/explorer.ts` | o aspeto do explorador: janela, lista, visualizadores (texto, markdown, PDF, imagem, vídeo) |
| `lib/stage/hands.ts` | geometria da mão: 21 pontos → pinça, palma, garra |
| `lib/stage/ring.ts` | o anel (o rosto do assistente) e as animações de cada estado |
| `lib/stage/live.ts` | a conversa de voz: microfone → Gemini Live → altifalantes, interrupções, ferramentas, legendas, reconexão |
| `lib/stage/voice.ts` | o sinal da voz: envelope, onda suavizada, transições, medidor do microfone, som de "a pensar", modo demo |
| `lib/stage/models.ts` | hologramas 3D (three.js, carregado só quando preciso) |
| `lib/stage/camera.ts` | escolher / trocar a câmara |
| `lib/stage/api.ts` | cliente do backend |

O motor corre fora do React de propósito: mexe em dezenas de elementos 60
vezes por segundo, o que re-renders do React fariam mal.

## O anel

O símbolo é sempre o mesmo. À volta, cada estado tem a sua animação, e a passagem de um para outro é feita em fade:
**idle** com ondas de sonar e um satélite, **listening** com um medidor do teu microfone, **thinking** com um radar,
anéis de dados e um som sintetizado, e **speaking** com uma coroa de barras que segue a voz real.

Para ver sem o backtalk: `http://localhost:3000/?demo=1` percorre os estados em ciclo, e
`?demo=1&state=speaking` fixa um. A tecla **S** liga e desliga o som de "a pensar".

## Falar com o assistente

Para começar ou terminar uma conversa, usa a tecla **V** ou a orb **Voz** (aparece quando
tocas no anel). Precisa da `GEMINI_API_KEY` no `backend/.env`. Podes falar à vontade e
interromper a resposta a meio. O anel mostra quando o assistente está a ouvir, a pensar
ou a falar, e as legendas aparecem em baixo.

O assistente pode abrir pastas e ficheiros, ler ficheiros, mostrar cartões, carregar em
teclas, escrever texto e ligar o modo computador. Espremer um cartão, uma nota ou um ficheiro entre as mãos, ou carregar em **Z**, pede-lhe o resumo; se a conversa estiver desligada, liga-se sozinha. Para terminar, também podes dizer
"é tudo, obrigado". A conversa fecha sozinha ao fim de 2 minutos de silêncio.

A ligação ao Gemini cai a cada ~10 minutos. Quando isso acontece, o browser liga-se
outra vez com um token novo e a conversa continua do mesmo ponto.

Se o assistente se ouvir a si próprio pelas colunas, usa auscultadores.

## Gestos

| Gesto | O quê |
|---|---|
| toque (pinça rápida) | carregar em botões, abrir pastas e ficheiros |
| pinça e arrastar na lista | scroll; soltar a meio do movimento continua com inércia |
| pinça na barra de cima | mover a janela |
| mão aberta a varrer → / ← sobre o explorador | voltar / avançar |
| mão aberta a varrer ↑ / ↓ sobre uma janela | página seguinte / anterior |
| duas mãos | escalar · segurar parado ~1s = rodar 3D · palmas = anel ao centro |
| espremer um cartão, nota ou explorador entre as duas mãos (para menos de metade) | o assistente diz o resumo e mostra-o num cartão (tecla **Z** faz o mesmo ao item da frente) |
| ✌ parado (~¼ s) | repor tudo: o palco volta ao início (como a tecla R) |

## Modo computador (a mão controla o Windows)

Abre o palco com `scripts/stage-window.sh`: abre uma janela própria do Chrome
com as flags que mantêm o seguimento das mãos ativo quando a janela fica
**atrás** das aplicações (um separador normal congela nesse caso).

Para entrar ou sair: **duas mãos abertas, afastadas e paradas ~1s**, a orb
**Computador** do anel, ou a tecla **M**.

| Gesto | O quê |
|---|---|
| palma | move o ponteiro (só a área central da câmara: não precisas de esticar o braço) |
| pinça polegar + indicador | clique esquerdo; segurar = arrastar; dois toques = duplo clique |
| pinça polegar + médio | clique direito |
| punho a subir / descer | scroll |
| punho sacudido → / ← | voltar / avançar (Alt+← / Alt+→) |
| ✌ parado ~0.6s | teclado no ecrã do Windows (Win+Ctrl+O) |

O botão por baixo do dedo acende antes do toque, por isso vês o que vais carregar.
O **rato** também funciona como uma mão (clique = pinça, roda = scroll), o que dá
jeito para testar sem câmara.

Teclas: **F** explorador · **⌫** voltar · **PgUp/PgDn** página · **R** recarrega ·
**C** troca de câmara · **D** debug dos gestos.

## Tracking das mãos

O MediaPipe (o motor JS, o wasm e o modelo das mãos) está guardado em `public/mediapipe/`. Assim o
palco funciona sem internet e nenhum ad-blocker o consegue bloquear. Depois de atualizar
`@mediapipe/tasks-vision`, corre `scripts/vendor-mediapipe.sh` para os ficheiros wasm voltarem a ser
da mesma versão do pacote.

Por cima do MediaPipe, `pickHands` no `engine.ts` aplica três filtros, aprendidos no holo-gestures:
- uma "mão" com menos de 2,5% da imagem é ruído (uma cara ou um candeeiro) e é ignorada;
- duas palmas sobrepostas são a mesma mão vista duas vezes;
- cada mão fica com o mesmo id em todos os frames, escolhido pela posição. Assim as mãos não trocam
  quando o MediaPipe muda a ordem em que as devolve.

O cursor passa por um filtro One Euro: fica estável com a mão parada e acompanha sem atraso quando
a mão se mexe depressa. Se um frame der erro, o ciclo continua, não congela.
