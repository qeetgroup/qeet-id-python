"""JWT verification shared by both token verifiers: parsing, keys, signature and claims (ADR-0006).

ES256, and with ``post_quantum`` ML-DSA-65 or ML-DSA-87 (FIPS 204, RFC 9964) for the applications that chose
them. Each key verifies only its own algorithm.
"""

import base64
import binascii
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, cast

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from qeet_id._claims import AccessTokenClaims
from qeet_id._errors import TokenVerificationError

_mldsa: Any
try:  # cryptography 48 or later, on a backend with ML-DSA
    from cryptography.hazmat.primitives.asymmetric import mldsa as _mldsa_module

    _mldsa = _mldsa_module
except ImportError:  # pragma: no cover - older cryptography releases
    _mldsa = None

__all__ = [
    "DEFAULT_LEEWAY",
    "ES256_ONLY",
    "JWKS",
    "JWKS_CACHE_TTL",
    "JWKS_MAX_AGE",
    "JWKS_REFRESH_COOLDOWN",
    "JWKS_TIMEOUT",
    "WITH_ML_DSA",
    "ParsedToken",
    "VerificationKey",
    "cache_ttl",
    "check_audiences",
    "check_claims",
    "check_organizations",
    "parse_jwks",
    "parse_token",
    "verify_signature",
]

DEFAULT_LEEWAY: Final = 30.0
"""Seconds of clock difference allowed when checking ``exp``, ``nbf`` and ``iat``."""
JWKS_CACHE_TTL: Final = 300.0
"""How long fetched keys are used before they are fetched again, when the key set sends no ``max-age``."""
JWKS_MAX_AGE: Final = 3600.0
"""Keys fetched longer ago than this are never used, even while the issuer can't be reached."""
JWKS_REFRESH_COOLDOWN: Final = 30.0
"""An unknown ``kid`` (or an outage) refetches the keys at most this often."""
JWKS_TIMEOUT: Final = 10.0
"""Seconds a JWKS or discovery request may take."""
MAX_TOKEN_LENGTH: Final = 16 * 1024
SIGNATURE_BYTES: Final = {"ES256": 64, "ML-DSA-65": 3309, "ML-DSA-87": 4627}
"""Each algorithm a verifier can accept, and the length of its signature in bytes."""
ML_DSA_ALGORITHMS: Final = frozenset({"ML-DSA-65", "ML-DSA-87"})
ES256_ONLY: Final = frozenset({"ES256"})
"""The algorithms a verifier accepts by default."""
WITH_ML_DSA: Final = ES256_ONLY | ML_DSA_ALGORITHMS
"""The algorithms a verifier accepts with ``post_quantum``."""

_SEGMENT = re.compile(r"^[A-Za-z0-9_-]*$")
_MAX_AGE = re.compile(r'(?:^|,)\s*max-age\s*=\s*"?(\d+)"?\s*(?:,|$)', re.IGNORECASE)
_NO_STORE = re.compile(r"(?:^|,)\s*no-(?:store|cache)\s*(?:,|$)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ParsedToken:
    """A compact JWS whose header passed the checks. Internal."""

    alg: str
    kid: str
    signing_input: bytes
    signature: bytes
    payload: bytes


def _malformed(message: str = "The token is not a JWT.") -> TokenVerificationError:
    return TokenVerificationError("malformed_token", message)


def _b64url(segment: str) -> bytes:
    if not _SEGMENT.match(segment) or len(segment) % 4 == 1:
        raise _malformed()
    try:
        return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))
    except (binascii.Error, ValueError):  # pragma: no cover - the pattern and length checks catch these first
        raise _malformed() from None


def _json_object(raw: bytes) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except ValueError:
        raise _malformed() from None
    if not isinstance(value, dict):
        raise _malformed()
    return value


