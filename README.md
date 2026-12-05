O Gemini Live está implementado e ligado ao palco. Num teste real em Chromium headless, a sessão abriu, o Gemini aceitou a configuração e o áudio do microfone foi enviado. Ainda ninguém ouviu uma resposta falada através da página: o microfone de teste só emite um bip, por isso o Gemini nunca respondeu. A experiência real tens de ser tu a testar.

Como usar: carrega na tecla V, ou toca no anel e depois na orb Voz. Para terminar, carrega outra vez em V, ou diz algo como "é tudo, obrigado".

O que faz:

Falas e ouves a resposta. Podes interromper a meio e ele cala-se logo.
O anel mostra quando está a ouvir, a pensar ou a falar, e a coroa de barras segue a voz dele.
As legendas aparecem em baixo: o que disseste e o que ele respondeu.
Pode usar estas ferramentas:
abrir uma pasta ou ficheiro no explorador;
listar uma pasta;
ler ficheiros de texto;
mostrar um cartão no ecrã;
limpar o ecrã;
carregar em teclas e escrever texto no Windows;
ligar ou desligar o modo computador;
terminar a conversa (despede-se primeiro).
A ligação ao Gemini cai a cada ~10 minutos. A página volta a ligar-se sozinha com um token novo e a conversa continua.
Fecha sozinha ao fim de 2 minutos sem ninguém falar.
Segurança: a chave fica só no backend. O browser recebe um token que abre uma única sessão. O modelo, a persona, a voz pt-PT e as ferramentas ficam fixos dentro do token, e o browser não os pode mudar.

Verificações: os 25 testes do backend passam (incluem dois novos para o token). O ruff, o tsc, o eslint e o next build também passam sem erros.

Ainda por confirmar:

No teste headless, o microfone enviou cerca de 16 blocos de áudio por segundo em vez dos 10 esperados. Acho que vem do dispositivo falso do Chromium, mas não confirmei.
Abre com scripts/stage-window.sh e fala. Se o Jarvis se ouvir a si próprio pelas colunas, usa auscultadores.
Podes escolher outra voz com voice_name (por exemplo Charon ou Kore).
Os ficheiros principais são voice.py e live.ts. As ferramentas são executadas em runTool no engine.ts. Ainda não fiz commit; digo-te quando quiseres.