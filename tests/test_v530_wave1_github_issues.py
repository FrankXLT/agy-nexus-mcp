#!/usr/bin/env python3
"""tests/test_v530_wave1_github_issues.py — v5.3.0 Wave 1 GitHub Auth, Issues, Pulse & Web Routes Suite."""
from __future__ import annotations

import base64, hmac, io, json, re, subprocess, sys, urllib.error, urllib.parse
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from agy_nexus import github_auth, github_issues, github_web_routes, release_poller  # noqa: E402

_DUMMY_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00"


class _FakeResponse:
    """Minimal urllib response context manager for mocked GitHub HTTPS calls."""

    def __init__(self, payload: object, *, status: int = 200, headers: dict[str, str] | None = None) -> None:
        self.status, self.code, self.headers = status, status, headers or {}
        self._raw = json.dumps(payload).encode("utf-8") if payload is not None else b""

    def read(self, _n: int = -1) -> bytes:
        return self._raw

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_args: object) -> bool:
        return False


def _http_err(url: str, status: int, payload: object = None, headers: dict[str, str] | None = None) -> urllib.error.HTTPError:
    body = json.dumps(payload).encode("utf-8") if payload is not None else b"{}"
    return urllib.error.HTTPError(url, status, f"HTTP {status}", headers or {}, io.BytesIO(body))


async def _run_asgi(
    path: str, *, method: str = "GET", headers: list[tuple[bytes, bytes]] | None = None,
    body: bytes = b"", raw_qs: str = "", client: tuple[str, int] = ("203.0.113.50", 12345),
) -> tuple[bool, int, dict[str, str], bytes]:
    sent: list[dict[str, object]] = []
    chunks = [{"type": "http.request", "body": body, "more_body": False}]

    async def _receive() -> dict[str, object]:
        return chunks.pop(0) if chunks else {"type": "http.disconnect"}

    async def _send(msg: dict[str, object]) -> None:
        sent.append(msg)

    scope = {"type": "http", "method": method, "path": path, "scheme": "https", "client": client}
    handled = await github_web_routes.handle_github_web_request(
        path, scope, headers or [], method, _receive, _send, raw_qs=raw_qs
    )
    start = next((m for m in sent if m.get("type") == "http.response.start"), {})
    resp_hdrs = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in (start.get("headers") or ())}
    resp_body = b"".join(m.get("body", b"") for m in sent if m.get("type") == "http.response.body")
    return handled, int(start.get("status", 0)), resp_hdrs, resp_body


