from __future__ import annotations

import time
import uuid
from typing import Any

import jwt
from pydantic import BaseModel, Field

from ibrv.settings import settings


class IbrvPrincipal(BaseModel):
    jti: str = Field(default_factory=lambda: str(uuid.uuid4()))
    iss: str = Field(default_factory=lambda: f"{settings.issuer} · {settings.cell_id}")
    aud: str
    tenant: str
    org: str = "default"
    sub: str
    role: str
    agent: str = "ops-copilot"
    agent_owner: str = "ibrv"
    act: list[str] = Field(default_factory=list)
    intent: str = ""
    env: str = "sandbox"  # "sandbox" | "production"
    scopes: list[str] = Field(default_factory=list)
    limits: dict[str, Any] = Field(default_factory=dict)
    cnf: str = ""  # mTLS certificate thumbprint (sender binding)
    iat: int = Field(default_factory=lambda: int(time.time()))
    exp: int = Field(default_factory=lambda: int(time.time()) + settings.token_ttl_seconds)


class TokenVerificationError(Exception):
    pass


class IdentityService:
    """Issues and validates short-lived, sender-bound Ibrv JWTs with RFC 8693 act chains."""

    def __init__(self, secret: str | None = None, max_ttl: int | None = None) -> None:
        self._secret = secret or settings.jwt_secret
        self._max_ttl = max_ttl or settings.token_ttl_seconds

    def issue_token(
        self,
        *,
        aud: str,
        tenant: str,
        org: str,
        sub: str,
        role: str,
        agent: str = "ops-copilot",
        agent_owner: str = "ibrv",
        act: list[str] | None = None,
        intent: str = "",
        env: str = "sandbox",
        scopes: list[str] | None = None,
        limits: dict[str, Any] | None = None,
        cnf: str = "",
        ttl_seconds: int | None = None,
    ) -> tuple[str, IbrvPrincipal]:
        now = int(time.time())
        ttl = min(ttl_seconds or self._max_ttl, self._max_ttl)
        principal = IbrvPrincipal(
            aud=aud,
            tenant=tenant,
            org=org,
            sub=sub,
            role=role,
            agent=agent,
            agent_owner=agent_owner,
            act=list(act or []),
            intent=intent,
            env=env,
            scopes=list(scopes or []),
            limits=dict(limits or {}),
            cnf=cnf,
            iat=now,
            exp=now + ttl,
        )
        token = jwt.encode(principal.model_dump(), self._secret, algorithm="HS256")
        return token, principal

    def verify_token(
        self,
        token: str,
        *,
        expected_aud: str | None = None,
        client_cert_thumbprint: str | None = None,
    ) -> IbrvPrincipal:
        try:
            options = {"verify_aud": expected_aud is not None}
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=["HS256"],
                audience=expected_aud,
                options=options,
            )
        except jwt.ExpiredSignatureError as exc:
            raise TokenVerificationError("Token has expired (15-minute hard limit, no refresh)") from exc
        except jwt.InvalidAudienceError as exc:
            raise TokenVerificationError(f"Token audience mismatch (expected {expected_aud})") from exc
        except jwt.InvalidTokenError as exc:
            raise TokenVerificationError(f"Invalid Ibrv token: {exc}") from exc

        principal = IbrvPrincipal.model_validate(payload)

        # Sender binding check (defeats stolen-token replay)
        if principal.cnf:
            if not client_cert_thumbprint or client_cert_thumbprint != principal.cnf:
                raise TokenVerificationError(
                    "Sender-bound token rejected: presented client certificate thumbprint does not match cnf"
                )
        return principal

    def exchange_token(
        self,
        subject_token: str,
        *,
        new_aud: str,
        actor_hop: str,
        client_cert_thumbprint: str | None = None,
        new_cnf: str | None = None,
        narrow_scopes: list[str] | None = None,
        intent: str | None = None,
    ) -> tuple[str, IbrvPrincipal]:
        """RFC 8693-style token exchange: appends one hop to the act chain and binds to new_aud."""
        current = self.verify_token(subject_token, client_cert_thumbprint=client_cert_thumbprint)
        new_act = [*current.act, actor_hop]
        if narrow_scopes is not None:
            # Intersection only — never escalate privileges across hops
            if "*" in current.scopes:
                scopes = list(narrow_scopes)
            else:
                scopes = [s for s in narrow_scopes if s in current.scopes]
        else:
            scopes = list(current.scopes)

        return self.issue_token(
            aud=new_aud,
            tenant=current.tenant,
            org=current.org,
            sub=current.sub,
            role=current.role,
            agent=current.agent,
            agent_owner=current.agent_owner,
            act=new_act,
            intent=intent or current.intent,
            env=current.env,
            scopes=scopes,
            limits=current.limits,
            cnf=new_cnf if new_cnf is not None else current.cnf,
        )
