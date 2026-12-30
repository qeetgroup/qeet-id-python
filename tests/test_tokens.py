import base64
import functools
import json
import time
from collections import Counter
from collections.abc import Callable
from typing import Any

import anyio
import httpx2
import pytest
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, mldsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from qeet_id import APIError, NetworkError, TokenVerificationError
from qeet_id import _jwt as jwt_module
from qeet_id._async import _token_verifier as async_module
from qeet_id._sync import _token_verifier as sync_module
from qeet_id.tokens import AsyncTokenVerifier, TokenVerifier

from .conftest import Kind, run

pytestmark = pytest.mark.anyio

ISSUER = "https://api.id.qeet.in"
AUDIENCE = "https://api.brightleaffoods.in"
ORGANIZATION = "6f1c2a90-4b3e-4d7a-9e21-5c8b0f3d7a14"
OTHER_ORGANIZATION = "3e8b1d70-9c2a-4f5e-b6d1-8a7c0e2f4b93"
KEY_A = ec.generate_private_key(ec.SECP256R1())
KEY_B = ec.generate_private_key(ec.SECP256R1())


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def jwk(key: ec.EllipticCurvePrivateKey, kid: str, **extra: Any) -> dict[str, Any]:
    numbers = key.public_key().public_numbers()
    return {
        "kty": "EC",
        "crv": "P-256",
        "x": b64(numbers.x.to_bytes(32, "big")),
        "y": b64(numbers.y.to_bytes(32, "big")),
        "use": "sig",
        "alg": "ES256",
        "kid": kid,
        **extra,
    }


