"""The sources of a workload's own token: files, the environment, and the platforms' token services."""

import json
from pathlib import Path

import httpx2
import pytest

from qeet_id.workload import (
    IdentityTokenError,
    azure_managed_identity_token,
    github_actions_identity_token,
    google_identity_token,
    identity_token_from_env,
    identity_token_from_file,
)


def service(answer: httpx2.Response, seen: list[httpx2.Request]) -> httpx2.Client:
    """A client whose requests ``answer`` and are kept in ``seen``."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return answer

    return httpx2.Client(transport=httpx2.MockTransport(handler))


def test_a_file_is_read_again_at_every_call(tmp_path: Path) -> None:
    path = tmp_path / "token"
    path.write_text("one\n")
    source = identity_token_from_file(str(path))
    assert source() == "one"
    path.write_text("two")
    assert source() == "two"
    path.write_text("  ")
    with pytest.raises(IdentityTokenError, match="empty"):
        source()
    path.write_text("a" * (64 * 1024 + 1))
    with pytest.raises(IdentityTokenError, match="bytes"):
        source()
    with pytest.raises(IdentityTokenError, match="can't be read"):
        identity_token_from_file(str(tmp_path / "missing"))()


def test_an_environment_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QEET_ID_TOKEN", "eyJ.gitlab")
    assert identity_token_from_env("QEET_ID_TOKEN")() == "eyJ.gitlab"
    monkeypatch.delenv("QEET_ID_TOKEN")
    with pytest.raises(IdentityTokenError, match="not set"):
        identity_token_from_env("QEET_ID_TOKEN")()


def test_github_actions_asks_the_runner(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_URL", "https://pipelines.example/token?api-version=2.0")
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "runner-secret")
    seen: list[httpx2.Request] = []
    client = service(httpx2.Response(200, json={"count": 1, "value": "eyJ.github"}), seen)
    assert github_actions_identity_token("https://id.qeet.in", http_client=client)() == "eyJ.github"
    assert seen[0].url.params["audience"] == "https://id.qeet.in"
    assert seen[0].url.params["api-version"] == "2.0"
    assert seen[0].headers["authorization"] == "bearer runner-secret"
    monkeypatch.delenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
    with pytest.raises(IdentityTokenError, match="id-token: write"):
        github_actions_identity_token("a", http_client=client)()


def test_google_asks_the_metadata_server() -> None:
    seen: list[httpx2.Request] = []
    client = service(httpx2.Response(200, content=b"eyJ.google\n"), seen)
    assert google_identity_token("https://id.qeet.in", http_client=client)() == "eyJ.google"
    assert seen[0].url.host == "metadata.google.internal"
    assert seen[0].url.params["format"] == "full"
    assert seen[0].headers["metadata-flavor"] == "Google"


def test_azure_asks_imds_or_app_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("IDENTITY_ENDPOINT", raising=False)
    monkeypatch.delenv("IDENTITY_HEADER", raising=False)
    seen: list[httpx2.Request] = []
    client = service(httpx2.Response(200, json={"access_token": "eyJ.azure"}), seen)
    source = azure_managed_identity_token("api://app", client_id="mi", http_client=client)
    assert source() == "eyJ.azure"
    assert seen[0].url.host == "169.254.169.254"
    assert seen[0].headers["metadata"] == "true"
    assert seen[0].url.params["api-version"] == "2018-02-01"
    assert seen[0].url.params["client_id"] == "mi"
    monkeypatch.setenv("IDENTITY_ENDPOINT", "http://localhost:42356/msi/token")
    monkeypatch.setenv("IDENTITY_HEADER", "app-service-secret")
    assert source() == "eyJ.azure"
    assert seen[1].url.path == "/msi/token"
    assert seen[1].headers["x-identity-header"] == "app-service-secret"
    assert seen[1].url.params["api-version"] == "2019-08-01"


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.Response(403, json={"error": "identity not found", "secret": "leak"}),
        httpx2.Response(200, json={"access_token": ""}),
        httpx2.Response(200, content=b"<html>"),
        httpx2.Response(200, content=json.dumps({"access_token": "a" * 64 * 1024}).encode()),
    ],
)
def test_a_bad_answer_is_refused_without_echoing_it(answer: httpx2.Response, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("IDENTITY_ENDPOINT", raising=False)
    with pytest.raises(IdentityTokenError) as raised:
        azure_managed_identity_token("api://app", http_client=service(answer, []))()
    assert "leak" not in str(raised.value)
    assert raised.value.code == "identity_token_unavailable"


def test_a_service_that_doesnt_answer() -> None:
    def fail(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=request)

    client = httpx2.Client(transport=httpx2.MockTransport(fail))
    with pytest.raises(IdentityTokenError, match="didn't answer"):
        google_identity_token("a", http_client=client)()
