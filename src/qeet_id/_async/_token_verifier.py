"""Verifies access tokens locally against the issuer's published signing keys (JWKS)."""

import time
from collections.abc import Sequence
from math import inf
from time import monotonic
from typing import Any, Self
from urllib.parse import urlsplit

import httpx2

from qeet_id._async._compat import Lock
from qeet_id._claims import AccessTokenClaims
from qeet_id._config import normalize_base_url
from qeet_id._constants import DEFAULT_BASE_URL
from qeet_id._errors import APIError, NetworkError, RequestTimeoutError, TokenVerificationError
from qeet_id._jwt import (
    DEFAULT_LEEWAY,
    ES256_ONLY,
    JWKS_MAX_AGE,
    JWKS_REFRESH_COOLDOWN,
    JWKS_TIMEOUT,
    WITH_ML_DSA,
    VerificationKey,
    cache_ttl,
    check_audiences,
    check_claims,
    check_organizations,
    parse_jwks,
    parse_token,
    verify_signature,
)

__all__ = ["AsyncTokenVerifier"]


class AsyncTokenVerifier:
    """Verifies Qeet ID access tokens locally, with no network call per token once the keys are cached.

    Checks the signature against the issuer's keys (ES256, or ML-DSA-65 or
    ML-DSA-87 for an application that chose it, with ``post_quantum``), each
    key in its own algorithm, ``iss``, ``aud``, ``exp``, ``nbf`` and ``iat``
    with ``leeway`` seconds of clock tolerance, and with ``organization_id``
    the token's ``organization_id``.
    The keys are cached for the key set's ``Cache-Control`` ``max-age``, at most
    an hour (five minutes without one); a token naming an unknown ``kid`` (a
    rotated-in key) refetches them at most every 30 seconds; if the issuer
    can't be reached, the keys in hand keep verifying for up to an hour after
    they were fetched. Create one per process and share it::

        verifier = await AsyncTokenVerifier.from_discovery(
            audience="https://api.brightleaffoods.in",
            organization_id=os.environ["QEET_ID_ORGANIZATION_ID"],  # your organization's ID
        )
        claims = await verifier.verify(bearer_token)

    Args:
        issuer: The issuer tokens must carry in ``iss``: the ``issuer`` of the discovery document.
        audience: The audience ``aud`` must include: the platform audience, or your service's
            RFC 8707 resource identifier. Any one of a list will do. Required.
        organization_id: Your organization's ID, or a list of the organizations your API serves: the token's
            ``organization_id`` must be exactly one of them, or it is refused with ``invalid_organization``.
            Pass it: every organization's tokens share one issuer, and tokens issued without a resource (a
            service principal's always) share the audience ``qeet-id``, so without it another organization's
            token is accepted.
        jwks_url: The JWKS document. Default ``{base_url}/.well-known/jwks.json``. With ``post_quantum`` and
            no ``jwks_url``, the key set is the one the issuer's discovery document names at each refresh.
        base_url: The API, used when ``jwks_url`` isn't given. Default ``https://api.id.qeet.in``.
        leeway: Seconds of clock difference allowed when checking ``exp``, ``nbf`` and ``iat``. Default 30.
        http_client: An ``httpx2.AsyncClient`` for the JWKS requests; one is opened per fetch otherwise.
        post_quantum: Also verify the tokens of applications signed with ML-DSA-65 or ML-DSA-87 (RFC 9964).
            Each key refresh reads ``{base_url}/.well-known/openid-configuration``, which must name ``issuer``,
            and fetches its ``pq_jwks_uri`` (every key, the ML-DSA ones included; https, on ``jwks_uri``'s
            origin), or its ``jwks_uri`` where the issuer has post-quantum tokens off. Without ``post_quantum``
            only ES256 is accepted. Needs ``cryptography`` 48 or later with ML-DSA; without it an ML-DSA token
            is refused with ``unsupported_algorithm``.

    Raises:
        ValueError: without an issuer or audience, with an empty ``organization_id``, or with a URL that
            isn't https.
    """

    __slots__ = (
        "_algorithms",
        "_discovery_url",
        "_expires_at",
        "_http",
        "_keys",
        "_last_attempt",
        "_lock",
        "_refresh_at",
        "_unsupported",
        "audiences",
        "issuer",
        "jwks_url",
        "leeway",
        "organization_ids",
    )

    def __init__(
        self,
        *,
        issuer: str,
        audience: str | Sequence[str],
        organization_id: str | Sequence[str] | None = None,
        jwks_url: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        leeway: float = DEFAULT_LEEWAY,
        http_client: httpx2.AsyncClient | None = None,
        post_quantum: bool = False,
    ) -> None:
        if not isinstance(issuer, str) or not issuer:
            raise ValueError("issuer is required: the issuer the tokens carry in iss.")
        if isinstance(leeway, bool) or not isinstance(leeway, int | float) or leeway < 0:
            raise ValueError("leeway must be a number of seconds, 0 or more.")
        self.issuer = issuer
        self.audiences = check_audiences(audience)
        self.organization_ids = check_organizations(organization_id)
        self.leeway = float(leeway)
        base = normalize_base_url(base_url)
        self.jwks_url = (
            normalize_base_url(jwks_url, name="jwks_url") if jwks_url is not None else base + "/.well-known/jwks.json"
        )
        self._algorithms = WITH_ML_DSA if post_quantum else ES256_ONLY
        self._discovery_url = base + "/.well-known/openid-configuration" if post_quantum and jwks_url is None else None
        self._http = http_client
        self._keys: dict[str, VerificationKey] | None = None
        self._unsupported: dict[str, str] = {}
        self._refresh_at = -inf
        self._expires_at = -inf
        self._last_attempt = -inf
        self._lock = Lock()

    @classmethod
    async def from_discovery(
        cls,
        *,
        audience: str | Sequence[str],
        organization_id: str | Sequence[str] | None = None,
        base_url: str = DEFAULT_BASE_URL,
        leeway: float = DEFAULT_LEEWAY,
        http_client: httpx2.AsyncClient | None = None,
        post_quantum: bool = False,
    ) -> Self:
        """Build a verifier from ``{base_url}/.well-known/openid-configuration``: its ``issuer`` and ``jwks_uri``.

        With ``post_quantum``, the key set is ``pq_jwks_uri`` when the document has it, and the document is
        read again at each key refresh (see ``post_quantum`` above).

        One network call; reuse the verifier.

        Raises:
            NetworkError: when the discovery document can't be fetched.
            APIError: when the answer isn't a discovery document.
            ValueError: when ``audience`` is missing, ``organization_id`` is empty, ``jwks_uri`` isn't https, or
                with ``post_quantum``, ``pq_jwks_uri`` isn't https on ``jwks_uri``'s origin.
        """
        url = normalize_base_url(base_url) + "/.well-known/openid-configuration"
        response = await _get(url, http_client)
        document = _json(response)
        issuer = document.get("issuer") if isinstance(document, dict) else None
        jwks_uri = document.get("jwks_uri") if isinstance(document, dict) else None
        if response.status_code != 200 or not isinstance(issuer, str) or not isinstance(jwks_uri, str):
            raise APIError(
                "The discovery document could not be read.",
                status=response.status_code,
                code="invalid_response" if response.status_code == 200 else f"http_{response.status_code}",
                headers=response.headers,
            )
        if not post_quantum:
            return cls(
                issuer=issuer,
                audience=audience,
                organization_id=organization_id,
                jwks_url=jwks_uri,
                leeway=leeway,
                http_client=http_client,
            )
        verifier = cls(
            issuer=issuer,
            audience=audience,
            organization_id=organization_id,
            base_url=base_url,
            leeway=leeway,
            http_client=http_client,
            post_quantum=True,
        )
        verifier.jwks_url = _key_set_url(document)
        return verifier

    async def verify(self, token: str) -> AccessTokenClaims:
        """Verify ``token`` and return its claims.

        Raises:
            TokenVerificationError: when the token isn't one this verifier accepts. Treat the caller as
                unauthenticated. ``code`` says why: ``malformed_token``, ``unsupported_algorithm``,
                ``unknown_key``, ``invalid_signature``, ``token_expired``, ``token_not_yet_valid``,
                ``invalid_issuer``, ``invalid_audience``, ``invalid_organization`` or ``jwks_unavailable``.
        """
        parsed = parse_token(token, self._algorithms)
        key = await self._key(parsed.kid)
        verify_signature(key, parsed)
        return check_claims(
            parsed.payload,
            issuer=self.issuer,
            audiences=self.audiences,
            organizations=self.organization_ids,
            leeway=self.leeway,
            now=time.time(),
        )

    async def _key(self, kid: str) -> VerificationKey:
        if monotonic() >= self._refresh_at:
            await self._refresh(unknown_kid=False)
        if self._keys is not None and kid in self._keys:
            return self._keys[kid]
        if monotonic() - self._last_attempt >= JWKS_REFRESH_COOLDOWN:
            await self._refresh(unknown_kid=True)  # a rotated-in key
        if self._keys is None:
            raise TokenVerificationError("jwks_unavailable", "The issuer's signing keys could not be fetched.")
        if kid not in self._keys:
            if kid in self._unsupported:
                raise TokenVerificationError(
                    "unsupported_algorithm",
                    f"This runtime can't verify {self._unsupported[kid]} (cryptography 48 or later with ML-DSA can).",
                )
            raise TokenVerificationError("unknown_key", "The token's signing key is not among the issuer's keys.")
        return self._keys[kid]

    async def _refresh(self, *, unknown_kid: bool) -> None:
        async with self._lock:
            now = monotonic()
            # Another caller may have refreshed while this one waited for the lock.
            if not unknown_kid and now < self._refresh_at:
                return
            if unknown_kid and now - self._last_attempt < JWKS_REFRESH_COOLDOWN:
                return
            self._last_attempt = now
            try:
                url = self.jwks_url if self._discovery_url is None else await self._discover(self._discovery_url)
                document, ttl = await _read(url, self._http)
                keys = parse_jwks(document, self._algorithms)
            except TokenVerificationError:
                # Retry after the cooldown; keys in hand verify through an outage, up to their maximum age.
                now = monotonic()  # the failed request may have taken a while
                if now >= self._expires_at:
                    self._keys, self._unsupported = None, {}
                self._refresh_at = now + JWKS_REFRESH_COOLDOWN
                if self._keys is not None:
                    self._refresh_at = min(self._refresh_at, self._expires_at)
                if self._keys is None or unknown_kid:
                    raise
                return
            self.jwks_url = url
            self._keys, self._unsupported = keys.keys, keys.unsupported
            self._refresh_at = now + ttl
            self._expires_at = now + JWKS_MAX_AGE

    async def _discover(self, url: str) -> str:
        document, _ = await _read(url, self._http)
        if document.get("issuer") != self.issuer:
            raise TokenVerificationError("jwks_unavailable", "The discovery document names another issuer.")
        try:
            return _key_set_url(document)
        except ValueError:
            message = "The discovery document names no usable key set."
            raise TokenVerificationError("jwks_unavailable", message) from None

    def __repr__(self) -> str:
        return f"{type(self).__name__}(issuer={self.issuer!r}, audiences={self.audiences!r})"