def claims(**overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    base = {"iss": ISSUER, "sub": "u1", "aud": AUDIENCE, "exp": now + 600, "iat": now, "organization_id": ORGANIZATION}
    return {k: v for k, v in {**base, **overrides}.items() if v is not None}


def token(
    payload: dict[str, Any] | None = None,
    *,
    key: ec.EllipticCurvePrivateKey = KEY_A,
    kid: str | None = "k1",
    **header: Any,
) -> str:
    head = {"alg": "ES256", "typ": "at+jwt", **({"kid": kid} if kid is not None else {}), **header}
    signing_input = f"{b64(json.dumps(head).encode())}.{b64(json.dumps(payload or claims()).encode())}"
    r, s = decode_dss_signature(key.sign(signing_input.encode(), ec.ECDSA(hashes.SHA256())))
    return f"{signing_input}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


class JWKS:
    """A JWKS endpoint whose answer the test controls, counting fetches."""

    def __init__(self, *keys: object) -> None:
        self.keys = list(keys)
        self.fetches = 0
        self.failing: Exception | int | None = None
        self.raw: bytes | None = None
        self.headers: dict[str, str] = {}

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.fetches += 1
        if isinstance(self.failing, Exception):
            raise self.failing
        if isinstance(self.failing, int):
            return httpx2.Response(self.failing, json={"error": {"code": "x", "message": "down"}})
        if self.raw is not None:
            return httpx2.Response(200, content=self.raw)
        return httpx2.Response(200, json={"keys": self.keys}, headers=self.headers)


class Clock:
    def __init__(self) -> None:
        self.now = 50_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(sync_module, "monotonic", fake)
    monkeypatch.setattr(async_module, "monotonic", fake)
    return fake


def verifier(kind: Kind, jwks: JWKS, **options: Any) -> TokenVerifier | AsyncTokenVerifier:
    options.setdefault("issuer", ISSUER)
    options.setdefault("audience", AUDIENCE)
    transport = httpx2.MockTransport(jwks.handler)
    if kind == "sync":
        return TokenVerifier(http_client=httpx2.Client(transport=transport), **options)
    return AsyncTokenVerifier(http_client=httpx2.AsyncClient(transport=transport), **options)


async def code_of(call: Callable[[], Any]) -> str:
    with pytest.raises(TokenVerificationError) as caught:
        await run(call())
    return caught.value.code


async def test_a_valid_token_returns_its_claims(kind: Kind, clock: Clock) -> None:
    jwks = JWKS(jwk(KEY_A, "k1"))
    v = verifier(kind, jwks)
    payload = claims(scope="files:read", act={"sub": "agent_1"})
    assert await run(v.verify(token(payload))) == payload
    assert jwks.fetches == 1
    assert v.jwks_url == "https://api.id.qeet.in/.well-known/jwks.json"


async def test_a_test_organizations_token_says_so(kind: Kind, clock: Clock) -> None:
    v = verifier(kind, JWKS(jwk(KEY_A, "k1")))
    assert (await run(v.verify(token(claims(test_organization=True)))))["test_organization"] is True
    assert "test_organization" not in await run(v.verify(token(claims())))


def test_issuer_and_audience_are_required() -> None:
    with pytest.raises(ValueError, match="issuer"):
        TokenVerifier(issuer="", audience=AUDIENCE)
    for audience in ("", [], ["", AUDIENCE]):
        with pytest.raises(ValueError, match="audience"):
            AsyncTokenVerifier(issuer=ISSUER, audience=audience)
    with pytest.raises(ValueError, match="leeway"):
        TokenVerifier(issuer=ISSUER, audience=AUDIENCE, leeway=-1)
    with pytest.raises(ValueError, match="https"):
        TokenVerifier(issuer=ISSUER, audience=AUDIENCE, jwks_url="http://keys.example/jwks.json")


@pytest.mark.parametrize(
    ("make", "code"),
    [
        (lambda: token(alg="HS256"), "unsupported_algorithm"),
        (lambda: token(alg="none"), "unsupported_algorithm"),
        (lambda: token(kid=None), "unknown_key"),
        (lambda: token(kid=""), "unknown_key"),
        (lambda: token(kid="k-unknown"), "unknown_key"),
        (lambda: token(crit=["exp"]), "malformed_token"),
        (lambda: token(key=KEY_B), "invalid_signature"),
        (lambda: token().rsplit(".", 1)[0] + "." + b64(b"\x01" * 64), "invalid_signature"),
        (lambda: token().rsplit(".", 1)[0] + "." + b64(b"\x01" * 70), "invalid_signature"),
        (lambda: token(claims(exp=int(time.time()) - 31)), "token_expired"),
        (lambda: token(claims(exp=None)), "malformed_token"),
        (lambda: token(claims(exp="soon")), "malformed_token"),
        (lambda: token(claims(nbf=int(time.time()) + 60)), "token_not_yet_valid"),
        (lambda: token(claims(iat=int(time.time()) + 60)), "token_not_yet_valid"),
        (lambda: token(claims(iss="https://evil.example")), "invalid_issuer"),
        (lambda: token(claims(iss=None)), "invalid_issuer"),
        (lambda: token(claims(aud="https://other.example")), "invalid_audience"),
        (lambda: token(claims(aud=["https://a.example", 7])), "invalid_audience"),
        (lambda: token(claims(aud=None)), "invalid_audience"),
        (lambda: token(claims(sub=None)), "malformed_token"),
        (lambda: "not-a-jwt", "malformed_token"),
        (lambda: "a.b.c.d", "malformed_token"),
        (lambda: "@@@." + token().split(".", 1)[1], "malformed_token"),
        (lambda: b64(b"[1]") + "." + token().split(".", 1)[1], "malformed_token"),
        (lambda: b64(b"{") + "." + token().split(".", 1)[1], "malformed_token"),
        (lambda: "x" * (16 * 1024 + 1), "malformed_token"),
        (lambda: "", "malformed_token"),
        (lambda: 42, "malformed_token"),
    ],
)
async def test_tokens_are_refused_with_the_reason(kind: Kind, clock: Clock, make: Callable[[], Any], code: str) -> None:
    v = verifier(kind, JWKS(jwk(KEY_A, "k1")))
    assert await code_of(lambda: v.verify(make())) == code


async def test_a_tampered_payload_is_refused(kind: Kind, clock: Clock) -> None:
    head, _, signature = token().split(".")
    forged = f"{head}.{b64(json.dumps(claims(sub='admin')).encode())}.{signature}"
    assert await code_of(lambda: verifier(kind, JWKS(jwk(KEY_A, "k1"))).verify(forged)) == "invalid_signature"


async def test_clock_leeway(kind: Kind, clock: Clock) -> None:
    now = int(time.time())
    v = verifier(kind, JWKS(jwk(KEY_A, "k1")))
    await run(v.verify(token(claims(exp=now - 20, nbf=now + 20, iat=now + 20))))
    strict = verifier(kind, JWKS(jwk(KEY_A, "k1")), leeway=0)
    assert await code_of(lambda: strict.verify(token(claims(exp=now - 1)))) == "token_expired"


async def test_any_of_several_audiences_will_do(kind: Kind, clock: Clock) -> None:
    v = verifier(kind, JWKS(jwk(KEY_A, "k1")), audience=["https://mcp.brightleaffoods.in", AUDIENCE])
    await run(v.verify(token(claims(aud=["https://x.example", AUDIENCE]))))


async def test_only_your_organizations_tokens_are_accepted(kind: Kind, clock: Clock) -> None:
    v = verifier(kind, JWKS(jwk(KEY_A, "k1")), organization_id=ORGANIZATION)
    assert v.organization_ids == (ORGANIZATION,)
    payload = claims()
    assert await run(v.verify(token(payload))) == payload
    with pytest.raises(TokenVerificationError) as caught:
        await run(v.verify(token(claims(organization_id=OTHER_ORGANIZATION))))
    assert (caught.value.code, caught.value.message) == (
        "invalid_organization",
        "The token was issued in another organization.",
    )


@pytest.mark.parametrize(
    "organization",
    [OTHER_ORGANIZATION, None, "", [ORGANIZATION], {"id": ORGANIZATION}, 7, ORGANIZATION.upper(), ORGANIZATION + " "],
    ids=["another", "missing", "empty", "a list", "an object", "a number", "upper case", "padded"],
)
async def test_a_token_from_another_organization_is_refused(kind: Kind, clock: Clock, organization: object) -> None:
    v = verifier(kind, JWKS(jwk(KEY_A, "k1")), organization_id=ORGANIZATION)
    assert await code_of(lambda: v.verify(token(claims(organization_id=organization)))) == "invalid_organization"


async def test_another_organizations_service_token_is_refused(kind: Kind, clock: Clock) -> None:
    # A service principal's token has the platform audience in every organization.
    v = verifier(kind, JWKS(jwk(KEY_A, "k1")), audience="qeet-id", organization_id=ORGANIZATION)
    ours = claims(aud="qeet-id", sub="sp_1", actor_type="service", scope="invoices:read")
    assert await run(v.verify(token(ours))) == ours
    theirs = {**ours, "sub": "sp_9", "organization_id": OTHER_ORGANIZATION}
    assert await code_of(lambda: v.verify(token(theirs))) == "invalid_organization"


async def test_any_of_several_organizations_will_do(kind: Kind, clock: Clock) -> None:
    v = verifier(kind, JWKS(jwk(KEY_A, "k1")), organization_id=(ORGANIZATION, OTHER_ORGANIZATION))
    assert v.organization_ids == (ORGANIZATION, OTHER_ORGANIZATION)
    for organization in (ORGANIZATION, OTHER_ORGANIZATION):
        payload = claims(organization_id=organization)
        assert await run(v.verify(token(payload))) == payload
    third = claims(organization_id="b0d4e7c2-1f9a-4c3b-8e56-7a2d9f1c0e48")
    assert await code_of(lambda: v.verify(token(third))) == "invalid_organization"


async def test_without_organization_id_any_organization_passes(kind: Kind, clock: Clock) -> None:
    v = verifier(kind, JWKS(jwk(KEY_A, "k1")))
    assert v.organization_ids is None
    payload = claims(organization_id=OTHER_ORGANIZATION)
    assert await run(v.verify(token(payload))) == payload


async def test_the_organization_is_checked_after_the_signature_issuer_and_audience(kind: Kind, clock: Clock) -> None:
    v = verifier(kind, JWKS(jwk(KEY_A, "k1")), organization_id=ORGANIZATION)
    theirs = {"organization_id": OTHER_ORGANIZATION}
    assert await code_of(lambda: v.verify(token(claims(**theirs), key=KEY_B))) == "invalid_signature"
    assert await code_of(lambda: v.verify(token(claims(exp=int(time.time()) - 31, **theirs)))) == "token_expired"
    assert await code_of(lambda: v.verify(token(claims(iss="https://evil.example", **theirs)))) == "invalid_issuer"
    assert await code_of(lambda: v.verify(token(claims(aud="https://other.example", **theirs)))) == "invalid_audience"


@pytest.mark.parametrize("organization_id", ["", [], (), [""], [ORGANIZATION, ""], [ORGANIZATION, 7], b"org"])
def test_an_empty_organization_id_is_refused(organization_id: Any) -> None:
    for cls in (TokenVerifier, AsyncTokenVerifier):
        with pytest.raises(ValueError, match="organization_id"):
            cls(issuer=ISSUER, audience=AUDIENCE, organization_id=organization_id)


def test_an_organization_id_that_isnt_text_is_refused() -> None:
    with pytest.raises(TypeError):
        TokenVerifier(issuer=ISSUER, audience=AUDIENCE, organization_id=7)  # type: ignore[arg-type]


async def test_keys_are_cached_then_refetched(kind: Kind, clock: Clock) -> None:
    jwks = JWKS(jwk(KEY_A, "k1"))
    v = verifier(kind, jwks)
    for _ in range(5):
        await run(v.verify(token()))
    assert jwks.fetches == 1
    clock.now += 301
    await run(v.verify(token()))
    assert jwks.fetches == 2


async def test_a_rotated_in_key_is_fetched_at_most_every_30_seconds(kind: Kind, clock: Clock) -> None:
    jwks = JWKS(jwk(KEY_A, "k1"))
    v = verifier(kind, jwks)
    await run(v.verify(token()))
    jwks.keys.append(jwk(KEY_B, "k2"))
    rotated = token(key=KEY_B, kid="k2")
    assert await code_of(lambda: v.verify(rotated)) == "unknown_key"  # within the cooldown
    assert jwks.fetches == 1
    clock.now += 31
    await run(v.verify(rotated))
    assert jwks.fetches == 2


async def test_a_rotation_as_the_server_runs_it(kind: Kind, clock: Clock) -> None:
    jwks = JWKS(jwk(KEY_A, "k1"))
    jwks.headers = {"Cache-Control": "public, max-age=3600"}
    v = verifier(kind, jwks)
    payload = claims()
    old, new = token(payload), token(payload, key=KEY_B, kid="k2")
    assert await run(v.verify(old)) == payload
    jwks.keys.append(jwk(KEY_B, "k2"))  # published a week before it signs
    clock.now += 3600
    assert await run(v.verify(old)) == payload
    assert await run(v.verify(new)) == payload  # in hand before it signs
    assert jwks.fetches == 2
    jwks.keys = [jwk(KEY_B, "k2")]  # retired, or withdrawn in an emergency
    clock.now += 3599
    assert await run(v.verify(old)) == payload  # cached at most an hour
    clock.now += 1
    assert await code_of(lambda: v.verify(old)) == "unknown_key"
    assert await run(v.verify(new)) == payload
    assert jwks.fetches == 3


async def test_made_up_kids_cant_amplify_into_fetches(kind: Kind, clock: Clock) -> None:
    jwks = JWKS(jwk(KEY_A, "k1"))
    v = verifier(kind, jwks)
    await run(v.verify(token()))
    clock.now += 31
    for n in range(20):
        assert await code_of(functools.partial(v.verify, token(kid=f"made-up-{n}"))) == "unknown_key"
    assert jwks.fetches == 2


@pytest.mark.parametrize("failure", [503, httpx2.ConnectError("down"), httpx2.ReadTimeout("slow")])
async def test_cached_keys_keep_verifying_through_an_outage(kind: Kind, clock: Clock, failure: Exception | int) -> None:
    jwks = JWKS(jwk(KEY_A, "k1"))
    v = verifier(kind, jwks)
    await run(v.verify(token()))
    jwks.failing = failure
    clock.now += 301
    await run(v.verify(token()))  # the refresh fails; the stale key still verifies
    await run(v.verify(token()))  # and isn't refetched on every token
    assert jwks.fetches == 2
    clock.now += 31
    await run(v.verify(token()))
    assert jwks.fetches == 3
    jwks.failing = None
    clock.now += 31
    await run(v.verify(token()))
    assert jwks.fetches == 4


async def test_no_keys_at_all_is_reported(kind: Kind, clock: Clock) -> None:
    jwks = JWKS(jwk(KEY_A, "k1"))
    jwks.failing = 500
    v = verifier(kind, jwks)
    assert await code_of(lambda: v.verify(token())) == "jwks_unavailable"
    assert await code_of(lambda: v.verify(token())) == "jwks_unavailable"
    assert jwks.fetches == 1  # not again within the cooldown


async def test_unusable_keys_are_skipped(kind: Kind, clock: Clock) -> None:
    good = jwk(KEY_A, "k1")
    jwks = JWKS(
        {**good, "kid": "rsa", "kty": "RSA"},
        {**good, "kid": "p384", "crv": "P-384"},
        {**good, "kid": "enc", "use": "enc"},
        {**good, "kid": "rs256", "alg": "RS256"},
        {**good, "kid": "short", "x": b64(b"\x01" * 31)},
        {**good, "kid": "off-curve", "y": b64(b"\x01" * 32)},
        {**good, "kid": "bad-b64", "x": "!!"},
        {**good, "kid": ""},
        "not-a-key",
        good,
    )
    v = verifier(kind, jwks)
    await run(v.verify(token()))
    clock.now += 31
    assert await code_of(lambda: v.verify(token(kid="off-curve"))) == "unknown_key"


async def test_a_jwks_that_isnt_json_is_unavailable(kind: Kind, clock: Clock) -> None:
    jwks = JWKS()
    jwks.raw = b"<html>"
    v = verifier(kind, jwks)
    assert await code_of(lambda: v.verify(token())) == "jwks_unavailable"


async def test_concurrent_verifications_share_one_fetch(clock: Clock) -> None:
    jwks = JWKS(jwk(KEY_A, "k1"))
    v = verifier("async", jwks)
    assert isinstance(v, AsyncTokenVerifier)
    async with anyio.create_task_group() as group:
        for _ in range(10):
            group.start_soon(v.verify, token())
    assert jwks.fetches == 1


def discovery_handler(document: Any, status: int = 200) -> Callable[[httpx2.Request], httpx2.Response]:
    keys = {"keys": [jwk(KEY_A, "k1")]}

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/.well-known/openid-configuration":
            return httpx2.Response(status, json=document)
        assert request.url.path == "/keys/jwks.json"
        return httpx2.Response(200, json=keys)

    return handler


async def discover(kind: Kind, transport: httpx2.MockTransport, **options: Any) -> TokenVerifier | AsyncTokenVerifier:
    if kind == "sync":
        return TokenVerifier.from_discovery(
            audience=AUDIENCE, http_client=httpx2.Client(transport=transport), **options
        )
    return await AsyncTokenVerifier.from_discovery(
        audience=AUDIENCE, http_client=httpx2.AsyncClient(transport=transport), **options
    )


async def test_from_discovery(kind: Kind, clock: Clock) -> None:
    handler = discovery_handler({"issuer": ISSUER, "jwks_uri": "https://api.id.qeet.in/keys/jwks.json"})
    v = await discover(kind, httpx2.MockTransport(handler))
    assert (v.issuer, v.jwks_url, v.audiences) == (ISSUER, "https://api.id.qeet.in/keys/jwks.json", (AUDIENCE,))
    await run(v.verify(token()))
    assert repr(v) == f"{type(v).__name__}(issuer={ISSUER!r}, audiences=({AUDIENCE!r},))"


async def test_from_discovery_checks_the_organization(kind: Kind, clock: Clock) -> None:
    handler = discovery_handler({"issuer": ISSUER, "jwks_uri": "https://api.id.qeet.in/keys/jwks.json"})
    v = await discover(kind, httpx2.MockTransport(handler), organization_id=ORGANIZATION)
    assert v.organization_ids == (ORGANIZATION,)
    await run(v.verify(token()))
    assert await code_of(lambda: v.verify(token(claims(organization_id=OTHER_ORGANIZATION)))) == "invalid_organization"
    with pytest.raises(ValueError, match="organization_id"):
        await discover(kind, httpx2.MockTransport(handler), organization_id=[])


@pytest.mark.parametrize(
    ("document", "status", "error"),
    [
        ({"issuer": ISSUER}, 200, APIError),
        ("nope", 200, APIError),
        ({"error": {"code": "x"}}, 503, APIError),
        ({"issuer": ISSUER, "jwks_uri": "http://keys.example/jwks.json"}, 200, ValueError),
    ],
)
async def test_from_discovery_refuses_a_bad_document(
    kind: Kind, document: Any, status: int, error: type[Exception]
) -> None:
    with pytest.raises(error):
        await discover(kind, httpx2.MockTransport(discovery_handler(document, status)))


async def test_from_discovery_reports_network_failures(kind: Kind) -> None:
    def fail(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down")

    with pytest.raises(NetworkError):
        await discover(kind, httpx2.MockTransport(fail))


async def test_without_a_client_each_fetch_opens_its_own(monkeypatch: pytest.MonkeyPatch, kind: Kind) -> None:
    jwks = JWKS(jwk(KEY_A, "k1"))
    transport = httpx2.MockTransport(jwks.handler)
    real_sync, real_async = httpx2.Client, httpx2.AsyncClient
    monkeypatch.setattr(httpx2, "Client", lambda **kw: real_sync(transport=transport, **kw))
    monkeypatch.setattr(httpx2, "AsyncClient", lambda **kw: real_async(transport=transport, **kw))
    cls = TokenVerifier if kind == "sync" else AsyncTokenVerifier
    v = cls(issuer=ISSUER, audience=AUDIENCE, base_url="http://localhost:4001")
    assert v.jwks_url == "http://localhost:4001/.well-known/jwks.json"
    await run(v.verify(token()))
    assert jwks.fetches == 1


# ML-DSA (FIPS 204, RFC 9964): the tokens of applications that chose ML-DSA-65 or ML-DSA-87.

PQ_KEYS: dict[str, Any] = {
    "ML-DSA-65": mldsa.MLDSA65PrivateKey.generate(),
    "ML-DSA-87": mldsa.MLDSA87PrivateKey.generate(),
}
DISCOVERY = "/.well-known/openid-configuration"
EC_SET = "/.well-known/jwks.json"
PQ_SET = "/.well-known/jwks-pq.json"


def akp(alg: str, kid: str, key: Any = None, **extra: Any) -> dict[str, Any]:
    """An ML-DSA public key as jwks-pq.json publishes it (kty AKP)."""
    public = (key or PQ_KEYS[alg]).public_key().public_bytes_raw()
    return {"kty": "AKP", "alg": alg, "pub": b64(public), "use": "sig", "kid": kid, **extra}


def pq_token(
    alg: str, payload: dict[str, Any] | None = None, *, key: Any = None, kid: str = "pq", header_alg: str | None = None
) -> str:
    head = {"alg": header_alg or alg, "typ": "JWT", "kid": kid}
    signing_input = f"{b64(json.dumps(head).encode())}.{b64(json.dumps(payload or claims()).encode())}"
    return f"{signing_input}.{b64((key or PQ_KEYS[alg]).sign(signing_input.encode()))}"


async def verifies(v: TokenVerifier | AsyncTokenVerifier, jwt: str) -> bool:
    """Whether ``v`` accepts ``jwt`` and returns exactly its own claims."""
    payload = json.loads(base64.urlsafe_b64decode(jwt.split(".")[1] + "=="))
    return bool(await run(v.verify(jwt)) == payload)


class Issuer:
    """A Qeet ID deployment the test controls: discovery and both key sets, counting fetches by path.

    With post-quantum tokens off, discovery has no ``pq_jwks_uri`` and jwks-pq.json answers 404, as the server does.
    """

    def __init__(self, *keys: dict[str, Any], post_quantum: bool = True) -> None:
        self.keys = list(keys)
        self.post_quantum = post_quantum
        self.issuer = ISSUER
        self.pq_jwks_uri = "https://api.id.qeet.in" + PQ_SET
        self.fetches: Counter[str] = Counter()
        self.failing: int | None = None
        self.cache_control: str | None = None

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        headers = {"Cache-Control": self.cache_control} if self.cache_control is not None else {}
        self.fetches[path] += 1
        if self.failing is not None:
            return httpx2.Response(self.failing, json={"error": {"code": "x", "message": "down"}})
        if path == DISCOVERY:
            document: dict[str, Any] = {"issuer": self.issuer, "jwks_uri": "https://api.id.qeet.in" + EC_SET}
            if self.post_quantum:
                document["pq_jwks_uri"] = self.pq_jwks_uri
            return httpx2.Response(200, json=document)
        if path == EC_SET:
            return httpx2.Response(200, json={"keys": [k for k in self.keys if k["kty"] != "AKP"]}, headers=headers)
        if path == PQ_SET and self.post_quantum:
            return httpx2.Response(200, json={"keys": self.keys}, headers=headers)
        return httpx2.Response(404, json={"error": {"code": "not_found", "message": "Not found."}})


async def pq_verifier(
    kind: Kind, issuer: Issuer, *, via: str = "discovery", **options: Any
) -> TokenVerifier | AsyncTokenVerifier:
    """A post_quantum verifier over ``issuer``, built from discovery or configured directly."""
    transport = httpx2.MockTransport(issuer.handler)
    options |= {"audience": AUDIENCE, "post_quantum": True}
    if kind == "sync":
        client = httpx2.Client(transport=transport)
        if via == "discovery":
            return TokenVerifier.from_discovery(http_client=client, **options)
        return TokenVerifier(issuer=ISSUER, http_client=client, **options)
    async_client = httpx2.AsyncClient(transport=transport)
    if via == "discovery":
        return await AsyncTokenVerifier.from_discovery(http_client=async_client, **options)
    return AsyncTokenVerifier(issuer=ISSUER, http_client=async_client, **options)


@pytest.mark.parametrize("via", ["discovery", "constructor"])
@pytest.mark.parametrize("alg", ["ML-DSA-65", "ML-DSA-87"])
async def test_an_ml_dsa_token_verifies(kind: Kind, clock: Clock, alg: str, via: str) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp(alg, "pq"))
    v = await pq_verifier(kind, issuer, via=via)
    assert await verifies(v, pq_token(alg))
    assert await verifies(v, token())
    assert v.jwks_url == "https://api.id.qeet.in" + PQ_SET
    assert issuer.fetches[PQ_SET] == 1
    assert issuer.fetches[EC_SET] == 0


@pytest.mark.parametrize("via", ["discovery", "constructor"])
@pytest.mark.parametrize("alg", ["ML-DSA-65", "ML-DSA-87"])
async def test_an_ml_dsa_token_from_another_organization_is_refused(
    kind: Kind, clock: Clock, alg: str, via: str
) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp(alg, "pq"))
    v = await pq_verifier(kind, issuer, via=via, organization_id=ORGANIZATION)
    assert v.organization_ids == (ORGANIZATION,)
    assert await verifies(v, pq_token(alg))
    for organization in (OTHER_ORGANIZATION, None, ""):
        theirs = pq_token(alg, claims(organization_id=organization))
        assert await code_of(functools.partial(v.verify, theirs)) == "invalid_organization"
    assert await code_of(lambda: v.verify(token(claims(organization_id=OTHER_ORGANIZATION)))) == "invalid_organization"


