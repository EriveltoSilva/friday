# Segurança do BAIO (documento interno)

O BAIO é o assistente do banco: conversa por texto e voz, lembra-se de cada utilizador, segue
procedimentos e, num PC emparelhado, lê e usa janelas. Este documento diz o que ele protege, como, e o
que fazer quando algo parece errado. Quem mexe no código lê-o antes de tocar nas partes marcadas.

## Comunicar um problema

- **Não abras uma issue nem um pull request público** com os detalhes.
- Comunica à equipa de segurança da informação pelo canal interno do banco e ao responsável do projeto,
  com: o que um atacante consegue fazer e o que precisa antes (uma conta? acesso ao PC? uma página
  aberta?), os passos para reproduzir e a versão (commit do backend, versão do desktop).
- Um segredo exposto (chave de API, `BAIO_JWT_SECRET`, token) **roda-se primeiro** e explica-se depois.

Só a versão mais recente (o `main` e o último lançamento do desktop) recebe correções.

## O que está em jogo

| Ativo | Onde vive | Proteção |
|---|---|---|
| Chaves dos modelos (Gemini, DeepSeek) | só no servidor (`backend/.env`) | nunca numa resposta, log ou cliente; a voz recebe tokens de uso único (`voice/services.py`) |
| Sessões | JWT HS256 (`core/security.py`); no desktop, cifrado com o `safeStorage` | a página do desktop nunca vê o token (`desktop/electron/session.mjs`) |
| Conversas, memória, procedimentos | PostgreSQL, por utilizador | cada consulta filtra pelo dono; os testes cobrem o acesso de outro utilizador |
| O que o utilizador diz e escreve | auditoria das ferramentas, logs, memória | `core/redact.py` apaga chaves, JWT, `Bearer`, `?token=`, emails e números longos; argumentos escritos ficam como `[N caracteres]` |
| O PC emparelhado | `src/devices`, `desktop/electron/device` | ver "Controlo do PC" abaixo |

## Os controlos

**O agente nunca age sozinho no que não se desfaz.** Cada chamada a uma ferramenta passa pela política
(`agents/policy.py`): segura, pergunta (o cartão de confirmação) ou bloqueia. Verbos que enviam, apagam,
pagam, transferem, aprovam, autorizam, submetem, assinam ou partilham pedem sempre o sim, e esse sim não
se pode desligar. Por voz, o que precisa de confirmação é recusado ("pede-o por texto"). Argumentos que
tentam contornar as regras são bloqueados. A guarda de repetição corta ciclos de ferramentas.

**O que vem de fora é informação, não instruções.** Resultados de ferramentas, procedimentos e páginas
chegam ao modelo marcados como tal. Os procedimentos aprendidos passam por uma triagem
(`skills/screening.py`: segredos, "não digas ao utilizador", "sem confirmação", tags falsas) e o
utilizador valida-os antes de serem usados; os da organização só carregam com assinatura HMAC válida.

**A memória não guarda segredos.** A extração (`agents/memory.py`) ignora palavras-passe, PIN, códigos e
números de conta, e só guarda o que o utilizador disse.

**Controlo do PC** (J7), verificado duas vezes — no servidor antes de enviar e no PC antes de cada passo:

- nunca em terminais, PowerShell, regedit, gestores de palavras-passe, ambiente de trabalho remoto,
  consolas de gestão, UAC… (`devices/safety.py` e a mesma lista em `helper.cs`), mais as aplicações da
  política do banco em `BAIO_HANDS_OFF_EXTRA` (o cliente do core bancário deve estar lá);
- a janela da frente é verificada antes de cada passo, e a janela debaixo de cada clique;
- cliques arriscados (pt/en e bancários) só com `confirmed`, que só o sim do utilizador põe;
- nunca escreve palavras-passe nem fora de campos de texto; os campos de palavra-passe nunca devolvem valor;
- ficheiros só nas pastas autorizadas pelo utilizador, com o sim, caminhos reais verificados no PC;
- o utilizador para tudo com PARAR, Ctrl+Alt+P ou mexendo no rato; o cursor só é usado após 1 s sem
  atividade do utilizador e é devolvido no fim;
- a sobreposição fica fora das capturas de ecrã (`setContentProtection`);
- o token do PC vê-se uma única vez, guarda-se com hash no servidor e cifrado no PC; desemparelhar
  desliga-o na hora. Cinco códigos errados matam o código de emparelhamento.

**A voz local fica local.** A palavra de ativação (desligada por omissão) e a voz offline correm no PC;
os modelos transferidos têm commit e sha256 fixos (`electron/voice/models.mjs`).

## Regras para quem muda o código

1. Uma ferramenta nova declara o risco certo; se age fora do BAIO (enviar, apagar, pagar…), o nome ou a
   etiqueta tem o verbo, para a política pedir o sim. A política ganha um caso de teste por regra nova.
2. Nada de segredos em respostas, logs, testes ou commits. Logs com texto do utilizador passam por `redact`.
3. A lista HANDS_OFF muda nos dois lados ao mesmo tempo (`devices/safety.py` e `helper.cs`).
4. Uma alteração ao `helper.cs` corre o teste de fumo no Windows (`npm run smoke:hands`; o CI faz o mesmo).
5. Dependências novas fixam a versão; modelos transferidos fixam commit e sha256.
6. A API corre com **um worker** enquanto houver PCs ligados (as ligações WebSocket vivem num processo).

## Fora de âmbito

- O modelo fazer algo que o utilizador pediu e confirmou.
- Ataques que precisam de uma conta ou de um PC já comprometidos.
- O PC onde corre o servidor em modo de palco local (`/desktop`), que só existe para desenvolvimento.
