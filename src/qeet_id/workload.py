"""Workload identity federation: where a workload's own token comes from.

A workload swaps its platform's token (a GitHub Actions or GitLab CI job's, a
Kubernetes service account's, an AWS, Google Cloud or Azure workload's) for a
service principal's access token, so it stores no secret. Give the client a
trust source and one of these sources::

    from qeet_id import QeetID
    from qeet_id.workload import github_actions_identity_token

    client = QeetID(trust_source_id="...", identity_token=github_actions_identity_token("https://id.qeet.in"))

A source is any callable returning the token; it is asked for a fresh one at
every exchange, since a trust source may take each token once.
"""

import json
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from urllib.parse import urlencode

import httpx2

from qeet_id._errors import QeetIDError

__all__ = [
    "IDENTITY_TOKEN_ENV",
    "IDENTITY_TOKEN_FILE_ENV",
    "TRUST_SOURCE_ID_ENV",
    "IdentityTokenError",
    "IdentityTokenSource",
    "azure_managed_identity_token",
    "github_actions_identity_token",
    "google_identity_token",
    "identity_token_from_env",
    "identity_token_from_file",
    "workload_settings",
]

IdentityTokenSource = Callable[[], str]
"""Returns the workload's own token; called at every exchange."""

TRUST_SOURCE_ID_ENV = "QEET_ID_TRUST_SOURCE_ID"
IDENTITY_TOKEN_FILE_ENV = "QEET_ID_IDENTITY_TOKEN_FILE"  # noqa: S105 - a variable name, not a secret
IDENTITY_TOKEN_ENV = "QEET_ID_IDENTITY_TOKEN"  # noqa: S105 - a variable name, not a secret

MAX_IDENTITY_TOKEN_BYTES = 64 * 1024
"""The most of a workload token read from a file or a platform's token service."""

IDENTITY_TIMEOUT = 10.0
"""Seconds one request to a platform's token service may take."""

GOOGLE_IDENTITY_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"
AZURE_IMDS_URL = "http://169.254.169.254/metadata/identity/oauth2/token"


class IdentityTokenError(QeetIDError):
    """The workload's own token couldn't be got. The message never holds a token or a secret header."""

    def __init__(self, what: str, detail: str) -> None:
        super().__init__(f"{what}: {detail}", code="identity_token_unavailable")


def _checked(text: str, what: str) -> str:
    if len(text.encode()) > MAX_IDENTITY_TOKEN_BYTES:
        raise IdentityTokenError(what, f"more than {MAX_IDENTITY_TOKEN_BYTES} bytes")
    token = text.strip()
    if not token:
        raise IdentityTokenError(what, "empty")
    return token


def _get(client: httpx2.Client | None, url: str, header: tuple[str, str], what: str) -> str:
    """GET ``url`` with one header and return a 200 answer's body, bounded in size."""
    own = client is None
    http = client or httpx2.Client(timeout=IDENTITY_TIMEOUT)
    try:
        with http.stream("GET", url, headers={header[0]: header[1]}) as response:
            if response.status_code != 200:
                raise IdentityTokenError(what, f"status {response.status_code}")
            body = b""
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > MAX_IDENTITY_TOKEN_BYTES:
                    raise IdentityTokenError(what, f"more than {MAX_IDENTITY_TOKEN_BYTES} bytes")
    except httpx2.HTTPError as error:
        raise IdentityTokenError(what, f"the token service didn't answer ({type(error).__name__})") from None
    finally:
        if own:
            http.close()
    return _checked(body.decode("utf-8", "replace"), what)


def _field(body: str, name: str, what: str) -> str:
    try:
        value = json.loads(body).get(name)
    except (ValueError, AttributeError):
        value = None
    if not isinstance(value, str) or not value:
        raise IdentityTokenError(what, "the answer holds no token")
    return value


def identity_token_from_file(path: str) -> IdentityTokenSource:
    """Read the token from ``path`` at every exchange, such as a Kubernetes projected service account token."""

    def read() -> str:
        try:
            with Path(path).open(encoding="utf-8") as file:
                text = file.read(MAX_IDENTITY_TOKEN_BYTES + 1)
        except OSError:
            raise IdentityTokenError("identity token file", "can't be read") from None
        return _checked(text, "identity token file")

    return read