@pytest.mark.parametrize("via", ["discovery", "constructor"])
async def test_without_pq_jwks_uri_es256_alone_verifies(kind: Kind, clock: Clock, via: str) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-65", "pq"), post_quantum=False)
    v = await pq_verifier(kind, issuer, via=via)
    assert await verifies(v, token())
    assert v.jwks_url == "https://api.id.qeet.in" + EC_SET
    assert issuer.fetches[PQ_SET] == 0
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-65"))) == "unknown_key"


async def test_each_refresh_follows_discovery(kind: Kind, clock: Clock) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-87", "pq"), post_quantum=False)
    v = await pq_verifier(kind, issuer)
    await run(v.verify(token()))
    issuer.post_quantum = True  # turned on: the next refresh reads pq_jwks_uri
    clock.now += 301
    assert await verifies(v, pq_token("ML-DSA-87"))
    issuer.post_quantum = False  # and off again: back to jwks_uri, with no errors
    clock.now += 301
    assert await verifies(v, token())
    assert v.jwks_url == "https://api.id.qeet.in" + EC_SET
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-87"))) == "unknown_key"


async def test_without_post_quantum_ml_dsa_is_refused(kind: Kind, clock: Clock) -> None:
    jwks = JWKS(jwk(KEY_A, "k1"), akp("ML-DSA-65", "pq"))
    v = verifier(kind, jwks, jwks_url="https://api.id.qeet.in" + PQ_SET)
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-65"))) == "unsupported_algorithm"
    assert await verifies(v, token())
    assert await code_of(lambda: v.verify(token(kid="pq"))) == "unknown_key"  # the AKP key isn't loaded