def parse_token(token: object, algorithms: frozenset[str] = ES256_ONLY) -> ParsedToken:
    """Split and check a compact JWS: an ``alg`` in ``algorithms``, a ``kid``, no ``crit``.

    Raises:
        TokenVerificationError: ``malformed_token``, ``unsupported_algorithm`` or ``unknown_key``.
    """
    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_LENGTH:
        raise _malformed()
    parts = token.split(".")
    if len(parts) != 3:
        raise _malformed()
    header_part, payload_part, signature_part = parts
    header = _json_object(_b64url(header_part))
    alg = header.get("alg")
    if not isinstance(alg, str) or alg not in algorithms or alg not in SIGNATURE_BYTES:
        accepted = ", ".join(sorted(algorithms & SIGNATURE_BYTES.keys()))
        raise TokenVerificationError("unsupported_algorithm", f"Only {accepted} tokens are accepted.")
    if "crit" in header:
        raise _malformed("The token has critical header parameters this verifier doesn't understand.")
    kid = header.get("kid")
    if not isinstance(kid, str) or not kid:
        raise TokenVerificationError("unknown_key", "The token names no signing key (kid).")
    signature = _b64url(signature_part)
    if len(signature) != SIGNATURE_BYTES[alg]:
        raise TokenVerificationError("invalid_signature", f"The token's signature is not an {alg} signature.")
    return ParsedToken(
        alg=alg,
        kid=kid,
        signing_input=f"{header_part}.{payload_part}".encode("ascii"),
        signature=signature,
        payload=_b64url(payload_part),
    )


@dataclass(frozen=True, slots=True)
class VerificationKey:
    """A published signing key and the one algorithm it verifies. Internal."""

    alg: str
    key: Any


@dataclass(frozen=True, slots=True)
class JWKS:
    """The usable keys of a JWKS document by ``kid``, and the ML-DSA ones this runtime can't use. Internal."""

    keys: dict[str, VerificationKey]
    unsupported: dict[str, str]


def verify_signature(key: VerificationKey, token: ParsedToken) -> None:
    """Check the token's signature with ``key``, in the key's own algorithm.

    ES256 is a raw ``r || s`` signature (RFC 7518 §3.4); ML-DSA is pure ML-DSA with the empty context
    (RFC 9964).

    Raises:
        TokenVerificationError: ``unsupported_algorithm`` (the token's ``alg`` isn't its key's) or
            ``invalid_signature``.
    """
    if key.alg != token.alg:
        raise TokenVerificationError("unsupported_algorithm", "The token isn't signed with its key's algorithm.")
    try:
        if token.alg == "ES256":
            r = int.from_bytes(token.signature[:32], "big")
            s = int.from_bytes(token.signature[32:], "big")
            key.key.verify(encode_dss_signature(r, s), token.signing_input, ec.ECDSA(hashes.SHA256()))
        else:
            key.key.verify(token.signature, token.signing_input)
    except InvalidSignature:
        raise TokenVerificationError("invalid_signature", "The token's signature is not valid.") from None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def check_claims(
    payload: bytes,
    *,
    issuer: str,
    audiences: Sequence[str],
    organizations: Sequence[str] | None,
    leeway: float,
    now: float,
) -> AccessTokenClaims:
    """Check ``exp``, ``nbf``, ``iat``, ``iss``, ``aud``, ``organization_id`` and ``sub``, and return the claims.

    ``organization_id`` is checked only when ``organizations`` is given: it must be exactly one of them.

    Raises:
        TokenVerificationError: ``malformed_token``, ``token_expired``, ``token_not_yet_valid``,
            ``invalid_issuer``, ``invalid_audience`` or ``invalid_organization``.
    """
    claims = _json_object(payload)
    exp = _number(claims.get("exp"))
    if exp is None:
        raise _malformed("The token has no expiry (exp).")
    if now - leeway >= exp:
        raise TokenVerificationError("token_expired", "The token has expired.")
    nbf = _number(claims.get("nbf"))
    if nbf is not None and now + leeway < nbf:
        raise TokenVerificationError("token_not_yet_valid", "The token is not valid yet (nbf).")
    iat = _number(claims.get("iat"))
    if iat is not None and now + leeway < iat:
        raise TokenVerificationError("token_not_yet_valid", "The token was issued in the future (iat).")
    if claims.get("iss") != issuer:
        raise TokenVerificationError("invalid_issuer", "The token was issued by another issuer.")
    aud = claims.get("aud")
    token_audiences = [aud] if isinstance(aud, str) else aud if isinstance(aud, list) else []
    if not any(isinstance(a, str) and a in audiences for a in token_audiences):
        raise TokenVerificationError("invalid_audience", "The token was not issued for this audience.")
    organization = claims.get("organization_id")
    if organizations is not None and not (isinstance(organization, str) and organization in organizations):
        raise TokenVerificationError("invalid_organization", "The token was issued in another organization.")
    if not isinstance(claims.get("sub"), str):
        raise _malformed("The token has no subject (sub).")
    return cast("AccessTokenClaims", claims)


