"""The connectors the BAIO knows: how each one connects (OAuth, a key, a password, a
local folder, the user's PC) and what it reads. A plain table: the user picks which to
connect on "O meu agente"; the administrator only provides the OAuth app registrations
(BAIO_OAUTH_CLIENTS), never the choice. The 26 data connectors of OpenJarvis
(connectors/*.py), each one reimplemented here for many users on a server; the ones that
read a Mac's or a PC's own files are read by the desktop app and sent here (device.py).

    CATALOG[name] -> Connector
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class OAuthApp:
    authorize: str  # may hold {tenant}
    token: str
    scopes: tuple[str, ...]
    extra: dict = field(default_factory=dict)  # more authorize parameters
    basic: bool = False  # the client's credentials in an Authorization header (Spotify)
    pkce: bool = True
    sep: str = " "  # between scopes (Strava: ",")


@dataclass(frozen=True)
class Connector:
    name: str
    title: str
    group: str  # trabalho | agenda | correio | notas | mensagens | saude | musica | mundo
    auth: str  # oauth | key | password | none | device
    sources: tuple[str, ...]  # what it reads: mail, calendar, tasks, files, contacts, ...
    hint: str = ""  # how to get the key, said on the page
    oauth: OAuthApp | None = None
    fields: tuple[str, ...] = ()  # what the page asks for (auth key/password/none)
    sensitive: bool = False  # health: the user chooses explicitly what enters the brief
    device: bool = False  # read on the user's PC by the desktop app, never on the server
    mac: bool = False  # only on a Mac
    app: str = ""  # whose OAuth registration it uses (BAIO_OAUTH_CLIENTS), when not its own
    preset: dict = field(default_factory=dict)  # options it always has (an IMAP host)


MICROSOFT_SCOPES = (
    "offline_access", "openid", "email", "profile", "User.Read", "Mail.ReadWrite",
    "Calendars.ReadWrite", "Tasks.ReadWrite", "Files.Read.All", "Contacts.Read",
)  # fmt: skip
GOOGLE_SCOPES = (
    "openid", "email", "profile",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/contacts.readonly",
    "https://www.googleapis.com/auth/tasks",
)  # fmt: skip

CATALOG: dict[str, Connector] = {
    "microsoft": Connector(
        "microsoft", "Microsoft 365", "trabalho", "oauth",
        ("mail", "calendar", "tasks", "files", "contacts"),
        hint="Outlook, Calendário, To Do, OneDrive/SharePoint e contactos, numa só ligação.",
        oauth=OAuthApp(
            "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize",
            "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
            MICROSOFT_SCOPES,
        ),
    ),
    "google": Connector(
        "google", "Google", "trabalho", "oauth",
        ("mail", "calendar", "tasks", "files", "contacts"),
        hint="Gmail, Calendar, Drive, Contacts e Tasks, com um só consentimento.",
        oauth=OAuthApp(
            "https://accounts.google.com/o/oauth2/v2/auth",
            "https://oauth2.googleapis.com/token",
            GOOGLE_SCOPES,
            {"access_type": "offline", "prompt": "consent"},
        ),
    ),
    "microsoft_personal": Connector(
        "microsoft_personal", "Microsoft pessoal", "agenda", "oauth", ("tasks", "calendar"),
        hint="To Do e Calendário da conta Microsoft pessoal (outlook.com, hotmail).",
        oauth=OAuthApp(
            "https://login.microsoftonline.com/consumers/oauth2/v2.0/authorize",
            "https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
            ("offline_access", "openid", "email", "profile", "Tasks.ReadWrite",
             "Calendars.ReadWrite"),
        ),
        app="microsoft",
    ),
    "gmail_imap": Connector(
        "gmail_imap", "Gmail (IMAP)", "correio", "password", ("mail",),
        hint="Com uma palavra-passe de aplicação (Conta Google → Segurança → Palavras-passe de "
        "aplicações).",
        fields=("email", "password"), preset={"host": "imap.gmail.com"},
    ),
    "outlook_imap": Connector(
        "outlook_imap", "Outlook pessoal (IMAP)", "correio", "password", ("mail",),
        hint="outlook.com e hotmail, com uma palavra-passe de aplicação.",
        fields=("email", "password"), preset={"host": "outlook.office365.com"},
    ),
    "imap": Connector(
        "imap", "Email (IMAP)", "correio", "password", ("mail",),
        hint="Qualquer fornecedor com IMAP: o servidor (imap.exemplo.com), o email e a "
        "palavra-passe.",
        fields=("host", "email", "password"),
    ),
    "dropbox": Connector(
        "dropbox", "Dropbox", "notas", "oauth", ("files",),
        hint="Os teus ficheiros; os de texto são lidos por dentro.",
        oauth=OAuthApp(
            "https://www.dropbox.com/oauth2/authorize", "https://api.dropboxapi.com/oauth2/token",
            ("account_info.read", "files.metadata.read", "files.content.read"),
            {"token_access_type": "offline"},
        ),
    ),
    "notion": Connector(
        "notion", "Notion", "notas", "key", ("notes",),
        hint="Cria uma integração interna em notion.so/my-integrations, partilha com ela as "
        "páginas e cola aqui o token.",
        fields=("token",),
    ),
    "granola": Connector(
        "granola", "Granola", "notas", "key", ("notes",),
        hint="Notas de reuniões: a chave em Granola → Settings → API (planos Business).",
        fields=("key",),
    ),
    "obsidian": Connector(
        "obsidian", "Obsidian", "notas", "device", ("notes",),
        hint="Um cofre (pasta) no teu PC, lido pela app de desktop.", device=True,
    ),
    "apple_notes": Connector(
        "apple_notes", "Apple Notes", "notas", "device", ("notes",),
        hint="No Mac, pela app de desktop (precisa de acesso total ao disco).",
        device=True, mac=True,
    ),
    "apple_calendar": Connector(
        "apple_calendar", "Calendário Apple", "agenda", "device", ("calendar",),
        hint="No Mac, pela app de desktop.", device=True, mac=True,
    ),
    "apple_contacts": Connector(
        "apple_contacts", "Contactos Apple", "agenda", "device", ("contacts",),
        hint="No Mac, pela app de desktop.", device=True, mac=True,
    ),
    "slack": Connector(
        "slack", "Slack", "mensagens", "key", ("messages",),
        hint="Um token de utilizador (xoxp-…) de uma app Slack tua, com channels:history, "
        "im:history, users:read.",
        fields=("token",),
    ),
    "whatsapp": Connector(
        "whatsapp", "WhatsApp", "mensagens", "device", ("messages",),
        hint="As conversas que exportares (Conversa → Exportar) para uma pasta do teu PC.",
        device=True,
    ),
    "imessage": Connector(
        "imessage", "iMessage", "mensagens", "device", ("messages",),
        hint="No Mac, pela app de desktop (precisa de acesso total ao disco).",
        device=True, mac=True,
    ),
    "github": Connector(
        "github", "GitHub", "mensagens", "key", ("notifications",),
        hint="Um token pessoal (github.com/settings/tokens) com notifications.",
        fields=("token",),
    ),
    "apple_health": Connector(
        "apple_health", "Apple Health", "saude", "device", ("health",),
        hint="A exportação do iPhone (Saúde → Exportar), lida no teu PC.",
        device=True, sensitive=True,
    ),
    "oura": Connector(
        "oura", "Oura", "saude", "key", ("health",),
        hint="Sono e prontidão: um token pessoal em cloud.ouraring.com/personal-access-tokens.",
        fields=("token",), sensitive=True,
    ),
    "strava": Connector(
        "strava", "Strava", "saude", "oauth", ("health",), hint="Os teus treinos.",
        oauth=OAuthApp(
            "https://www.strava.com/oauth/authorize", "https://www.strava.com/oauth/token",
            ("read", "activity:read_all"), {"approval_prompt": "auto"}, pkce=False, sep=",",
        ),
        sensitive=True,
    ),
    "spotify": Connector(
        "spotify", "Spotify", "musica", "oauth", ("music",), hint="O que ouviste.",
        oauth=OAuthApp(
            "https://accounts.spotify.com/authorize", "https://accounts.spotify.com/api/token",
            ("user-read-recently-played", "user-read-email"), basic=True,
        ),
    ),
    "apple_music": Connector(
        "apple_music", "Apple Music", "musica", "device", ("music",),
        hint="No Mac, pela app de desktop.", device=True, mac=True,
    ),
    "rss": Connector(
        "rss", "Notícias (RSS)", "mundo", "none", ("news",),
        hint="Os endereços RSS ou Atom das fontes que escolheres, um por linha.",
        fields=("feeds",),
    ),
    "hackernews": Connector(
        "hackernews", "Hacker News", "mundo", "none", ("news",), hint="As 30 do topo."
    ),
}  # fmt: skip

# what each source holds, for the tools and the brief
KINDS = {
    "mail": "email", "calendar": "event", "tasks": "task", "files": "file",
    "contacts": "contact", "messages": "message", "notes": "note", "health": "health",
    "music": "track", "news": "news", "notifications": "notification",
}  # fmt: skip
