# agents

O agente: o que o BAIO pensa e diz. É partilhado por todos os canais (texto, voz e, mais tarde,
rotinas e o PC). Os módulos chamam-no; ele nunca importa os serviços deles.

| Ficheiro | O quê |
|---|---|
| `providers/` | um módulo por fornecedor (`gemini.py`, `deepseek.py`), cada um com `stream` e `complete`; `__init__` escolhe quem responde |
| `prompts.py` | a persona de texto, a de voz (`persona_file`) e os prompts dos trabalhos pequenos |
| `context.py` | funções puras que montam o que o modelo vê de uma conversa |
| `runtime.py` | `stream_answer`, `complete`, `make_title`, `summarize` |
| `errors.py` | `explain(exc)`: o código e a frase curta que o utilizador vê quando algo falha |
| `policy.py` | `decide(tool, args, channel)`: seguro / perguntar / bloquear, antes de cada ferramenta |
| `filters.py` | `TurnFilter`: tira do texto o pensamento, o eco de ferramentas e a volta repetida |
| `limits.py` | modelos indisponíveis (`tbl_provider_limits`), o próximo livre e a nota de passagem |
| `loop.py` | modelo → ferramentas → modelo; guarda contra repetições; para quando o modelo deixa de enviar |

Um fornecedor novo: um módulo em `providers/` com as mesmas duas funções, uma entrada em
`PROVIDERS` e o valor em `Settings.chat_provider`.

O que cresce aqui, segundo o PRD: `tools/` (o ciclo LLM + ferramentas, com níveis de risco),
`skills/` (catálogo de `SKILL.md`), `memory.py` (extração de factos), limites por execução e
subagentes. As ferramentas importam serviços de outros módulos **dentro da função**, nunca no
topo do ficheiro (ver a regra 3 do `backend/CLAUDE.md`).