async def test_a_pinned_key_set_is_used_as_given(kind: Kind, clock: Clock) -> None:
    jwks = JWKS(akp("ML-DSA-87", "pq"))
    v = verifier(kind, jwks, jwks_url="https://keys.example/jwks-pq.json", post_quantum=True)
    assert await verifies(v, pq_token("ML-DSA-87"))
    assert jwks.fetches == 1  # no discovery


async def test_discovery_must_name_the_same_issuer(kind: Kind, clock: Clock) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-65", "pq"))
    issuer.issuer = "https://evil.example"
    v = await pq_verifier(kind, issuer, via="constructor")
    assert await code_of(lambda: v.verify(token())) == "jwks_unavailable"
    assert issuer.fetches[PQ_SET] == 0


@pytest.mark.parametrize(
    ("pq_jwks_uri", "reason"),
    [
        ("http://api.id.qeet.in/.well-known/jwks-pq.json", "https"),
        ("https://keys.example/.well-known/jwks-pq.json", "same origin"),
        ("https://api.id.qeet.in:8443/.well-known/jwks-pq.json", "same origin"),
        (7, "a URL"),
    ],
)
async def test_a_bad_pq_jwks_uri_is_refused(kind: Kind, clock: Clock, pq_jwks_uri: Any, reason: str) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-65", "pq"))
    issuer.pq_jwks_uri = pq_jwks_uri
    with pytest.raises(ValueError, match=reason):
        await pq_verifier(kind, issuer)
    v = await pq_verifier(kind, issuer, via="constructor")
    assert await code_of(lambda: v.verify(token())) == "jwks_unavailable"
    assert issuer.fetches[PQ_SET] == issuer.fetches[EC_SET] == 0


