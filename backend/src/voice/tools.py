"""The tools the voice model may call. The stage carries them out (`runTool` in
desktop/src/lib/stage/engine.ts): the names must match there."""


def _tool(name: str, description: str, **params: str) -> dict:
    """A function declaration whose parameters are all required strings."""
    decl: dict = {"name": name, "description": description, "behavior": "BLOCKING"}
    if params:
        decl["parameters"] = {
            "type": "OBJECT",
            "properties": {k: {"type": "STRING", "description": v} for k, v in params.items()},
            "required": list(params),
        }
    return decl


END_CONVERSATION = _tool(
    "end_conversation",
    "Termina a conversa de voz, quando o utilizador se despede ou diz que é tudo.",
)

STAGE_TOOLS = [
    _tool(
        "open_path",
        "Abre uma pasta ou ficheiro no ecrã (no explorador de ficheiros do palco).",
        path="caminho absoluto Linux ou Windows (C:\\...), ou ~ para a pasta pessoal",
    ),
    _tool(
        "list_folder",
        "Lista o conteúdo de uma pasta, para saberes o que lá está antes de abrir ou ler.",
        path="caminho absoluto da pasta",
    ),
    _tool(
        "read_file",
        "Lê o texto de um ficheiro (texto, código, markdown) para o resumires ou responderes.",
        path="caminho absoluto do ficheiro",
    ),
    _tool(
        "show_card",
        "Mostra um cartão em destaque no centro do ecrã (um resumo, uma lista, um número).",
        title="título curto",
        body="o texto do cartão",
    ),
    _tool("clear_screen", "Limpa o ecrã: tira tudo o que está no palco."),
    _tool(
        "press_keys",
        "Carrega numa combinação de teclas no computador do utilizador (Windows).",
        keys="ex.: ctrl+c, alt+tab, win+d, enter, ctrl+shift+t",
    ),
    _tool(
        "type_text",
        "Escreve texto no computador, onde estiver o cursor (num documento, numa pesquisa).",
        text="o texto a escrever",
    ),
    _tool(
        "desktop_mode",
        "Liga ou desliga o modo computador, em que a mão do utilizador controla o rato.",
        on="'sim' para ligar, 'não' para desligar",
    ),
    END_CONVERSATION,
]