def check_audiences(audience: str | Sequence[str]) -> tuple[str, ...]:
    """The audiences a verifier accepts: at least one, each a non-empty string.

    Raises:
        ValueError: without an audience; a token issued for another service would pass.
    """
    audiences = (audience,) if isinstance(audience, str) else tuple(audience)
    if not audiences or any(not isinstance(a, str) or not a for a in audiences):
        raise ValueError("audience is required: without it a token issued for another service would pass.")
    return audiences


def check_organizations(organization_id: str | Sequence[str] | None) -> tuple[str, ...] | None:
    """The organizations a verifier accepts tokens from, or ``None`` for any.

    Raises:
        ValueError: with an empty ID or an empty list.
    """
    if organization_id is None:
        return None
    organizations = (organization_id,) if isinstance(organization_id, str) else tuple(organization_id)
    if not organizations or any(not isinstance(o, str) or not o for o in organizations):
        raise ValueError("organization_id must be your organization's ID, or a non-empty list of them.")
    return organizations


def cache_ttl(cache_control: str | None) -> float:
    """How long a key set may be cached: its ``Cache-Control`` ``max-age``, from 30 seconds to an hour.

    ``no-store`` and ``no-cache`` count as 0, so 30 seconds; five minutes when it sends none.
    """
    if _NO_STORE.search(cache_control or ""):
        return JWKS_REFRESH_COOLDOWN
    match = _MAX_AGE.search(cache_control or "")
    if match is None:
        return JWKS_CACHE_TTL
    return min(max(float(match.group(1)), JWKS_REFRESH_COOLDOWN), JWKS_MAX_AGE)


def _mldsa_key(alg: str, pub: str) -> Any:
    """An ML-DSA public key from its RFC 9964 ``pub``; ``None`` when this runtime has no ML-DSA."""
    if _mldsa is None:
        return None
    raw = _b64url(pub)
    cls = _mldsa.MLDSA65PublicKey if alg == "ML-DSA-65" else _mldsa.MLDSA87PublicKey
    try:
        return cls.from_public_bytes(raw)
    except UnsupportedAlgorithm:
        return None


def parse_jwks(document: object, algorithms: frozenset[str] = ES256_ONLY) -> JWKS:
    """The signing keys of a JWKS document, by ``kid``, for ``algorithms``. Other keys are skipped.

    P-256 keys verify ES256, and AKP keys (RFC 9964) the ML-DSA algorithm each names.
    """
    keys: dict[str, VerificationKey] = {}
    unsupported: dict[str, str] = {}
    entries = document.get("keys") if isinstance(document, Mapping) else None
    for jwk in entries if isinstance(entries, list) else []:
        if not isinstance(jwk, Mapping) or jwk.get("use", "sig") != "sig":
            continue
        kid, alg, pub = jwk.get("kid"), jwk.get("alg"), jwk.get("pub")
        if jwk.get("kty") == "AKP":
            usable = isinstance(alg, str) and alg in ML_DSA_ALGORITHMS & algorithms
            if not (usable and isinstance(kid, str) and kid and isinstance(pub, str)):
                continue
            try:
                pq_key = _mldsa_key(cast("str", alg), pub)
            except (TokenVerificationError, ValueError):
                continue  # a malformed key is skipped; the others still verify
            if pq_key is None:
                unsupported[kid] = cast("str", alg)
            else:
                keys[kid] = VerificationKey(alg=cast("str", alg), key=pq_key)
            continue
        if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256" or "ES256" not in algorithms:
            continue
        x, y = jwk.get("x"), jwk.get("y")
        if not (isinstance(kid, str) and kid and isinstance(x, str) and isinstance(y, str)):
            continue
        if jwk.get("alg", "ES256") != "ES256":
            continue
        try:
            x_bytes, y_bytes = _b64url(x), _b64url(y)
            if len(x_bytes) != 32 or len(y_bytes) != 32:
                continue
            numbers = ec.EllipticCurvePublicNumbers(
                int.from_bytes(x_bytes, "big"), int.from_bytes(y_bytes, "big"), ec.SECP256R1()
            )
            keys[kid] = VerificationKey(alg="ES256", key=numbers.public_key())
        except (TokenVerificationError, ValueError):
            continue  # a malformed key is skipped; the others still verify
    return JWKS(keys=keys, unsupported=unsupported)
