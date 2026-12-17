"""The client's credential: an API key, or client credentials exchanged for a cached token."""

import math
from time import monotonic
from typing import TYPE_CHECKING, Protocol

from qeet_id._async._compat import Lock, run_sync
from qeet_id._errors import APIError
from qeet_id._request import Request
from qeet_id.workload import IdentityTokenSource

if TYPE_CHECKING:
    from qeet_id._async._transport import AsyncTransport

__all__ = ["AsyncAPIKeyAuth", "AsyncClientCredentialsAuth", "AsyncCredential", "AsyncWorkloadIdentityAuth"]

TOKEN_REFRESH_MARGIN = 60.0
"""A cached token is replaced this many seconds before it expires (or halfway through a shorter life)."""


class AsyncCredential(Protocol):
    """Produces the ``Authorization`` header of each request."""

    async def authorization(self, transport: "AsyncTransport") -> str:
        """The ``Authorization`` header value for the next request."""
        ...

    def invalidate(self, authorization: str) -> None:
        """Forget ``authorization`` after the API refused it, so the next request gets a fresh one."""
        ...


class AsyncAPIKeyAuth:
    """``Authorization: ApiKey <key>``."""

    __slots__ = ("_authorization",)

    def __init__(self, api_key: str) -> None:
        self._authorization = f"ApiKey {api_key}"

    async def authorization(self, transport: "AsyncTransport") -> str:
        """The API key header; it never changes."""
        return self._authorization

    def invalidate(self, authorization: str) -> None:
        """Nothing to forget: a refused API key stays refused."""

    def __repr__(self) -> str:
        return f"{type(self).__name__}(api_key='***')"


class AsyncClientCredentialsAuth:
    """``Authorization: Bearer <token>``, the token got with the client credentials grant and cached.

    The token is fetched on first use (``POST /v1/oauth/token``), reused until
    shortly before it expires, and fetched again; concurrent callers share one
    fetch. A request the API refuses with 401 drops the cached token.
    """

    __slots__ = ("_client_id", "_client_secret", "_expires_at", "_lock", "_token")

    def __init__(self, client_id: str, client_secret: str) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._token: str | None = None
        self._expires_at = 0.0
        self._lock = Lock()

    def _fresh(self) -> str | None:
        if self._token is not None and monotonic() < self._expires_at:
            return self._token
        return None

    async def authorization(self, transport: "AsyncTransport") -> str:
        """The cached token, fetching a new one when there is none or it is about to expire."""
        token = self._fresh()
        if token is not None:
            return token
        async with self._lock:
            token = self._fresh()  # another caller may have fetched it meanwhile
            if token is not None:
                return token
            received = monotonic()
            body = await transport.request(
                Request(
                    method="POST",
                    path="/v1/oauth/token",
                    form={"grant_type": "client_credentials"},
                    authenticate=False,
                    client_auth=(self._client_id, self._client_secret),
                    # Asking again only issues another token: nothing happens twice.
                    retry_safe=True,
                )
            )
            access_token = body.get("access_token") if isinstance(body, dict) else None
            if not isinstance(access_token, str) or not access_token:
                raise APIError(
                    "The token endpoint answered without an access_token.", status=200, code="invalid_response"
                )
            expires_in = body.get("expires_in")
            lifetime = float(expires_in) if isinstance(expires_in, int | float) and expires_in > 0 else 0.0
            self._token = f"Bearer {access_token}"
            # Replace it a minute early, or halfway through a short life; a token without a lifetime isn't reused.
            self._expires_at = received + lifetime - min(TOKEN_REFRESH_MARGIN, math.floor(lifetime / 2))
            return self._token

    def invalidate(self, authorization: str) -> None:
        """Drop the cached token if it is the one the API refused."""
        if self._token == authorization:
            self._token = None

    def __repr__(self) -> str:
        return f"{type(self).__name__}(client_id={self._client_id!r}, client_secret='***')"


class AsyncWorkloadIdentityAuth:
    """``Authorization: Bearer <token>``, a service principal's token got by swapping the workload's own token.

    Workload identity federation: at first use, and shortly before the token
    expires, the identity source gives a fresh workload token, which is
    exchanged at ``POST /v1/oauth/token`` under the trust source; concurrent
    callers share one exchange. The exchange is never retried (a trust source
    may take each token once). A request the API refuses with 401 drops the
    cached token.
    """

    __slots__ = ("_expires_at", "_identity_token", "_lock", "_scope", "_token", "_trust_source_id")

    def __init__(self, trust_source_id: str, identity_token: IdentityTokenSource, scope: str | None = None) -> None:
        self._trust_source_id = trust_source_id
        self._identity_token = identity_token
        self._scope = scope
        self._token: str | None = None
        self._expires_at = 0.0
        self._lock = Lock()

    def _fresh(self) -> str | None:
        if self._token is not None and monotonic() < self._expires_at:
            return self._token
        return None

    async def authorization(self, transport: "AsyncTransport") -> str:
        """The cached token, exchanging a fresh workload token when there is none or it is about to expire."""
        token = self._fresh()
        if token is not None:
            return token
        async with self._lock:
            token = self._fresh()
            if token is not None:
                return token
            subject_token = await run_sync(self._identity_token)
            received = monotonic()
            body = await transport.request(
                Request(
                    method="POST",
                    path="/v1/oauth/token",
                    form={
                        "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
                        "subject_token_type": "urn:ietf:params:oauth:token-type:jwt",
                        "subject_token": subject_token,
                        "audience": self._trust_source_id,
                        "scope": self._scope,
                    },
                    authenticate=False,
                )
            )
            access_token = body.get("access_token") if isinstance(body, dict) else None
            if not isinstance(access_token, str) or not access_token:
                raise APIError(
                    "The token endpoint answered without an access_token.", status=200, code="invalid_response"
                )
            expires_in = body.get("expires_in")
            lifetime = float(expires_in) if isinstance(expires_in, int | float) and expires_in > 0 else 0.0
            self._token = f"Bearer {access_token}"
            # Replace it a minute early, or a quarter of a short life early.
            self._expires_at = received + lifetime - min(TOKEN_REFRESH_MARGIN, math.floor(lifetime / 4))
            return self._token

    def invalidate(self, authorization: str) -> None:
        """Drop the cached token if it is the one the API refused."""
        if self._token == authorization:
            self._token = None

    def __repr__(self) -> str:
        return f"{type(self).__name__}(trust_source_id={self._trust_source_id!r})"