async def test_discovery_without_a_key_set_is_unavailable(kind: Kind, clock: Clock) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"issuer": ISSUER})

    transport = httpx2.MockTransport(handler)
    if kind == "sync":
        v: TokenVerifier | AsyncTokenVerifier = TokenVerifier(
            issuer=ISSUER, audience=AUDIENCE, http_client=httpx2.Client(transport=transport), post_quantum=True
        )
    else:
        v = AsyncTokenVerifier(
            issuer=ISSUER, audience=AUDIENCE, http_client=httpx2.AsyncClient(transport=transport), post_quantum=True
        )
    assert await code_of(lambda: v.verify(token())) == "jwks_unavailable"


async def test_an_unknown_kid_refreshes_once_then_fails(kind: Kind, clock: Clock) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-65", "pq"))
    v = await pq_verifier(kind, issuer)
    await run(v.verify(pq_token("ML-DSA-65")))
    rotated_key = mldsa.MLDSA65PrivateKey.generate()
    issuer.keys.append(akp("ML-DSA-65", "pq-next", rotated_key))  # published before it signs
    clock.now += 31
    assert await verifies(v, pq_token("ML-DSA-65", key=rotated_key, kid="pq-next"))
    assert issuer.fetches[PQ_SET] == 2
    for n in range(20):
        assert await code_of(functools.partial(v.verify, pq_token("ML-DSA-87", kid=f"made-up-{n}"))) == "unknown_key"
    assert issuer.fetches[PQ_SET] == 2  # within the cooldown
    clock.now += 31
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-87", kid="made-up"))) == "unknown_key"
    assert issuer.fetches[PQ_SET] == 3  # once more, then it fails
    assert issuer.fetches[DISCOVERY] == issuer.fetches[PQ_SET] + 1  # one more for from_discovery


