"""OAuth sign-in for a connector (authorisation code, with PKCE): the page goes to the
service, the user agrees, the service comes back to /connectors/oauth/callback with a
code, which becomes tokens, sealed in the account. Refreshed before they expire.

    start(settings, user_id, name, back) -> the service's address to send the browser to
    finish(settings, state, code)        -> (user_id, name, tokens, back)
    access_token(settings, account)      -> a valid access token (refreshed when needed)

The state is signed (the JWT secret) and carries who asked, the PKCE verifier and where
to go back: nothing kept on the server between the two steps.
"""

import base64
import datetime as dt
import hashlib
import json
import secrets
import time
import uuid
from urllib.parse import urlencode

import jwt

from src.connectors import http
from src.connectors.catalog import CATALOG
from src.connectors.models import ConnectorAccount
from src.core.config import Settings
from src.core.security import _jwt_secret, seal, unseal

STATE_MINUTES = 10
EARLY = 120  # seconds before expiry when a token is refreshed


def redirect_uri(settings: Settings) -> str:
    return settings.public_url.rstrip("/") + "/api/connectors/oauth/callback"


def client_of(settings: Settings, name: str) -> dict[str, str]:
    app = settings.oauth_clients.get(CATALOG[name].app or name) or {}
    if not app.get("id"):
        raise http.ConnectorError(
            f"o administrador ainda não registou a aplicação de {CATALOG[name].title} "
            f"(BAIO_OAUTH_CLIENTS.{CATALOG[name].app or name})"
        )
    return app


def _endpoint(url: str, app: dict) -> str:
    return url.replace("{tenant}", app.get("tenant") or "common")


def start(settings: Settings, user_id: uuid.UUID, name: str, back: str = "") -> str:
    spec = CATALOG[name].oauth
    if spec is None:
        raise http.ConnectorError("este conector não se liga por OAuth")
    app = client_of(settings, name)
    verifier = secrets.token_urlsafe(48)
    state = jwt.encode(
        {
            "sub": str(user_id), "c": name, "v": verifier, "b": back[:200],
            "exp": int(time.time()) + STATE_MINUTES * 60, "kind": "oauth",
        },
        _jwt_secret(settings), algorithm="HS256",
    )  # fmt: skip
    params = {
        "client_id": app["id"],
        "response_type": "code",
        "redirect_uri": redirect_uri(settings),
        "scope": spec.sep.join(spec.scopes),
        "state": state,
        **spec.extra,
    }
    if spec.pkce:
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        params |= {
            "code_challenge": challenge.decode().rstrip("="),
            "code_challenge_method": "S256",
        }
    return f"{_endpoint(spec.authorize, app)}?{urlencode(params)}"


def read_state(settings: Settings, state: str) -> dict:
    try:
        claims = jwt.decode(state, _jwt_secret(settings), algorithms=["HS256"])
    except jwt.PyJWTError as e:
        raise http.ConnectorError("o pedido de ligação expirou: tenta outra vez") from e
    if claims.get("kind") != "oauth" or claims.get("c") not in CATALOG:
        raise http.ConnectorError("pedido de ligação inválido")
    return claims


async def _token_request(settings: Settings, name: str, data: dict) -> dict:
    spec, app = CATALOG[name].oauth, client_of(settings, name)
    assert spec is not None
    headers = {"Accept": "application/json"}
    if spec.basic:
        pair = base64.b64encode(f"{app['id']}:{app.get('secret', '')}".encode()).decode()
        headers["Authorization"] = f"Basic {pair}"
    else:
        data = {**data, "client_id": app["id"]}
        if app.get("secret"):
            data["client_secret"] = app["secret"]
    async with http.client() as c:
        r = await c.post(_endpoint(spec.token, app), data=data, headers=headers)
    body = r.json() if r.content else {}
    if r.status_code >= 400 or "access_token" not in body:
        if body.get("error") == "invalid_grant":
            raise http.Reconnect("a autorização foi retirada ou expirou: liga a conta de novo")
        raise http.ConnectorError(
            f"o serviço recusou a ligação: {body.get('error', r.status_code)}"
        )
    return body


def _tokens(body: dict, old: dict | None = None) -> dict:
    return {
        "access_token": body["access_token"],
        "refresh_token": body.get("refresh_token") or (old or {}).get("refresh_token", ""),
        "expires_at": int(time.time()) + int(body.get("expires_in") or 3600),
        "id_token": body.get("id_token", ""),
    }


async def finish(settings: Settings, state: str, code: str) -> tuple[uuid.UUID, str, dict, str]:
    claims = read_state(settings, state)
    spec = CATALOG[claims["c"]].oauth
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri(settings),
    }
    if spec and spec.pkce:
        data["code_verifier"] = claims["v"]
    body = await _token_request(settings, claims["c"], data)
    return uuid.UUID(claims["sub"]), claims["c"], _tokens(body), claims.get("b", "")


def label_of(tokens: dict) -> str:
    """The account's email, from the OpenID token (not checked: only shown to its owner)."""
    try:
        claims = jwt.decode(tokens.get("id_token") or "", options={"verify_signature": False})
    except jwt.PyJWTError:
        return ""
    return str(claims.get("email") or claims.get("preferred_username") or "")[:200]


def secret_of(settings: Settings, account: ConnectorAccount) -> dict:
    data = unseal(settings, account.secret)
    if data is None:
        raise http.Reconnect("as credenciais já não se leem: liga a conta de novo")
    return json.loads(data)


async def access_token(settings: Settings, account: ConnectorAccount) -> str:
    """A valid token; refreshed (and sealed again in the account) when near its end."""
    tokens = secret_of(settings, account)
    if tokens.get("expires_at", 0) - EARLY > time.time() or not tokens.get("refresh_token"):
        return tokens["access_token"]
    body = await _token_request(
        settings, account.connector,
        {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]},
    )  # fmt: skip
    tokens = _tokens(body, tokens)
    account.secret = seal(settings, json.dumps(tokens))
    return tokens["access_token"]


def expires(tokens: dict) -> dt.datetime:
    return dt.datetime.fromtimestamp(tokens.get("expires_at", 0), dt.UTC)
