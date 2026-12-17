"""Serve an MCP server protected by Qeet ID: RFC 9728 metadata and the challenges MCP clients follow.

::

    from qeet_id.mcp import challenge_for, protected_resource_metadata

    metadata = protected_resource_metadata("https://mcp.brightleaffoods.in", issuer, scopes_supported=["files:read"])
    # serve it as JSON at /.well-known/oauth-protected-resource
    status, header = challenge_for(error, resource_metadata_url=..., scope="files:read")

MCP authorization, revision 2025-11-25: MCP clients read the metadata to find Qeet ID, and an MCP server answers a
refused token with ``WWW-Authenticate`` pointing to it (RFC 6750 section 3, RFC 9728 section 5.1).
"""

from collections.abc import Sequence
from typing import Any, Literal
from urllib.parse import urlsplit

from qeet_id._errors import AuthenticationError, PermissionDeniedError, TokenVerificationError

__all__ = ["challenge_for", "protected_resource_metadata", "www_authenticate"]


def protected_resource_metadata(
    resource: str,
    authorization_server: str,
    *,
    scopes_supported: Sequence[str] | None = None,
    resource_name: str | None = None,
    resource_documentation: str | None = None,
) -> dict[str, Any]:
    """The RFC 9728 metadata of ``resource`` (the RFC 8707 resource registered), naming Qeet ID's issuer."""
    parts = urlsplit(resource) if isinstance(resource, str) else None
    local = parts is not None and parts.hostname in ("localhost", "127.0.0.1", "::1")
    if (
        parts is None
        or not parts.netloc
        or "#" in resource
        or not (parts.scheme == "https" or (parts.scheme == "http" and local))
    ):
        raise ValueError("resource is an absolute https URL without a fragment, as your organization registered it.")
    server = urlsplit(authorization_server) if isinstance(authorization_server, str) else None
    if server is None or not server.scheme or not server.netloc:
        raise ValueError("authorization_server is Qeet ID's issuer, an absolute URL.")
    metadata: dict[str, Any] = {
        "resource": resource,
        "authorization_servers": [authorization_server],
        "bearer_methods_supported": ["header"],
    }
    if scopes_supported:
        metadata["scopes_supported"] = list(scopes_supported)
    if resource_name:
        metadata["resource_name"] = resource_name
    if resource_documentation:
        metadata["resource_documentation"] = resource_documentation
    return metadata


def www_authenticate(
    resource_metadata_url: str,
    *,
    scope: str | Sequence[str] | None = None,
    error: Literal["invalid_token", "insufficient_scope", "invalid_request"] | None = None,
    error_description: str | None = None,
) -> str:
    """A ``WWW-Authenticate`` Bearer challenge; values are quoted and escaped, empty ones left out."""
    if not isinstance(resource_metadata_url, str) or not urlsplit(resource_metadata_url).netloc:
        raise ValueError("resource_metadata_url is the absolute address of the protected resource metadata.")
    scopes = scope if isinstance(scope, str) or scope is None else " ".join(scope)
    params = [
        ("error", error),
        ("error_description", error_description),
        ("scope", scopes),
        ("resource_metadata", resource_metadata_url),
    ]
    quoted = [
        f'{name}="{value.replace(chr(92), chr(92) * 2).replace(chr(34), chr(92) + chr(34))}"'
        for name, value in params
        if value
    ]
    return "Bearer " + ", ".join(quoted)


def challenge_for(
    error: object, *, resource_metadata_url: str, scope: str | Sequence[str] | None = None
) -> tuple[Literal[401, 403], str]:
    """The status and ``WWW-Authenticate`` header to answer a refused token with: 403 for a missing scope, else 401."""
    if isinstance(error, PermissionDeniedError) and error.code == "insufficient_scope":
        return 403, www_authenticate(
            resource_metadata_url, scope=scope, error="insufficient_scope", error_description=str(error.message)
        )
    known = isinstance(error, AuthenticationError | TokenVerificationError)
    return 401, www_authenticate(resource_metadata_url, scope=scope, error="invalid_token" if known else None)
