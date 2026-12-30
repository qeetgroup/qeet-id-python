"""Verify Qeet ID access tokens in your own API, locally, against the issuer's signing keys.

::

    from qeet_id.tokens import TokenVerifier

    verifier = TokenVerifier.from_discovery(
        audience="https://api.brightleaffoods.in",
        organization_id=os.environ["QEET_ID_ORGANIZATION_ID"],  # your organization's ID
    )
    claims = verifier.verify(bearer_token)  # raises TokenVerificationError

Pass ``organization_id``: every organization's tokens share one issuer, so it
is what keeps another organization's tokens out.

``AsyncTokenVerifier`` is the same for ``asyncio`` and trio. A token verified
offline stays valid until it expires, even if its session was revoked
meanwhile; where revocation must take effect at once, introspect instead
(``client.oauth.create_token_guard``).
"""

from qeet_id._async._token_verifier import AsyncTokenVerifier
from qeet_id._claims import AccessTokenActor, AccessTokenClaims, DelegationActor, delegation_chain, is_delegated
from qeet_id._sync._token_verifier import TokenVerifier

__all__ = [
    "AccessTokenActor",
    "AccessTokenClaims",
    "AsyncTokenVerifier",
    "DelegationActor",
    "TokenVerifier",
    "delegation_chain",
    "is_delegated",
]