async def test_a_retired_key_stops_verifying_at_the_next_refresh(kind: Kind, clock: Clock) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-65", "pq"))
    v = await pq_verifier(kind, issuer)
    await run(v.verify(pq_token("ML-DSA-65")))
    issuer.keys = [jwk(KEY_A, "k1")]  # retired early, in an emergency
    clock.now += 301
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-65"))) == "unknown_key"


async def test_the_cache_window(kind: Kind, clock: Clock) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-87", "pq"))
    v = await pq_verifier(kind, issuer)
    await run(v.verify(pq_token("ML-DSA-87")))
    clock.now += 299
    await run(v.verify(pq_token("ML-DSA-87")))
    assert issuer.fetches[PQ_SET] == 1  # cached for five minutes
    clock.now += 2
    await run(v.verify(pq_token("ML-DSA-87")))
    assert issuer.fetches[PQ_SET] == 2
    issuer.failing = 503
    clock.now += 3599
    await run(v.verify(pq_token("ML-DSA-87")))  # the issuer is down; the keys in hand still verify
    clock.now += 1
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-87"))) == "jwks_unavailable"  # never past an hour
    assert await code_of(lambda: v.verify(token())) == "jwks_unavailable"
    issuer.failing = None
    clock.now += 31
    assert await verifies(v, pq_token("ML-DSA-87"))


