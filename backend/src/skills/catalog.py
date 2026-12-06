"""Ready-made procedures shipped with the BAIO (the idea of OpenJarvis' meeting-prep and
inbox-triager templates, as procedures the agent follows with our tools, each action
still asking for the user's yes). They are the organisation's: signed at start-up, seen
by everyone, switched off by each user on O meu agente if they don't want them.

    ensure_catalog(settings)   at start-up: the missing ones are written, the old ones updated
"""

import logging

from src.core.config import Settings
from src.core.database import get_sessionmaker
from src.skills.enums import SkillOrigin, SkillScope

log = logging.getLogger(__name__)

CATALOG = [
    {
        "name": "Preparar reunião",
        "description": (
            "Quando o utilizador pede para preparar uma reunião (a próxima, ou uma com alguém)"
        ),
        "body": """1. Encontra a reunião com my_agenda (hoje, ou o dia que ele disser);
   se houver várias, pergunta qual.
2. Abre-a com my_item: hora, local ou ligação, quem vem, a descrição.
3. Para cada pessoa que vem, procura o último email com ela:
   search_my_data(query=assunto da reunião, person=nome, source=mail).
4. Procura os documentos ligados ao assunto: search_my_data(query=assunto,
   source=files).
5. Se houver notas ou memória sobre o tema (search_history, a memória), junta o
   essencial.
6. Escreve a preparação: objetivo da reunião, quem vem e o último contacto com cada um,
   os documentos (com ligação), três pontos a levar, perguntas a fazer.
7. Se ele quiser, guarda-a num ficheiro (write_file) ou deixa um lembrete 10 minutos
   antes (remind_me).
Responder ao convite (accept_meeting) só se ele pedir, e sempre com o sim dele.""",
    },
    {
        "name": "Triagem do email",
        "description": (
            "Quando o utilizador pede para arrumar, triar ou rever o email por responder"
        ),
        "body": """1. Lê os emails por ler com my_inbox(filter=unread); os importantes primeiro
   (my_inbox(filter=important)).
2. Para cada um, decide: responder (precisa dele), delegar (é de outra pessoa), arquivar
   (só informação) ou ignorar (publicidade).
3. Para os de responder, lê o email inteiro (my_item) e propõe uma resposta curta.
4. Mostra a lista agrupada: Responder, Delegar (a quem), Arquivar, com uma linha por
   email (quem, assunto, porquê).
5. Pergunta quais respostas quer deixar nos rascunhos; para cada uma usa draft_reply,
   que pede o sim dele.
Nunca envia nada: as respostas ficam nos rascunhos para ele rever e enviar.""",
    },
]


async def ensure_catalog(settings: Settings) -> int:
    from src.skills.repositories import SkillRepository
    from src.skills.services import new_skill, slug_of, write_version

    added = 0
    async with get_sessionmaker()() as db:
        repo = SkillRepository(db)
        for entry in CATALOG:
            existing = await repo.org(slug_of(entry["name"]))
            if existing is None:
                await new_skill(
                    db, settings, None, SkillScope.ORG, SkillOrigin.CATALOG,
                    entry["name"], entry["description"], entry["body"],
                )  # fmt: skip
                added += 1
            elif (
                existing.origin == SkillOrigin.CATALOG
                and existing.description != entry["description"]
            ):
                await write_version(
                    db, settings, existing, entry["name"], entry["description"], entry["body"], None
                )
        await db.commit()
    return added
