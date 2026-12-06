"""GitHub notifications (OpenJarvis' github_notifications.py): what is unread, with a link
to the page (not the API). All of them each time: the ones read on GitHub disappear.

    api(secret, options) / check(secret, options) -> login / fetch(api, "notifications", _)
"""

from src.connectors.http import Api, Doc, Page, when

BASE = "https://api.github.com"
HEAD = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def api(secret: dict, options: dict | None = None) -> Api:
    return Api(secret.get("token", ""), BASE, HEAD)


async def check(secret: dict, options: dict) -> None:
    options["user"] = (await api(secret).get("/user")).get("login", "")


def page_url(url: str) -> str:
    """https://api.github.com/repos/o/r/pulls/1 -> https://github.com/o/r/pull/1"""
    if not url:
        return ""
    url = url.replace("https://api.github.com/repos/", "https://github.com/")
    return url.replace("/pulls/", "/pull/")


def notification(n: dict) -> Doc:
    subject, repo = n.get("subject") or {}, (n.get("repository") or {}).get("full_name", "")
    return Doc(
        ref=n["id"], kind="notification", title=subject.get("title", ""),
        body=f"{subject.get('type', '')} em {repo} ({n.get('reason', '')})", who=repo,
        at=when(n.get("updated_at")), url=page_url(subject.get("url", "")),
        meta={"reason": n.get("reason", ""), "type": subject.get("type", "")},
        important=n.get("reason") in ("review_requested", "mention", "assign"),
    )  # fmt: skip


async def fetch(api: Api, source: str, cursor: str | None) -> Page:
    found = await api.request("GET", "/notifications", params={"per_page": 50})
    return Page([notification(n) for n in found or []], full=True)
