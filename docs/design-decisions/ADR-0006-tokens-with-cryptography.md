# ADR-0006: Verify access tokens with `cryptography`, without a JWT library

**Status:** Accepted

## Context

Resource servers verify Qeet ID access tokens locally: ES256 (ECDSA P-256), a `kid` that names one of
the issuer's JWKS keys, a required issuer and audience, and bounded clock leeway (RFC 8725, RFC 9068).
The standard library has HMAC but no ECDSA.

## Decision

Verify with `cryptography` (its `hazmat` ECDSA primitives, verify only), and do the JWS parsing and
claim checks in `_jwt.py` (about 150 lines). No PyJWT, joserfc or Authlib.

- The algorithm is pinned (`ES256`), so algorithm confusion can't happen; `none`, HMAC and RSA tokens
  are refused before any key is looked up.
- `crit` header parameters are refused (RFC 7515 §4.1.11): we understand none.
- The raw `r || s` signature (RFC 7518 §3.4) is converted to DER for `cryptography`.
- JWKS keys are built from their `x` and `y` coordinates; `cryptography` refuses a point off the curve.

## Why

- `cryptography` is the library every Python JWT package uses for ECDSA anyway; going through one of
  them adds a dependency and its own policy defaults (algorithm lists, optional audience) that we
  would have to override.
- The checks are few and fixed, and every one has a negative test.

## Consequences

- A JWKS cache, rotation-driven refresh with a 30-second cooldown, and outage handling live in the
  verifier (`_async/_token_verifier.py`, sync generated).

## Amendment: ML-DSA tokens (December 2026)

Qeet ID can sign an application's tokens with ML-DSA-65 or ML-DSA-87 (FIPS 204; JOSE per RFC 9964, JWK
`{"kty": "AKP", "alg", "pub"}`). Their keys are published only in the key set at the discovery document's
`pq_jwks_uri` (a Qeet ID extension, present only where the deployment has post-quantum tokens on), which holds
every key; `jwks_uri` stays EC and RSA only.

**Library: `cryptography`'s `mldsa` module**, verify only, pure ML-DSA with the empty context. It is already the
runtime dependency, maintained by PyCA, and backed by OpenSSL 3.5 or later (the published wheels since 48.0.0,
May 2026), AWS-LC or BoringSSL. 47.0.0 had it only on AWS-LC and BoringSSL builds, so the floor stays where it is
and ML-DSA is used where the runtime has it: elsewhere an ML-DSA token is `unsupported_algorithm`.
**Runner-up: `liboqs-python`** (Open Quantum Safe). It needs a native liboqs built or downloaded at runtime,
OQS presents it for prototyping and evaluation, and it would be a fourth runtime dependency. No Python JOSE
library (PyJWT, jwcrypto, joserfc, Authlib) reads AKP keys.

- **Opt-in:** `post_quantum=True`. Without it the allow-list is ES256 alone, and AKP keys are never loaded.
- **The allow-list** is ES256, ML-DSA-65 and ML-DSA-87; `none`, HMAC, RSA and ML-DSA-44 are refused before
  any key is looked up. Each key carries its own `alg` and verifies only that one, so a token can't pick
  the algorithm for a key; each signature must have its algorithm's exact length.
- **The key set comes from issuer-bound discovery, never from the token.** With `post_quantum` (and no
  `jwks_url` pinned), each key refresh reads `{base_url}/.well-known/openid-configuration`, refuses it unless
  its `issuer` is the verifier's, and fetches `pq_jwks_uri`, or `jwks_uri` where there is none. A
  `pq_jwks_uri` that isn't https on `jwks_uri`'s origin is refused. Post-quantum tokens can be turned on or off
  while a verifier runs, and ES256 keeps verifying either way.
- **Cache:** the key set's `Cache-Control` `max-age`, clamped to 30 seconds to an hour (`no-store` and
  `no-cache` count as 0), and five minutes without one; an unknown `kid` refreshes at most every 30 seconds,
  then fails; through an outage the keys in hand verify for at most an hour after they were fetched, so a key
  retired early stops verifying within the hour at worst. The other SDKs do the same.

## Amendment: the organization (December 2026)

Every organization's tokens share one issuer. A token requested for a registered resource names it as the only
audience, and a resource is registered in one organization only, but a token requested without one (a service
principal's always: client credentials take no resource) has the platform audience `qeet-id` in every organization.
A verifier for that audience that checks only `iss` and `aud` accepts another organization's token.

- **`organization_id`**, an ID or a list, on both verifiers and their `from_discovery`. The token's `organization_id`
  must be a string exactly equal to one of them, checked after `aud`; another, a missing or empty one, or one that
  isn't a string is refused with `invalid_organization`. No case folding or trimming: the server issues lowercase
  UUIDs. An empty ID or list is a `ValueError`, never "any organization".
- **Opt-in, and passed everywhere:** every documented example passes it, and `examples/protect_an_api.py` requires
  it. The Node (`organizationId`) and Go (`jwt.WithOrganizations`) SDKs do the same, so the contract stays one.
- **Runner-up: required.** Safer by default, but a verifier for a registered resource is already held to one
  organization, and it would differ from the other SDKs.