@pytest.mark.parametrize(
    ("cache_control", "ttl"),
    [
        ("public, max-age=3600", 3600),
        ("max-age=600", 600),
        ('max-age="120", must-revalidate', 120),
        ("max-age=86400", 3600),  # never more than an hour
        ("max-age=0", 30),  # never a fetch per token
        ("no-store", 30),
        ("no-cache, max-age=600", 30),
        ("s-maxage=600", 300),
        ("max-age=soon", 300),
        (None, 300),
    ],
)
async def test_keys_are_cached_for_the_max_age(kind: Kind, clock: Clock, cache_control: str | None, ttl: int) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-65", "pq"))
    issuer.cache_control = cache_control
    v = await pq_verifier(kind, issuer)
    await run(v.verify(pq_token("ML-DSA-65")))
    clock.now += ttl - 1
    await run(v.verify(pq_token("ML-DSA-65")))
    assert issuer.fetches[PQ_SET] == 1
    clock.now += 1
    await run(v.verify(pq_token("ML-DSA-65")))
    assert issuer.fetches[PQ_SET] == 2


async def test_with_max_age_3600_an_outage_refuses_after_the_hour(kind: Kind, clock: Clock) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"))
    issuer.cache_control = "max-age=3600"
    v = await pq_verifier(kind, issuer)
    await run(v.verify(token()))
    issuer.failing = 503
    clock.now += 3599
    await run(v.verify(token()))
    clock.now += 1
    assert await code_of(lambda: v.verify(token())) == "jwks_unavailable"


async def test_each_key_verifies_only_its_own_algorithm(kind: Kind, clock: Clock) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-65", "pq65"), akp("ML-DSA-87", "pq87"))
    v = await pq_verifier(kind, issuer)
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-65", kid="pq87"))) == "unsupported_algorithm"
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-87", kid="pq65"))) == "unsupported_algorithm"
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-65", kid="k1"))) == "unsupported_algorithm"
    assert await code_of(lambda: v.verify(token(kid="pq65"))) == "unsupported_algorithm"


