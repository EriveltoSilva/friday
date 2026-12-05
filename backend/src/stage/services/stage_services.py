"""What the stage builds its ring and orbs from."""

from src.core.config import Settings
from src.stage.schemas import OrbSummary, StageConfigResponse
from src.stage.services import desktop_services


def stage_config(settings: Settings) -> StageConfigResponse:
    """Orb i is notes folder i (GET /tree?orb=i); then the media orb, the file
    explorer (GET /fs/...), voice when Gemini is keyed and, where it works,
    desktop control."""
    orbs = [OrbSummary(title=n.title, kind="notes") for n in settings.notes]
    orbs.append(OrbSummary(title="Props", kind="media"))
    orbs.append(OrbSummary(title="Ficheiros", kind="files"))
    if settings.gemini_api_key:
        orbs.append(OrbSummary(title="Voz", kind="voice"))
    if not desktop_services.unavailable_reason(settings):
        orbs.append(OrbSummary(title="Computador", kind="desktop"))
    return StageConfigResponse(name=settings.name, orbs=orbs)
