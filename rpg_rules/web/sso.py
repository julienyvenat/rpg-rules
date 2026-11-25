"""Sessions opaques du service (SSO du hub, identity-v1), copiées de rpg-codex selon la convention de la plateforme
(« copied into each service, no shared runtime ») et réduites à la page d'administration du gardien des règles.

Flux Authorization Code + PKCE S256 vers le hub ; le jeton reste côté serveur ; le navigateur ne reçoit qu'un
cookie opaque `__Host-rpg-session` (`rpg-rules-dev-session` en développement). Le client UI `rules` doit être
déclaré dans le hub avec l'URI de retour `<RULES_UI_ORIGIN>/auth/callback`.
"""
import base64
from contextlib import contextmanager
import hashlib
from html import escape
import json
import os
import re
import secrets
import sqlite3
import stat
from time import time
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

from fastapi import HTTPException, Request
import httpx
from starlette.responses import HTMLResponse, RedirectResponse, Response

DEFAULT_DESTINATION = "/admin/translations"


def origin(value, development):
    try:
        url = urlsplit(value)
        url.port
    except ValueError:
        raise ValueError("Invalid SSO origin") from None
    if (not url.hostname or not re.fullmatch(r"[a-zA-Z0-9.:-]+", url.hostname) or any(c.isspace() for c in value) or url.username
            or url.password or url.query or url.fragment or url.path not in ("", "/")
            or url.scheme != "https" and not (development and url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1"))):
        raise ValueError("Invalid SSO origin")
    return value.rstrip("/")


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def csrf(value):
    return digest("csrf:" + value)


def destination(value):
    """Seules les pages d'administration connues peuvent être reprises ; jamais les routes d'authentification ou d'API."""
    if value in ("", "/"):
        return DEFAULT_DESTINATION
    if not isinstance(value, str) or len(value) > 2048 or "\\" in value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise HTTPException(422)
    try:
        parsed = urlsplit(value)
    except ValueError:
        raise HTTPException(422) from None
    if parsed.scheme or parsed.netloc or parsed.fragment or "%" in parsed.path:
        raise HTTPException(422)
    if not re.fullmatch(r"/admin/translations(?:/[1-9][0-9]{0,11})?", parsed.path):
        raise HTTPException(422)
    try:
        pairs = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True, max_num_fields=8) if parsed.query else {}
        if any(k not in {"lang", "status", "offset", "edition"} or len(v) != 1 or any(ord(c) < 32 or ord(c) == 127 for c in v[0])
               for k, v in pairs.items()):
            raise ValueError()
    except ValueError:
        raise HTTPException(422) from None
    return parsed.path + ("?" + urlencode({k: v[0] for k, v in pairs.items()}) if pairs else "")


HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
           "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"}