async def _get(url: str, http_client: httpx2.AsyncClient | None) -> httpx2.Response:
    headers = {"Accept": "application/json"}
    try:
        if http_client is not None:  # never a redirect, even where the caller's client follows them
            return await http_client.get(url, headers=headers, timeout=JWKS_TIMEOUT, follow_redirects=False)
        async with httpx2.AsyncClient(follow_redirects=False, timeout=JWKS_TIMEOUT) as client:
            return await client.get(url, headers=headers)
    except httpx2.TimeoutException as exc:
        raise RequestTimeoutError(f"GET {url} got no response in time.") from exc
    except httpx2.HTTPError as exc:
        raise NetworkError(f"GET {url} failed: {type(exc).__name__}: {exc}") from exc


async def _read(url: str, http_client: httpx2.AsyncClient | None) -> tuple[dict[str, Any], float]:
    """The JSON object at ``url``, and how long it may be cached."""
    try:
        response = await _get(url, http_client)
    except NetworkError as exc:
        raise TokenVerificationError("jwks_unavailable", "The issuer's signing keys could not be fetched.") from exc
    document = _json(response)
    if response.status_code != 200 or not isinstance(document, dict):
        raise TokenVerificationError(
            "jwks_unavailable", f"The issuer's signing keys could not be read (HTTP {response.status_code})."
        )
    return document, cache_ttl(response.headers.get("Cache-Control"))


def _key_set_url(document: dict[str, Any]) -> str:
    """The discovery document's ``pq_jwks_uri``, or its ``jwks_uri`` where it has none."""
    jwks_uri, pq_jwks_uri = document.get("jwks_uri"), document.get("pq_jwks_uri")
    if not isinstance(jwks_uri, str):
        raise ValueError("The discovery document names no key set (jwks_uri).")
    jwks_uri = normalize_base_url(jwks_uri, name="jwks_uri")
    if pq_jwks_uri is None:
        return jwks_uri
    if not isinstance(pq_jwks_uri, str):
        raise ValueError("pq_jwks_uri must be a URL.")
    pq_jwks_uri = normalize_base_url(pq_jwks_uri, name="pq_jwks_uri")
    if _origin(pq_jwks_uri) != _origin(jwks_uri):
        raise ValueError("pq_jwks_uri must be on the same origin as jwks_uri.")
    return pq_jwks_uri


def _origin(url: str) -> tuple[str, str | None, int]:
    parts = urlsplit(url)
    return parts.scheme, parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)


def _json(response: httpx2.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None
