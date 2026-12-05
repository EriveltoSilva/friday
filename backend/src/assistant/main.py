"""The assistant's HTTP server.

Run: `docker compose up -d` (the database), then `uv run assistant`.

The web app (frontend/) uses /auth and /chats; the stage, /presence, /tree,
/media, /board and /voice the rest.
"""

from typing import Annotated

import uvicorn
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

from assistant import auth, board, chat, desktop, files, media, notes, presence, voice
from assistant.config import Settings, get_settings
from assistant.db import migrate

app = FastAPI(title="Assistant")
app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(presence.router)
app.include_router(notes.router)
app.include_router(media.router)
app.include_router(board.router)
app.include_router(files.router)
app.include_router(desktop.router)
app.include_router(voice.router)


@app.get("/", include_in_schema=False)
def index() -> RedirectResponse:
    return RedirectResponse("/stage.html")


@app.get("/stage.html", include_in_schema=False)
def stage(settings: Annotated[Settings, Depends(get_settings)]) -> FileResponse:
    page = settings.frontend_dir.expanduser().resolve() / "stage.html"
    if not page.is_file():
        raise HTTPException(404, f"stage.html not found in {page.parent}")
    # no-store: a plain reload always gets the current page
    return FileResponse(page, headers={"Cache-Control": "no-store"})


@app.get("/config")
def get_config(settings: Annotated[Settings, Depends(get_settings)]) -> dict:
    """What stage.html builds the ring and its orbs from.

    Orb i is notes folder i (GET /tree?orb=i); then the media orb, the
    file explorer (GET /fs/...) and, where it works, desktop control.
    """
    orbs = [{"title": n.title, "kind": "notes"} for n in settings.notes]
    orbs.append({"title": "Props", "kind": "media"})
    orbs.append({"title": "Ficheiros", "kind": "files"})
    if settings.gemini_api_key:
        orbs.append({"title": "Voz", "kind": "voice"})
    if not desktop.unavailable_reason(settings):
        orbs.append({"title": "Computador", "kind": "desktop"})
    return {"name": settings.name, "orbs": orbs}


def run() -> None:
    settings = get_settings()
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    migrate()
    auth.ensure_admin(settings)
    print(f"{settings.name} up: http://{settings.host}:{settings.port}/stage.html")
    uvicorn.run(app, host=settings.host, port=settings.port)