class SSOClient:
    def __init__(self, settings, identity, *, transport=None):
        self.settings, self.identity, self.transport = settings, identity, transport
        self.development = settings.development
        self.ui_origin = origin(settings.ui_origin, settings.development)
        self.hub_origin = origin(settings.hub_origin, settings.development)
        self.cookie = "rpg-rules-dev-session" if settings.development else "__Host-rpg-session"
        self.csrf_cookie = "rpg-rules-dev-login" if settings.development else "__Host-rpg-login"
        self.callback_url = self.ui_origin + "/auth/callback"
        settings.state_dir.mkdir(parents=True, exist_ok=True)
        self.database = settings.state_dir / "sso.sqlite"
        fd = os.open(self.database, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                raise ValueError("Invalid SSO session database")
        finally:
            os.close(fd)
        with self.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS pending (state TEXT PRIMARY KEY, browser TEXT NOT NULL, verifier TEXT NOT NULL, expires REAL NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS sessions (browser TEXT PRIMARY KEY, token TEXT NOT NULL, expires REAL NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS pending_destinations (state TEXT PRIMARY KEY, destination TEXT NOT NULL)")

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.database, timeout=5)
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def begin(self, return_to="/"):
        target = destination(return_to)
        browser, state, verifier = [secrets.token_urlsafe(32) for _ in range(3)]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        with self.db() as db:
            db.execute("DELETE FROM pending WHERE expires <= ?", (time(),))
            db.execute("DELETE FROM pending_destinations WHERE state NOT IN (SELECT state FROM pending)")
            db.execute("DELETE FROM sessions WHERE expires <= ?", (time(),))
            if db.execute("SELECT COUNT(*) FROM pending").fetchone()[0] >= 1000:
                raise HTTPException(503)
            db.execute("INSERT INTO pending VALUES (?, ?, ?, ?)", (digest(state), digest(browser), verifier, time() + 300))
            db.execute("INSERT INTO pending_destinations (state, destination) VALUES (?, ?)", (digest(state), target))
        url = self.hub_origin + "/oauth/authorize?" + urlencode({"client_id": "rules", "redirect_uri": self.callback_url, "state": state,
                                                                  "code_challenge": challenge, "code_challenge_method": "S256"})
        return browser, url

    def callback(self, browser, state, code, request_id):
        if not browser or not 32 <= len(state) <= 128 or not 32 <= len(code) <= 128:
            raise HTTPException(403)
        with self.db() as db:
            record = db.execute("SELECT browser, verifier, expires FROM pending WHERE state = ?", (digest(state),)).fetchone()
            target_row = db.execute("SELECT destination FROM pending_destinations WHERE state = ?", (digest(state),)).fetchone()
            if record is None or record[2] <= time() or not secrets.compare_digest(record[0], digest(browser)):
                raise HTTPException(403)
            target = destination(target_row[0] if target_row else "/")
            # Consommé avant l'échange réseau : toute nouvelle tentative doit recommencer la connexion.
            db.execute("DELETE FROM pending WHERE state = ?", (digest(state),))
            db.execute("DELETE FROM pending_destinations WHERE state = ?", (digest(state),))
        try:
            with httpx.Client(timeout=5, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                with client.stream("POST", self.hub_origin + "/oauth/token",
                                   json={"client_id": "rules", "redirect_uri": self.callback_url, "code": code, "code_verifier": record[1]},
                                   headers={"X-Request-ID": request_id}) as response:
                    if response.status_code != 200:
                        raise HTTPException(403 if response.status_code < 500 else 503)
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > 32768:
                            raise ValueError()
            result = json.loads(raw)
            token = result["access_token"]
            if result["token_type"] != "Bearer":
                raise ValueError()
            claims = self.identity.verify(token)
            if claims["token_use"] != "user":
                raise ValueError()
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503) from None
        cookie = secrets.token_urlsafe(32)
        with self.db() as db:
            db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (digest(cookie), token, claims["exp"]))
        return cookie, target

    def principal(self, cookie):
        """Principal de la session (rôle gardien compris) ; 401 si absente ou expirée."""
        if not cookie:
            raise HTTPException(401)
        with self.db() as db:
            row = db.execute("SELECT token, expires FROM sessions WHERE browser = ?", (digest(cookie),)).fetchone()
        if row is None or row[1] <= time():
            raise HTTPException(401)
        try:
            return self.identity.principal(row[0])
        except Exception:
            raise HTTPException(401) from None

    def logout(self, cookie):
        with self.db() as db:
            db.execute("DELETE FROM sessions WHERE browser = ?", (digest(cookie),))


async def form_fields(request, allowed, max_bytes=65536):
    """Formulaire urlencodé lu sans dépendance supplémentaire, borné en taille ; champs inconnus refusés."""
    if request.headers.get("Content-Type", "").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(422)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > max_bytes:
            raise HTTPException(422)
    try:
        values = parse_qs(raw.decode(), keep_blank_values=True, strict_parsing=bool(raw), max_num_fields=len(allowed))
        if not set(values) <= set(allowed) or any(len(v) != 1 for v in values.values()):
            raise ValueError()
    except Exception:
        raise HTTPException(422) from None
    return {k: v[0] for k, v in values.items()}


def login_redirect(request):
    target = request.url.path + ("?" + request.url.query if request.url.query else "")
    return RedirectResponse("/auth/login?" + urlencode({"return_to": destination(target)}), 303, headers=HEADERS)


def register_sso(app, settings, identity, *, transport=None):
    store = SSOClient(settings, identity, transport=transport)
    app.state.sso = store

    def set_cookie(response, name, value, age):
        response.set_cookie(name, value, max_age=age, httponly=True, secure=not store.development, samesite="lax", path="/")

    def page(title, body, status=200):
        return HTMLResponse('<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                            '<link rel="stylesheet" href="/static/rules.css"><title>' + escape(title) + ' · rpg-rules</title></head><body><main><h1>'
                            + escape(title) + '</h1>' + body + '</main></body></html>', status_code=status, headers=HEADERS)

    def check_origin(request):
        if request.headers.get("Origin") != store.ui_origin:
            raise HTTPException(403)

    @app.get("/auth/login", include_in_schema=False)
    def automatic_login(request: Request, return_to: str = "/"):
        if set(request.query_params) - {"return_to"} or len(request.query_params.getlist("return_to")) > 1:
            raise HTTPException(422)
        pending, url = store.begin(return_to)
        response = RedirectResponse(url, 303, headers=HEADERS)
        set_cookie(response, store.cookie, pending, 300)
        return response

    @app.get("/auth/callback", include_in_schema=False)
    def callback(request: Request, state: str, code: str):
        if set(request.query_params) != {"state", "code"} or any(len(request.query_params.getlist(k)) != 1 for k in request.query_params):
            raise HTTPException(422)
        try:
            cookie, target = store.callback(request.cookies.get(store.cookie), state, code, getattr(request.state, "request_id", str(uuid4())))
        except HTTPException as exc:
            return page("Connexion interrompue", '<p>La connexion n’a pas abouti.</p><p><a href="/auth/login">Réessayer la connexion</a></p>', exc.status_code)
        response = RedirectResponse(target, 303, headers=HEADERS)
        set_cookie(response, store.cookie, cookie, 900)
        return response

    @app.post("/auth/logout", include_in_schema=False)
    async def logout(request: Request):
        check_origin(request)
        cookie = request.cookies.get(store.cookie, "")
        form = await form_fields(request, {"csrf_token"})
        if not cookie or not secrets.compare_digest(csrf(cookie), form.get("csrf_token", "")):
            raise HTTPException(403)
        store.logout(cookie)
        response = RedirectResponse("/", 303, headers=HEADERS)
        response.delete_cookie(store.cookie, path="/", secure=not store.development, httponly=True, samesite="lax")
        return response

    return store