def identity_token_from_env(name: str) -> IdentityTokenSource:
    """Read the token from the environment variable ``name`` at every exchange, such as GitLab CI's."""

    def read() -> str:
        value = os.environ.get(name, "").strip()
        if not value:
            raise IdentityTokenError("identity token", f"{name} is not set")
        return value

    return read


def github_actions_identity_token(audience: str, *, http_client: httpx2.Client | None = None) -> IdentityTokenSource:
    """Ask the GitHub Actions runner for the job's OIDC token; the job needs ``permissions: id-token: write``."""

    def fetch() -> str:
        url = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL", "")
        bearer = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "")
        what = "GitHub Actions identity token"
        if not url or not bearer:
            raise IdentityTokenError(
                what, "ACTIONS_ID_TOKEN_REQUEST_URL and _TOKEN are not set; give the job permissions: id-token: write"
            )
        separator = "&" if "?" in url else "?"
        body = _get(
            http_client,
            f"{url}{separator}{urlencode({'audience': audience})}",
            ("authorization", f"bearer {bearer}"),
            what,
        )
        return _field(body, "value", what)

    return fetch


def google_identity_token(
    audience: str, *, http_client: httpx2.Client | None = None, base_url: str = GOOGLE_IDENTITY_URL
) -> IdentityTokenSource:
    """Ask the Google Cloud metadata server for the service account's identity token for ``audience``."""

    def fetch() -> str:
        query = urlencode({"audience": audience, "format": "full"})
        return _get(http_client, f"{base_url}?{query}", ("metadata-flavor", "Google"), "Google identity token")

    return fetch


def azure_managed_identity_token(
    resource: str,
    *,
    client_id: str | None = None,
    http_client: httpx2.Client | None = None,
    imds_url: str = AZURE_IMDS_URL,
) -> IdentityTokenSource:
    """Ask for the managed identity's Microsoft Entra token for ``resource`` (such as ``api://<app-id>``).

    From ``IDENTITY_ENDPOINT`` on App Service, Functions and Container Apps, else from
    the Instance Metadata Service on a VM. ``client_id`` picks a user-assigned identity.
    """

    def fetch() -> str:
        endpoint = os.environ.get("IDENTITY_ENDPOINT", "")
        secret = os.environ.get("IDENTITY_HEADER", "")
        params = {"resource": resource}
        if client_id:
            params["client_id"] = client_id
        what = "Azure managed identity token"
        if endpoint and secret:
            params["api-version"] = "2019-08-01"
            body = _get(http_client, f"{endpoint}?{urlencode(params)}", ("x-identity-header", secret), what)
        else:
            params["api-version"] = "2018-02-01"
            body = _get(http_client, f"{imds_url}?{urlencode(params)}", ("metadata", "true"), what)
        return _field(body, "access_token", what)

    return fetch


def identity_from_env() -> IdentityTokenSource:
    """The source the environment names: ``QEET_ID_IDENTITY_TOKEN_FILE``, else ``QEET_ID_IDENTITY_TOKEN``."""
    if path := os.environ.get(IDENTITY_TOKEN_FILE_ENV):
        return identity_token_from_file(path)
    if os.environ.get(IDENTITY_TOKEN_ENV):
        return identity_token_from_env(IDENTITY_TOKEN_ENV)
    raise ValueError(
        f"No identity token source: give identity_token, or set {IDENTITY_TOKEN_FILE_ENV} or {IDENTITY_TOKEN_ENV}."
    )


def workload_settings(
    trust_source_id: str | None, identity_token: IdentityTokenSource | None, scopes: Sequence[str] | None
) -> tuple[str, IdentityTokenSource, str | None]:
    """The trust source, identity source and scope a workload client uses, completed from the environment."""
    trust_source_id = trust_source_id or os.environ.get(TRUST_SOURCE_ID_ENV, "")
    if not trust_source_id:
        raise ValueError(f"No trust source: give trust_source_id or set {TRUST_SOURCE_ID_ENV}.")
    if identity_token is None:
        identity_token = identity_from_env()
    if not callable(identity_token):
        raise TypeError("identity_token must be a callable returning the workload's token.")
    return trust_source_id, identity_token, " ".join(scopes) if scopes else None
