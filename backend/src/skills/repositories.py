import hashlib
import re
import unicodedata
import uuid

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import Settings
from src.core.database import utcnow
from src.core.security import signed
from src.skills.enums import ProposalKind, ProposalStatus, SkillScope, SkillStatus
from src.skills.models import Skill, SkillProposal, SkillUsage, SkillVersion

MAX_SKILLS = 60  # personal ones per user
MAX_BODY = 6000
INDEX_SIZE = 30  # skills in the agent's index, the most used first


def slug_of(name: str) -> str:
    """A name -> its slug: lower case, a-z 0-9 and dashes, at most 48 characters."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:48].strip("-")


def digest(name: str, description: str, body: str) -> str:
    return hashlib.sha256(f"{name}\n{description}\n{body}".encode()).hexdigest()


class SkillRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, skill_id: uuid.UUID) -> Skill | None:
        return await self.db.get(Skill, skill_id)

    async def personal(self, user_id: uuid.UUID, slug: str) -> Skill | None:
        return await self.db.scalar(
            select(Skill).where(
                Skill.scope == SkillScope.PERSONAL,
                Skill.owner_user_id == user_id,
                Skill.slug == slug,
            )
        )

    async def org(self, slug: str) -> Skill | None:
        return await self.db.scalar(
            select(Skill).where(Skill.scope == SkillScope.ORG, Skill.slug == slug)
        )

    async def mine(self, user_id: uuid.UUID, status: str | None = None) -> list[Skill]:
        q = select(Skill).where(Skill.scope == SkillScope.PERSONAL, Skill.owner_user_id == user_id)
        if status:
            q = q.where(Skill.status == status)
        return list((await self.db.scalars(q.order_by(Skill.updated_at.desc()))).all())

    async def count_mine(self, user_id: uuid.UUID) -> int:
        return len(await self.mine(user_id))

    async def all_org(self) -> list[Skill]:
        q = select(Skill).where(Skill.scope == SkillScope.ORG).order_by(Skill.name)
        return list((await self.db.scalars(q)).all())

    async def version(self, skill: Skill, number: int | None = None) -> SkillVersion | None:
        return await self.db.scalar(
            select(SkillVersion).where(
                SkillVersion.skill_id == skill.id,
                SkillVersion.number == (number or skill.current_version),
            )
        )

    async def versions(self, skill_id: uuid.UUID) -> list[SkillVersion]:
        q = select(SkillVersion).where(SkillVersion.skill_id == skill_id)
        return list((await self.db.scalars(q.order_by(SkillVersion.number.desc()))).all())

    def add(self, row: Skill | SkillVersion | SkillUsage) -> None:
        self.db.add(row)

    async def delete(self, skill: Skill) -> None:
        await self.db.delete(skill)

    async def usable(
        self, settings: Settings, user_id: uuid.UUID
    ) -> list[tuple[Skill, SkillVersion]]:
        """The skills the agent may follow for this user: their active ones, and the
        organisation's whose current version carries a valid signature. A personal one
        hides the organisation's with the same slug."""
        q = (
            select(Skill, SkillVersion)
            .join(
                SkillVersion,
                (SkillVersion.skill_id == Skill.id)
                & (SkillVersion.number == Skill.current_version),
            )
            .where(
                Skill.status == SkillStatus.ACTIVE,
                or_(
                    Skill.scope == SkillScope.ORG,
                    (Skill.scope == SkillScope.PERSONAL) & (Skill.owner_user_id == user_id),
                ),
            )
            .order_by(Skill.uses.desc(), Skill.updated_at.desc())
        )
        out: dict[str, tuple[Skill, SkillVersion]] = {}
        off = set(await self.switched_off(user_id))
        for skill, version in (await self.db.execute(q)).all():
            if skill.slug in off:
                continue  # the user switched it off on O meu agente: the agent doesn't see it
            if skill.scope == SkillScope.ORG and not signed(
                settings, version.sha256, version.signature
            ):
                continue  # an organisation skill only counts when an administrator signed it
            if skill.slug not in out or skill.scope == SkillScope.PERSONAL:
                out[skill.slug] = (skill, version)
        return list(out.values())

    async def switched_off(self, user_id: uuid.UUID) -> list[str]:
        """The procedures the user switched off (settings skills_off, by slug)."""
        from src.identity.repositories import SettingsRepository

        data = await SettingsRepository(self.db).data(user_id)
        return list((data or {}).get("skills_off") or [])

    async def index(self, settings: Settings, user_id: uuid.UUID) -> list[tuple[str, str]]:
        """(slug, "When…") of the skills the agent may follow, the most used first."""
        usable = await self.usable(settings, user_id)
        return [(s.slug, v.description) for s, v in usable[:INDEX_SIZE]]

    async def find_usable(
        self, settings: Settings, user_id: uuid.UUID, name: str
    ) -> tuple[Skill, SkillVersion] | None:
        slug = slug_of(name)
        return next(
            ((s, v) for s, v in await self.usable(settings, user_id) if s.slug == slug), None
        )

    async def used(self, skill: Skill) -> None:
        await self.db.execute(
            update(Skill)
            .where(Skill.id == skill.id)
            .values(uses=Skill.uses + 1, last_used_at=utcnow())
        )

    async def finish_usage(self, run_id: uuid.UUID, outcome: str) -> None:
        await self.db.execute(
            update(SkillUsage).where(SkillUsage.run_id == run_id).values(outcome=outcome)
        )


class ProposalRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, proposal_id: uuid.UUID) -> SkillProposal | None:
        return await self.db.get(SkillProposal, proposal_id)

    def add(self, proposal: SkillProposal) -> None:
        self.db.add(proposal)

    async def expire(self) -> None:
        await self.db.execute(
            update(SkillProposal)
            .where(
                SkillProposal.status == ProposalStatus.PENDING,
                SkillProposal.expires_at < utcnow(),
            )
            .values(status=ProposalStatus.EXPIRED)
        )

    async def pending(
        self, user_id: uuid.UUID, chat_id: uuid.UUID | None = None
    ) -> list[SkillProposal]:
        """What the agent learned and waits for this user's yes (not the organisation's)."""
        q = select(SkillProposal).where(
            SkillProposal.user_id == user_id,
            SkillProposal.status == ProposalStatus.PENDING,
            SkillProposal.kind != ProposalKind.ORG,
        )
        if chat_id:
            q = q.where(SkillProposal.chat_id == chat_id)
        return list((await self.db.scalars(q.order_by(SkillProposal.created_at))).all())

    async def org_queue(self) -> list[SkillProposal]:
        q = select(SkillProposal).where(
            SkillProposal.kind == ProposalKind.ORG,
            SkillProposal.status == ProposalStatus.PENDING,
        )
        return list((await self.db.scalars(q.order_by(SkillProposal.created_at))).all())

    async def org_pending_for(self, skill_id: uuid.UUID) -> SkillProposal | None:
        return await self.db.scalar(
            select(SkillProposal).where(
                SkillProposal.kind == ProposalKind.ORG,
                SkillProposal.status == ProposalStatus.PENDING,
                SkillProposal.target_skill_id == skill_id,
            )
        )
