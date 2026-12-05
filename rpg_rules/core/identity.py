"""Identité plateforme (identity-v1) pour les écritures de rpg-rules : jetons du hub vérifiés par rpg-kit.

La lecture des règles et la résolution restent publiques. Seules la file de traduction (lot 7) et sa page
d'administration exigent un jeton d'audience `rpg-rules` portant le scope `rules:write` :
- un **traducteur** est un service listé dans `RULES_TRANSLATORS` (`service/gm-agents` par défaut) ;
- un **gardien des règles** est un utilisateur listé dans `RULES_GUARDIANS` (attribué par Julien, lui seul au départ).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic

from rpg_rules.core.observability import bind

WRITE_SCOPE = "rules:write"
DEFAULT_ISSUER = "https://hub.jdr.yvenat.eu"


class Unauthorized(Exception):
    """Jeton absent, invalide ou expiré (401)."""


class Forbidden(Exception):
    """Jeton valide sans le rôle ou le scope requis (403)."""


def subjects(value):
    return frozenset(s.strip() for s in (value or "").split(",") if s.strip())


def flag(value):
    return (value or "").strip().lower() in ("1", "true", "yes")


@dataclass(frozen=True)
class SecuritySettings:
    issuer: str = DEFAULT_ISSUER
    jwks_url: str | None = None
    jwks_file: Path | None = None
    development: bool = False
    guardians: frozenset[str] = field(default_factory=frozenset)
    translators: frozenset[str] = frozenset({"service/gm-agents"})
    ui_origin: str = "https://rules.jdr.yvenat.eu"
    hub_origin: str = DEFAULT_ISSUER
    state_dir: Path = Path(".cache/state")

    @classmethod
    def from_env(cls, state_dir: Path | None = None, env=os.environ):
        issuer = env.get("RULES_ISSUER", DEFAULT_ISSUER)
        jwks_file = env.get("RULES_JWKS_FILE")
        return cls(issuer=issuer, jwks_url=None if jwks_file else env.get("RULES_JWKS_URL", issuer.rstrip("/") + "/.well-known/jwks.json"),
                   jwks_file=Path(jwks_file) if jwks_file else None, development=flag(env.get("RULES_DEVELOPMENT")),
                   guardians=subjects(env.get("RULES_GUARDIANS")),
                   translators=subjects(env.get("RULES_TRANSLATORS", "service/gm-agents")),
                   ui_origin=env.get("RULES_UI_ORIGIN", "https://rules.jdr.yvenat.eu"),
                   hub_origin=env.get("RULES_HUB_ORIGIN", issuer),
                   state_dir=Path(env.get("RULES_STATE_DIR") or state_dir or ".cache/state"))


@dataclass(frozen=True)
class Principal:
    sub: str
    token_use: str
    scopes: frozenset[str]
    guardian: bool
    translator: bool

    def require_write(self):
        if WRITE_SCOPE not in self.scopes:
            raise Forbidden("Missing scope")
        return self


class Identity:
    def __init__(self, settings: SecuritySettings, *, transport=None, clock=monotonic):
        from rpg_kit.jwks import JwksCache
        if settings.jwks_file and not settings.development:
            raise ValueError("File JWKS requires development mode")
        self.settings = settings
        self.cache = JwksCache(None if settings.jwks_file else settings.jwks_url, file=settings.jwks_file,
                               development=settings.development, transport=transport, clock=clock)

    def verify(self, token: str) -> dict:
        try:
            return self.cache.verify(token, issuer=self.settings.issuer, audience="rpg-rules")
        except Exception:
            raise Unauthorized("Invalid identity") from None

    def principal(self, token: str | None) -> Principal:
        if not token:
            raise Unauthorized("Missing token")
        claims = self.verify(token)
        sub, use = claims["sub"], claims["token_use"]
        bind(user_id=sub)
        return Principal(sub=sub, token_use=use, scopes=frozenset(claims.get("scope", [])),
                         guardian=use == "user" and sub in self.settings.guardians,
                         translator=use == "service" and sub in self.settings.translators)

    def bearer(self, authorization: str | None) -> Principal:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise Unauthorized("Missing token")
        return self.principal(token.strip())

    def stdio(self) -> Principal:
        """Transport stdio : jeton lu dans le fichier privé `RPG_TOKEN_FILE`, relu à chaque outil protégé."""
        path = os.environ.get("RPG_TOKEN_FILE")
        if not path:
            raise Unauthorized("Missing token")
        from rpg_kit.secrets import read_token_file
        try:
            token = read_token_file(path)
        except Exception:
            raise Unauthorized("Unreadable token file") from None
        return self.principal(token)
