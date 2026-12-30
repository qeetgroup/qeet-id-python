"""The claim types of an access token; public through :mod:`qeet_id.tokens`."""

from collections.abc import Mapping
from typing import Any, Literal, NotRequired, Required, TypedDict

__all__ = ["AccessTokenActor", "AccessTokenClaims", "DelegationActor", "delegation_chain", "is_delegated"]

_MAX_CHAIN = 16
"""The server allows chains five exchanges deep; reading stops well past that."""


class AccessTokenActor(TypedDict):
    """RFC 8693 §4.1: the party acting for the subject; ``act`` nests the actor before it."""

    sub: str
    """The actor's ID: an agent's, a service principal's or a person's."""
    actor_type: NotRequired[Literal["agent", "service", "user"] | str]
    agent_id: NotRequired[str]
    """Set when the actor is an agent."""
    act: NotRequired["AccessTokenActor"]
    """The actor that acted before this one."""


class DelegationActor(TypedDict):
    """One actor in a delegation chain, without its nested ``act``."""

    sub: str
    actor_type: NotRequired[str]
    agent_id: NotRequired[str]


def delegation_chain(act: Mapping[str, Any] | None) -> list[DelegationActor]:
    """List a token's actors from the first to act for its subject to the current one; empty when nobody acts."""
    out: list[DelegationActor] = []
    current = act
    while current is not None and len(out) < _MAX_CHAIN:
        actor: DelegationActor = {"sub": str(current.get("sub", ""))}
        if "actor_type" in current:
            actor["actor_type"] = str(current["actor_type"])
        if "agent_id" in current:
            actor["agent_id"] = str(current["agent_id"])
        out.insert(0, actor)
        nested = current.get("act")
        current = nested if isinstance(nested, Mapping) else None
    return out


def is_delegated(claims: Mapping[str, Any]) -> bool:
    """Whether a token exchange made the token, so someone acts for its subject."""
    return "act" in claims or int(claims.get("exchange_depth") or 0) > 0


class AccessTokenClaims(TypedDict, total=False):
    """The claims of a Qeet ID access token, as the token carries them."""

    iss: Required[str]
    sub: Required[str]
    """The user's ID; a service principal's or agent's on a machine token."""
    aud: Required[str | list[str]]
    """The platform audience, or the RFC 8707 resource the token was issued for."""
    exp: Required[int]
    iat: int
    nbf: int
    jti: str
    user_id: str
    organization_id: str
    """The organization the token was issued in; a verifier's ``organization_id`` checks it."""
    sid: str
    """The session the token belongs to."""
    scope: str
    """Space-separated scopes."""
    actor_type: Literal["service", "agent"] | str
    """``service`` or ``agent`` on a machine token; absent on a person's."""
    agent_id: str
    act: AccessTokenActor
    """RFC 8693 §4.1: the current actor, the earlier ones nested; :func:`delegation_chain` lists them."""
    client_id: str
    """RFC 9068: the application the token was issued to."""
    exchange_depth: int
    """How many token exchanges produced this token."""
    test_organization: bool
    """``True`` on a token issued in a test organization; absent for any other organization."""
    claims: dict[str, Any]
    """Claims an authentication hook added."""
