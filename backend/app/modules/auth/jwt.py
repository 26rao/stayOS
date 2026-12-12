from __future__ import annotations

import uuid
from dataclasses import dataclass
from functools import lru_cache

import jwt
from jwt import PyJWKClient

from app.core.config import Settings, get_settings
from app.core.errors import AppError

ASYMMETRIC_ALGS = ("ES256", "ES384", "RS256")


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: uuid.UUID
    email: str | None = None


@lru_cache(maxsize=8)
def _get_jwk_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url, cache_keys=True, lifespan=300)


def decode_supabase_jwt(
    token: str,
    settings: Settings,
    *,
    jwk_client: PyJWKClient | None = None,
) -> AuthenticatedUser:
    """Verify Supabase Auth JWT signature, issuer, audience, and expiry."""
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise AppError(401, "unauthenticated", "Invalid authentication token") from exc

    alg = header.get("alg")
    issuer = settings.effective_supabase_jwt_issuer
    audience = settings.supabase_jwt_audience or "authenticated"
    jwks_url = settings.effective_supabase_jwks_url

    try:
        if alg in ASYMMETRIC_ALGS and (jwk_client is not None or jwks_url):
            if not issuer:
                raise AppError(
                    401, "unauthenticated", "Authentication issuer is not configured"
                )
            client = jwk_client or _get_jwk_client(jwks_url)
            signing_key = client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=list(ASYMMETRIC_ALGS),
                audience=audience,
                issuer=issuer,
                options={"require": ["exp", "sub", "iss", "aud"]},
            )
        elif alg == "HS256" and settings.supabase_jwt_secret:
            decode_kwargs: dict[str, object] = {
                "algorithms": ["HS256"],
                "audience": audience,
                "options": {"require": ["exp", "sub"]},
            }
            if issuer:
                decode_kwargs["issuer"] = issuer
            payload = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                **decode_kwargs,  # type: ignore[arg-type]
            )
        else:
            raise AppError(
                401, "unauthenticated", "Invalid or unverified authentication token"
            )
    except AppError:
        raise
    except jwt.PyJWTError as exc:
        raise AppError(
            401, "unauthenticated", "Invalid or expired authentication token"
        ) from exc

    sub = payload.get("sub")
    try:
        user_id = uuid.UUID(str(sub))
    except (TypeError, ValueError) as exc:
        raise AppError(401, "unauthenticated", "Invalid token subject") from exc

    email = payload.get("email")
    return AuthenticatedUser(
        user_id=user_id,
        email=str(email) if email is not None else None,
    )


def verify_jwt_token(token: str) -> AuthenticatedUser:
    return decode_supabase_jwt(token, get_settings())