def test_github_auth_permissions_and_token_custody(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify 0o700 dir / 0o600 file modes and server-only access_token custody."""
    auth_dir = tmp_path / "custody_dir"
    auth_file = auth_dir / "github_auth.json"
    monkeypatch.setenv("AGY_GITHUB_AUTH_FILE", str(auth_file))
    assert github_auth.get_github_auth_file() == auth_file

    sample_pat = "dummy-pat-custody-value-001"

    def _opener(req: urllib.request.Request) -> _FakeResponse:
        assert req.full_url == "https://api.github.com/user"
        return _FakeResponse(
            {"login": "custody-user", "name": "Custody User", "avatar_url": "https://avatars.githubusercontent.com/u/42"},
            headers={"X-OAuth-Scopes": "public_repo, gist"},
        )

    res = github_auth.connect_with_pat(sample_pat, opener_fn=_opener)
    assert (auth_dir.stat().st_mode & 0o777) == 0o700
    assert (auth_file.stat().st_mode & 0o777) == 0o600
    assert "access_token" not in res and res["connected"] is True and res["mode"] == "pat"

    public_status = github_auth.get_github_auth_status()
    assert "access_token" not in public_status and public_status["user"]["login"] == "custody-user"
    assert github_auth.get_stored_access_token() == sample_pat


def test_github_oauth_state_ttl_exchange_and_callback_html(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify OAuth CSRF state single-use hmac.compare_digest, TTL expiry, code exchange, and safe HTML."""
    monkeypatch.setenv("AGY_GITHUB_AUTH_FILE", str(tmp_path / "oauth_auth.json"))
    monkeypatch.setenv("AGY_GITHUB_CLIENT_ID", "dummy-client-id")
    monkeypatch.setenv("AGY_GITHUB_CLIENT_SECRET", "dummy-client-secret")

    now = [1_700_000_000.0]
    monkeypatch.setattr(github_auth.time, "time", lambda: now[0])

    compare_calls: list[tuple[str, str]] = []
    real_cmp = hmac.compare_digest
    monkeypatch.setattr(github_auth.hmac, "compare_digest", lambda a, b: (compare_calls.append((a, b)), real_cmp(a, b))[1])

    url = github_auth.build_oauth_authorize_url("https://studio.example.test")
    state = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["state"][0]
    meta = github_auth.verify_and_consume_oauth_state(state)
    assert meta is not None and meta["origin"] == "https://studio.example.test" and compare_calls
    assert github_auth.verify_and_consume_oauth_state(state) is None

    expired_url = github_auth.build_oauth_authorize_url("https://studio.example.test")
    expired_state = urllib.parse.parse_qs(urllib.parse.urlsplit(expired_url).query)["state"][0]
    now[0] += github_auth.OAUTH_STATE_TTL_SECONDS + 1.0
    assert github_auth.verify_and_consume_oauth_state(expired_state) is None

    fresh_url = github_auth.build_oauth_authorize_url("https://studio.example.test")
    fresh_state = urllib.parse.parse_qs(urllib.parse.urlsplit(fresh_url).query)["state"][0]
    oauth_tok = "dummy-oauth-token-777"

    def _oauth_opener(req: urllib.request.Request) -> _FakeResponse:
        if req.full_url == "https://github.com/login/oauth/access_token":
            return _FakeResponse({"access_token": oauth_tok, "token_type": "bearer", "scope": "public_repo gist"})
        if req.full_url == "https://api.github.com/user":
            return _FakeResponse({"login": "oauth-dev", "name": "OAuth Dev"})
        raise AssertionError(f"Unexpected URL: {req.full_url}")

    saved = github_auth.exchange_oauth_code_and_save("code-abc", fresh_state, opener_fn=_oauth_opener)
    assert saved["connected"] is True and saved["mode"] == "oauth" and saved["user"]["login"] == "oauth-dev"
    assert "access_token" not in saved and github_auth.get_stored_access_token() == oauth_tok

    rendered = github_auth.render_oauth_callback_html(
        False, {"error": "</script><script>alert(1)</script>", "access_token": "leak-guard", "user": {"login": "oauth-dev"}},
        origin="https://studio.example.test",
    )
    assert "</script><script>" not in rendered and "\\u003c/script\\u003e" in rendered and "leak-guard" not in rendered
    assert '"https://studio.example.test"' in rendered and "postMessage(msg,target)" in rendered

    bad_origin_html = github_auth.render_oauth_callback_html(True, {"user": {"login": "oauth-dev"}}, origin="javascript:alert(1)")
    assert "javascript:alert" not in bad_origin_html


def test_github_device_flow_and_pat_disconnect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Device Flow pending/slow_down/connected transitions, PAT errors without secret echo, and disconnect."""
    monkeypatch.setenv("AGY_GITHUB_AUTH_FILE", str(tmp_path / "device_pat.json"))
    monkeypatch.setenv("AGY_GITHUB_CLIENT_ID", "dummy-client-id")

    poll_stage = iter([
        _http_err("https://github.com/login/oauth/access_token", 400, {"error": "authorization_pending"}),
        _FakeResponse({"error": "slow_down", "interval": 11}),
        _FakeResponse({"access_token": "dummy-device-tok-999", "token_type": "bearer", "scope": "public_repo"}),
    ])

    def _device_opener(req: urllib.request.Request) -> _FakeResponse:
        if req.full_url == "https://github.com/login/device/code":
            return _FakeResponse({"device_code": "dev-code-xyz", "user_code": "WXYZ-1234", "expires_in": 900, "interval": 5})
        if req.full_url == "https://github.com/login/oauth/access_token":
            nxt = next(poll_stage)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt
        if req.full_url == "https://api.github.com/user":
            return _FakeResponse({"login": "device-user", "name": "Device User"})
        raise AssertionError(f"Unexpected URL: {req.full_url}")

    started = github_auth.start_device_flow(opener_fn=_device_opener)
    assert started["user_code"] == "WXYZ-1234" and "device_code" not in started

    p1 = github_auth.poll_device_flow(opener_fn=_device_opener)
    assert p1["status"] == "authorization_pending" and p1["interval"] == 5 and p1["connected"] is False
    p2 = github_auth.poll_device_flow(opener_fn=_device_opener)
    assert p2["status"] == "slow_down" and p2["interval"] == 11
    p3 = github_auth.poll_device_flow(opener_fn=_device_opener)
    assert p3["status"] == "connected" and p3["connected"] is True and p3["mode"] == "device"
    assert github_auth.get_stored_access_token() == "dummy-device-tok-999"

    with pytest.raises(ValueError):
        github_auth.connect_with_pat("   ")

    rejected_secret = "dummy-rejected-secret-value-401"
    with pytest.raises(ValueError) as exc_info:
        github_auth.connect_with_pat(
            rejected_secret,
            opener_fn=lambda req: (_ for _ in ()).throw(_http_err(req.full_url, 401, {"message": "Bad credentials"})),
        )
    assert rejected_secret not in str(exc_info.value)

    pat_res = github_auth.connect_with_pat(
        "dummy-pat-value-200",
        opener_fn=lambda _req: _FakeResponse({"login": "pat-user", "name": "PAT User"}, headers={"X-OAuth-Scopes": "public_repo"}),
    )
    assert pat_res["connected"] is True and pat_res["user"]["login"] == "pat-user"

    cleared = github_auth.disconnect_github()
    assert cleared["connected"] is False and cleared["user"] is None and cleared["mode"] == "local"
    assert github_auth.get_stored_access_token() is None


def test_issues_status_workaround_and_version_matching() -> None:
    """Verify known/my status derivation, workaround extraction, PR exclusion, and version matching."""
    assert github_issues.derive_known_status({"state": "open", "labels": []}) == "Open"
    assert github_issues.derive_known_status({"state": "open", "labels": [{"name": "in-progress"}]}) == "In Progress"
    assert github_issues.derive_known_status({"state": "closed", "state_reason": "completed"}) == "Fixed in Next Release"
    assert github_issues.derive_known_status({"state": "open", "labels": ["fixed-in-next-release"]}) == "Fixed in Next Release"

    assert github_issues.derive_my_status({"state": "open", "labels": []}) == "Open"
    assert github_issues.derive_my_status({"state": "open", "labels": ["triaged"]}) == "Triaged"
    assert github_issues.derive_my_status({"state": "closed", "labels": []}) == "Fixed"

    assert github_issues.extract_workaround("Details\nWorkaround: Restart worker.\nMore") == "Restart worker."
    assert github_issues.extract_workaround("### Mitigation\nRun compact mode\n\n### Logs\nok") == "Run compact mode"
    assert github_issues.extract_workaround("Workaround: N/A") == "No workaround documented yet."
    assert github_issues.extract_workaround("") == ""

    assert github_issues.matches_installed_version({"state": "open", "pull_request": {"url": "x"}, "labels": ["affects:5.3.0"]}, "5.3.0") is False
    assert github_issues.matches_installed_version({"state": "open", "labels": ["affects:5.3.0"]}, "5.3.0") is True
    assert github_issues.matches_installed_version({"state": "open", "labels": ["affects:5.1.0"]}, "5.3.0") is False
    assert github_issues.matches_installed_version({"state": "open", "labels": ["fixed-in:5.2.0", "known-issue"]}, "5.3.0") is False
    assert github_issues.matches_installed_version({"state": "open", "title": "Crash in v5.3.0", "labels": []}, "5.3.0") is True


def test_fetch_known_my_issues_and_pulse_caching(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify ETag 304 caching, rate-limit/offline fallbacks, string sanitization, and pulse merge."""
    monkeypatch.setenv("AGY_GITHUB_ISSUES_CACHE_FILE", str(tmp_path / "issues_cache.json"))
    monkeypatch.setenv("AGY_BG_DIR", str(tmp_path / "bg_dir"))
    monkeypatch.setattr(
        release_poller, "poll_release_metadata",
        lambda **_kw: {"latest_tag": "v5.3.0", "remote_version": "5.3.0", "release_notes": "Highlights"},
    )
    seen_if_none_match: list[str] = []
    mode = ["ok"]

    def _opener(req: urllib.request.Request) -> _FakeResponse:
        if inm := req.headers.get("If-none-match"):
            seen_if_none_match.append(inm)
        if mode[0] == "304":
            return _FakeResponse(None, status=304, headers={"ETag": '"etag-v1"'})
        if mode[0] == "rate_limit":
            raise _http_err(req.full_url, 403, {"message": "rate limit"}, headers={"x-ratelimit-remaining": "0"})
        if mode[0] == "offline":
            raise urllib.error.URLError("offline")
        if "creator=" in req.full_url:
            return _FakeResponse([
                {"number": 77, "title": "My Bug <script>x()</script>", "state": "open", "labels": ["triaged"], "html_url": "https://github.com/o/r/issues/77", "comments": 2},
                {"number": 78, "title": "PR item", "state": "open", "pull_request": {"url": "x"}},
            ], headers={"ETag": '"my-etag-1"'})
        if "labels=announcement" in req.full_url:
            return _FakeResponse([
                {"number": 10, "title": "Pinned Notice", "body": "Read <b>docs</b>", "html_url": "https://github.com/o/r/issues/10", "updated_at": "2026-12-09T00:00:00Z"},
            ], headers={"ETag": '"ann-etag"'})
        if "/releases?" in req.full_url:
            return _FakeResponse([
                {"tag_name": "v5.3.0", "name": "Release 5.3.0", "body": "Highlights", "html_url": "https://github.com/o/r/releases/tag/v5.3.0", "published_at": "2026-12-09T00:00:00Z"},
            ], headers={"ETag": '"rel-etag"'})
        return _FakeResponse([
            {"number": 12, "title": "Bug <script>alert(1)</script>5.3.0", "body": "Workaround: <script>bad</script>Toggle flag", "state": "open", "labels": ["affects:5.3.0"], "html_url": "https://github.com/o/r/issues/12"},
            {"number": 13, "title": "Ignored PR", "state": "open", "labels": ["affects:5.3.0"], "pull_request": {"url": "https://github.com/o/r/pull/13"}},
        ], headers={"ETag": '"etag-v1"'})

    known1 = github_issues.fetch_known_issues(version="5.3.0", repo="owner/repo", opener_fn=_opener)
    assert known1["source"] == "github" and known1["stale"] is False and known1["total"] == 1
    assert "<script>" not in known1["items"][0]["title"] and "<script>" not in known1["items"][0]["workaround"]

    mode[0] = "304"
    known2 = github_issues.fetch_known_issues(version="5.3.0", repo="owner/repo", force=True, opener_fn=_opener)
    assert known2["source"] == "cache" and known2["stale"] is False and known2["total"] == 1
    assert any("etag-v1" in val for val in seen_if_none_match)

    mode[0] = "rate_limit"
    known3 = github_issues.fetch_known_issues(version="5.3.0", repo="owner/repo", force=True, opener_fn=_opener)
    assert known3["source"] == "cache" and known3["stale"] is True and known3["rate_limited"] is True and known3["total"] == 1

    mode[0] = "ok"
    mine1 = github_issues.fetch_my_issues("octo-dev", repo="owner/repo", opener_fn=_opener)
    assert mine1["connected"] is True and mine1["source"] == "github" and mine1["total"] == 1
    mode[0] = "304"
    assert github_issues.fetch_my_issues("octo-dev", repo="owner/repo", force=True, opener_fn=_opener)["source"] == "cache"
    mode[0] = "offline"
    mine3 = github_issues.fetch_my_issues("octo-dev", repo="owner/repo", force=True, opener_fn=_opener)
    assert mine3["source"] == "cache" and mine3["stale"] is True and mine3["total"] == 1

    mode[0] = "ok"
    pulse1 = github_issues.fetch_community_pulse(current_version="5.3.0", repo="owner/repo", opener_fn=_opener)
    assert pulse1["source"] == "github" and pulse1["stale"] is False and {i["kind"] for i in pulse1["items"]} == {"announcement", "release"}

    mode[0] = "offline"
    pulse2 = github_issues.fetch_community_pulse(current_version="5.3.0", repo="owner/repo", force=True, opener_fn=_opener)
    assert pulse2["source"] == "cache" and pulse2["stale"] is True and len(pulse2["items"]) == 2


def test_png_validation_gist_askpass_relay_and_issue_submit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify PNG bounds/header, Gist GIT_ASKPASS hygiene, relay vs fallback, traversal guard, and issue submit."""
    monkeypatch.setenv("AGY_GITHUB_ATTACHMENTS_DIR", str(tmp_path / "attachments"))

    for bad_b64 in ("", "not!base64!", base64.b64encode(b"GIF89a000000000000").decode("ascii"), "A" * 6_000_001):
        with pytest.raises(ValueError):
            github_issues.validate_and_decode_png(bad_b64)

    b64_png = base64.b64encode(_DUMMY_PNG).decode("ascii")
    assert github_issues.validate_and_decode_png(f"data:image/png;base64,{b64_png}") == _DUMMY_PNG

    dummy_pat = "dummy-gist-token-888"
    git_calls: list[tuple[list[str], dict[str, str]]] = []

    def _fake_subproc_run(cmd: list[str], env: dict[str, str] | None = None, **_kw: object) -> subprocess.CompletedProcess[str]:
        git_calls.append((list(cmd), dict(env or {})))
        assert dummy_pat not in " ".join(cmd)
        askpass_path = Path((env or {}).get("GIT_ASKPASS", ""))
        assert askpass_path.is_file() and (askpass_path.stat().st_mode & 0o777) == 0o700 and (env or {}).get("AGY_GIT_PASS") == dummy_pat
        if cmd[:2] == ["git", "clone"]:
            Path(cmd[-1]).mkdir(parents=True, exist_ok=True)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(github_issues.subprocess, "run", _fake_subproc_run)

    def _gist_and_issue_opener(req: urllib.request.Request) -> _FakeResponse:
        if req.full_url == "https://api.github.com/gists":
            return _FakeResponse({"id": "deadbeef12345678", "git_push_url": "https://gist.github.com/deadbeef12345678.git", "owner": {"login": "octo-dev"}}, status=201)
        if req.full_url == "https://api.github.com/repos/owner/repo/issues":
            body_obj = json.loads((req.data or b"{}").decode("utf-8"))
            assert "![Visual Capture](" in body_obj["body"] and body_obj["body"].index("![Visual Capture](") < body_obj["body"].index("## Diagnostics")
            return _FakeResponse({"number": 321, "html_url": "https://github.com/owner/repo/issues/321"}, status=201)
        raise AssertionError(f"Unexpected URL: {req.full_url}")

    gist_res = github_issues.upload_issue_screenshot(_DUMMY_PNG, pat_token=dummy_pat, opener_fn=_gist_and_issue_opener)
    assert gist_res["uploaded"] is True and gist_res["method"] == "gist" and len(git_calls) == 6

    relay_res = github_issues.upload_issue_screenshot(_DUMMY_PNG, overwatch_url="https://overwatch.example.test")
    assert relay_res["uploaded"] is True and relay_res["method"] == "relay"
    assert github_issues.read_attachment_png(relay_res["image_url"].rsplit("/", 1)[-1]) == _DUMMY_PNG
    assert github_issues.read_attachment_png("../secret.png") is None and github_issues.read_attachment_png("invalid-non-hex.png") is None
    assert github_issues.upload_issue_screenshot(_DUMMY_PNG, overwatch_url="http://localhost:8080")["method"] == "offline_fallback"
    assert github_issues.upload_issue_screenshot(_DUMMY_PNG, overwatch_url="https://127.0.0.1:8443")["method"] == "offline_fallback"

    submitted = github_issues.submit_github_issue(
        "Visual bug", "Steps here\n\n## Diagnostics\nOS: Linux", ["bug"],
        image_base64=b64_png, pat_token=dummy_pat, repo="owner/repo", opener_fn=_gist_and_issue_opener,
    )
    assert submitted["submitted"] is True and submitted["method"] == "github_api" and submitted["number"] == 321
    assert submitted["html_url"] == "https://github.com/owner/repo/issues/321"

    anon = github_issues.submit_github_issue("Anon bug", "Desc", repo="owner/repo")
    assert anon["submitted"] is False and anon["method"] == "prefilled_url" and anon["prefilled_url"].startswith("https://github.com/owner/repo/issues/new?")

    err_fallback = github_issues.submit_github_issue(
        "Forbidden bug", "Desc", pat_token=dummy_pat, repo="owner/repo",
        opener_fn=lambda req: (_ for _ in ()).throw(_http_err(req.full_url, 403, {"message": "Forbidden"})),
    )
    assert err_fallback["submitted"] is False and err_fallback["method"] == "prefilled_url" and "403" in err_fallback["reason"]

    for bad_url in ("http://api.github.com/user", "https://evil.example.test/repos/a/b", "https://user@api.github.com/user"):
        with pytest.raises(ValueError, match="Disallowed GitHub endpoint"):
            github_issues._http_request_json(bad_url)

    for bad_repo in ("./repo", "../repo", "owner/.", "owner/.."):
        assert github_issues._REPO_RE.fullmatch(bad_repo) is None
        with pytest.raises(ValueError, match="Invalid GitHub repository"):
            github_issues._validate_repo(bad_repo)
    for bad_login in (".", ".."):
        assert github_issues._LOGIN_RE.fullmatch(bad_login) is None
        assert github_issues.fetch_my_issues(bad_login)["connected"] is False


@pytest.mark.asyncio
async def test_github_web_routes_asgi_security_and_attachments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify 401 unauthenticated gates, cookie CSRF rejection, status scrubbing, attachments, and callback no-store."""
    monkeypatch.setenv("AGY_GITHUB_AUTH_FILE", str(tmp_path / "web_auth.json"))
    monkeypatch.setenv("AGY_GITHUB_ATTACHMENTS_DIR", str(tmp_path / "web_attachments"))

    assert github_web_routes._authorized_web_request([], {"type": "http", "client": ("203.0.113.50", 12345)}) is False
    for path, method in (("/web/api/github/status", "GET"), ("/web/api/github/issues", "GET"), ("/web/api/github/pulse", "GET"), ("/web/api/github/issues/submit", "POST")):
        handled, status, _hdrs, _body = await _run_asgi(path, method=method)
        assert handled is True and status == 401

    csrf_seen: list[str] = []

    async def _reject_csrf(send: object, _auth: object, method: str, _hdrs: object, _scope: object) -> bool:
        csrf_seen.append(method)
        await github_web_routes._send_json_resp(send, 403, {"ok": False, "error": "CSRF rejected"})
        return True

    monkeypatch.setattr(github_web_routes, "authorize_web_request", lambda *_a, **_kw: {"mode": "cookie"})
    monkeypatch.setattr(github_web_routes, "reject_if_cookie_csrf", _reject_csrf)
    handled, status, _hdrs, _body = await _run_asgi(
        "/web/api/github/issues/submit", method="POST",
        headers=[(b"sec-fetch-site", b"cross-site")], body=b'{"title":"CSRF test"}',
    )
    assert handled is True and status == 403 and csrf_seen == ["POST"]

    monkeypatch.setattr(github_web_routes, "authorize_web_request", lambda *_a, **_kw: {"mode": "bearer"})
    monkeypatch.setattr(github_web_routes, "reject_if_cookie_csrf", lambda *_a, **_kw: False)
    monkeypatch.setattr(github_web_routes, "get_github_auth_status", lambda: {"connected": True, "mode": "pat", "access_token": "must-never-leak", "user": {"login": "web-user"}})
    handled, status, _hdrs, body = await _run_asgi("/web/api/github/status", method="GET")
    assert handled is True and status == 200
    status_json = json.loads(body.decode("utf-8"))
    assert status_json["ok"] is True and "access_token" not in status_json

    valid_name = "0123456789abcdef01234567.png"
    att_dir = tmp_path / "web_attachments"
    att_dir.mkdir(parents=True, exist_ok=True)
    (att_dir / valid_name).write_bytes(_DUMMY_PNG)

    handled, status, hdrs, body = await _run_asgi(f"/web/api/github/attachments/{valid_name}", method="GET")
    assert handled is True and status == 200 and hdrs["content-type"] == "image/png" and body == _DUMMY_PNG

    for bad_path in ("/web/api/github/attachments/../secret.png", "/web/api/github/attachments/not_hex.png"):
        handled, status, _hdrs, _body = await _run_asgi(bad_path, method="GET")
        assert handled is True and status == 404

    spoof_hdrs = [(b"host", b"studio.example.test"), (b"origin", b"https://evil.example.test"), (b"x-forwarded-proto", b"http")]
    assert github_web_routes._derive_request_origin(
        spoof_hdrs, scope={"type": "http", "scheme": "https", "client": ("203.0.113.50", 12345)}, prefer_redirect_cfg=False
    ) == "https://studio.example.test"
    assert github_web_routes._derive_request_origin(
        [(b"host", b"studio.example.test"), (b"origin", b"https://evil.example.test"), (b"x-forwarded-proto", b"https")],
        scope={"type": "http", "scheme": "http", "client": ("203.0.113.50", 12345)}, prefer_redirect_cfg=False,
    ) == "http://studio.example.test"

    handled, status, hdrs, body = await _run_asgi("/web/api/github/callback", method="GET", headers=spoof_hdrs)
    assert handled is True and status == 400 and "no-store" in hdrs["cache-control"]
    cb_400_html = body.decode("utf-8")
    assert "https://studio.example.test" in cb_400_html and "https://evil.example.test" not in cb_400_html

    monkeypatch.setenv("AGY_GITHUB_CLIENT_ID", "cid-test")
    monkeypatch.setenv("AGY_GITHUB_CLIENT_SECRET", "csecret-test")
    auth_url = github_auth.build_oauth_authorize_url("https://bound-studio.example.test")
    cb_state = urllib.parse.parse_qs(urllib.parse.urlsplit(auth_url).query)["state"][0]

    def _fake_gh_open(req: object, **_kw: object) -> _FakeResponse:
        full_url = getattr(req, "full_url", "")
        if full_url == "https://github.com/login/oauth/access_token":
            return _FakeResponse({"access_token": "tok-cb-123", "token_type": "bearer", "scope": "read:user"})
        if full_url == "https://api.github.com/user":
            return _FakeResponse({"login": "oauth-web", "id": 42}, headers={"X-OAuth-Scopes": "read:user"})
        raise AssertionError(f"Unexpected URL: {full_url}")

    monkeypatch.setattr(github_auth, "_open_github_request", _fake_gh_open)
    handled, status, hdrs, body = await _run_asgi(
        "/web/api/github/callback", method="GET", headers=spoof_hdrs,
        raw_qs=urllib.parse.urlencode({"code": "code-cb", "state": cb_state}),
    )
    assert handled is True and status == 200 and "no-store" in hdrs["cache-control"]
    cb_200_html = body.decode("utf-8")
    assert "https://bound-studio.example.test" in cb_200_html and "https://evil.example.test" not in cb_200_html


def test_roadmap_docs_and_privacy_parity() -> None:
    """Verify docs/ROADMAP.md covers Release 5.3 & 5.4 with zero banned private/host/secret strings."""
    roadmap = REPO_ROOT / "docs" / "ROADMAP.md"
    assert roadmap.is_file(), "Expected docs/ROADMAP.md to exist"
    text = roadmap.read_text(encoding="utf-8")
    assert "Release 5.3" in text and "Release 5.4" in text

    banned_patterns = [
        re.compile(r"\b192\.168\.\d+\.\d+\b"),
        re.compile(r"\b10\.\d+\.\d+\.\d+\b"),
        re.compile(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+\b"),
        re.compile(r"\b(?:ghp|gho|github_pat)_[A-Za-z0-9_]+\b"),
        re.compile(r"\b[A-Za-z0-9-]+\.(?:local|lan|home\.arpa)\b", re.IGNORECASE),
    ]
    for pat in banned_patterns:
        assert not pat.search(text), f"Privacy violation matched {pat.pattern!r} in docs/ROADMAP.md"
