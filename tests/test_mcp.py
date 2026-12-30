"""Serving an MCP server: RFC 9728 metadata and the WWW-Authenticate challenges."""

import pytest

from qeet_id import AuthenticationError, PermissionDeniedError, TokenVerificationError
from qeet_id.mcp import challenge_for, protected_resource_metadata, www_authenticate

RESOURCE = "https://mcp.brightleaffoods.in"
METADATA = f"{RESOURCE}/.well-known/oauth-protected-resource"


def test_metadata_names_the_resource_and_qeet_id() -> None:
    assert protected_resource_metadata(
        RESOURCE, "https://api.id.qeet.in", scopes_supported=["files:read"], resource_name="Tools"
    ) == {
        "resource": RESOURCE,
        "authorization_servers": ["https://api.id.qeet.in"],
        "bearer_methods_supported": ["header"],
        "scopes_supported": ["files:read"],
        "resource_name": "Tools",
    }
    assert "scopes_supported" not in protected_resource_metadata("http://localhost:8080/mcp", "https://api.id.qeet.in")


@pytest.mark.parametrize("resource", ["mcp.brightleaffoods.in", f"{RESOURCE}/#x", "http://mcp.brightleaffoods.in", ""])
def test_metadata_refuses_a_bad_resource(resource: str) -> None:
    with pytest.raises(ValueError, match="resource"):
        protected_resource_metadata(resource, "https://api.id.qeet.in")


def test_metadata_refuses_a_bad_authorization_server() -> None:
    with pytest.raises(ValueError, match="authorization_server"):
        protected_resource_metadata(RESOURCE, "qeet")


def test_www_authenticate_quotes_escapes_and_drops_empty_values() -> None:
    assert www_authenticate(METADATA, scope=["files:read", "files:write"]) == (
        f'Bearer scope="files:read files:write", resource_metadata="{METADATA}"'
    )
    assert www_authenticate(METADATA, error="invalid_token", error_description='a "bad" \\ one', scope="") == (
        f'Bearer error="invalid_token", error_description="a \\"bad\\" \\\\ one", resource_metadata="{METADATA}"'
    )
    with pytest.raises(ValueError):
        www_authenticate("/.well-known/oauth-protected-resource")


def test_challenge_for_a_refusal() -> None:
    scope = PermissionDeniedError("The token lacks files:write.", status=403, code="insufficient_scope")
    assert challenge_for(scope, resource_metadata_url=METADATA, scope="files:write") == (
        403,
        f'Bearer error="insufficient_scope", error_description="The token lacks files:write.", scope="files:write", '
        f'resource_metadata="{METADATA}"',
    )
    for error in (
        AuthenticationError("The token is not active.", status=401, code="invalid_token"),
        TokenVerificationError("token_expired", "expired"),
        TokenVerificationError("invalid_organization", "another organization"),
    ):
        assert challenge_for(error, resource_metadata_url=METADATA) == (
            401,
            f'Bearer error="invalid_token", resource_metadata="{METADATA}"',
        )
    assert challenge_for(None, resource_metadata_url=METADATA) == (401, f'Bearer resource_metadata="{METADATA}"')