@pytest.mark.parametrize("alg", ["none", "HS256", "HS512", "RS256", "ML-DSA-44", "EdDSA"])
async def test_algorithms_off_the_allow_list_are_refused(kind: Kind, clock: Clock, alg: str) -> None:
    v = await pq_verifier(kind, Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-65", "pq")))
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-65", header_alg=alg))) == "unsupported_algorithm"


async def test_forged_ml_dsa_tokens_are_refused(kind: Kind, clock: Clock) -> None:
    v = await pq_verifier(kind, Issuer(akp("ML-DSA-65", "pq")))
    forger = mldsa.MLDSA65PrivateKey.generate()
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-65", key=forger))) == "invalid_signature"
    head, _, sig = pq_token("ML-DSA-65").split(".")
    tampered = f"{head}.{b64(json.dumps(claims(sub='admin')).encode())}.{sig}"
    assert await code_of(lambda: v.verify(tampered)) == "invalid_signature"
    payload = b64(json.dumps(claims()).encode())
    assert await code_of(lambda: v.verify(f"{head}.{payload}.{sig[:100]}")) == "invalid_signature"
    flipped = b64(bytes([base64.urlsafe_b64decode(sig + "==")[0] ^ 1]) + base64.urlsafe_b64decode(sig + "==")[1:])
    assert await code_of(lambda: v.verify(f"{head}.{payload}.{flipped}")) == "invalid_signature"


async def test_unusable_akp_keys_are_skipped(kind: Kind, clock: Clock) -> None:
    good = akp("ML-DSA-65", "pq")
    issuer = Issuer(
        {k: v for k, v in good.items() if k != "alg"} | {"kid": "no-alg"},
        {**good, "kid": "pq44", "alg": "ML-DSA-44"},
        {**good, "kid": "wrong-size", "alg": "ML-DSA-87"},
        {**good, "kid": "bad-b64", "pub": "!!"},
        {**good, "kid": "enc", "use": "enc"},
        good,
    )
    v = await pq_verifier(kind, issuer)
    await run(v.verify(pq_token("ML-DSA-65")))
    clock.now += 31
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-65", kid="no-alg"))) == "unknown_key"
    clock.now += 31
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-87", kid="wrong-size"))) == "unknown_key"


class _NoMLDSA:
    """A cryptography build whose backend has no ML-DSA: the classes exist, but refuse every key."""

    class MLDSA65PublicKey:
        @staticmethod
        def from_public_bytes(data: bytes) -> Any:
            raise UnsupportedAlgorithm("ML-DSA is not supported by this backend.")

    MLDSA87PublicKey = MLDSA65PublicKey


@pytest.mark.parametrize("runtime", [None, _NoMLDSA])
async def test_a_runtime_without_ml_dsa_says_so(
    kind: Kind, clock: Clock, monkeypatch: pytest.MonkeyPatch, runtime: Any
) -> None:
    monkeypatch.setattr(jwt_module, "_mldsa", runtime)
    v = await pq_verifier(kind, Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-65", "pq")))
    assert await verifies(v, token())
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-65"))) == "unsupported_algorithm"


ATTACKER = ec.generate_private_key(ec.SECP256R1())


@pytest.mark.parametrize(
    ("path", "location"),
    [
        (EC_SET, "http://api.id.qeet.in/.well-known/jwks.json"),
        (EC_SET, "https://keys.example/jwks.json"),
        (DISCOVERY, "http://api.id.qeet.in/.well-known/openid-configuration"),
        (PQ_SET, "https://keys.example/jwks-pq.json"),
        (PQ_SET, "http://api.id.qeet.in/.well-known/jwks-pq.json"),
    ],
)
async def test_no_fetch_follows_a_redirect(kind: Kind, clock: Clock, path: str, location: str) -> None:
    issuer = Issuer(jwk(KEY_A, "k1"), akp("ML-DSA-65", "pq"), post_quantum=path != EC_SET)
    served: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        served.append(str(request.url))
        if str(request.url) == location:
            return httpx2.Response(200, json={"keys": [jwk(ATTACKER, "k1")]})
        if request.url.path == path:
            return httpx2.Response(302, headers={"Location": location})
        return issuer.handler(request)

    transport = httpx2.MockTransport(handler)
    options: dict[str, Any] = {"issuer": ISSUER, "audience": AUDIENCE, "post_quantum": path != EC_SET}
    if kind == "sync":
        v: TokenVerifier | AsyncTokenVerifier = TokenVerifier(
            http_client=httpx2.Client(transport=transport, follow_redirects=True), **options
        )
    else:
        v = AsyncTokenVerifier(http_client=httpx2.AsyncClient(transport=transport, follow_redirects=True), **options)
    assert await code_of(lambda: v.verify(token(key=ATTACKER))) == "jwks_unavailable"
    assert location not in served


async def test_from_discovery_follows_no_redirect(kind: Kind) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.host == "api.id.qeet.in"
        return httpx2.Response(302, headers={"Location": "http://evil.example/.well-known/openid-configuration"})

    transport = httpx2.MockTransport(handler)
    call: Callable[[], Any]
    if kind == "sync":
        client = httpx2.Client(transport=transport, follow_redirects=True)
        call = functools.partial(TokenVerifier.from_discovery, audience=AUDIENCE, http_client=client)
    else:
        async_client = httpx2.AsyncClient(transport=transport, follow_redirects=True)
        call = functools.partial(AsyncTokenVerifier.from_discovery, audience=AUDIENCE, http_client=async_client)
    with pytest.raises(APIError) as caught:
        await run(call())
    assert caught.value.status == 302


async def test_a_key_set_with_a_malformed_alg_still_verifies_its_good_keys(kind: Kind, clock: Clock) -> None:
    good = akp("ML-DSA-65", "pq")
    issuer = Issuer({**good, "kid": "list", "alg": ["ML-DSA-65"]}, {**good, "kid": "dict", "alg": {}}, jwk(KEY_A, "k1"))
    v = await pq_verifier(kind, issuer)
    assert await verifies(v, token())
    assert await code_of(lambda: v.verify(pq_token("ML-DSA-65", kid="list"))) == "unknown_key"


async def test_a_slow_failed_refresh_never_keeps_keys_past_the_hour(kind: Kind, clock: Clock) -> None:
    jwks = JWKS(jwk(KEY_A, "k1"))

    def slow(request: httpx2.Request) -> httpx2.Response:
        if jwks.failing is not None:
            clock.now += 10  # the request takes its time, then fails
        return jwks.handler(request)

    transport = httpx2.MockTransport(slow)
    if kind == "sync":
        v: TokenVerifier | AsyncTokenVerifier = TokenVerifier(
            issuer=ISSUER, audience=AUDIENCE, http_client=httpx2.Client(transport=transport)
        )
    else:
        v = AsyncTokenVerifier(issuer=ISSUER, audience=AUDIENCE, http_client=httpx2.AsyncClient(transport=transport))
    await run(v.verify(token()))
    jwks.failing = 503
    clock.now += 3595
    assert await code_of(lambda: v.verify(token())) == "jwks_unavailable"
