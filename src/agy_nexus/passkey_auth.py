#!/usr/bin/env python3
"""agy_nexus.passkey_auth — Standards-Based WebAuthn Registration, Assertion & Revocation."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from agy_nexus.passkey_store import (
    CHALLENGE_TTL_SECONDS,
    DEFAULT_SESSION_TTL_SECONDS,
    RP_NAME,
    SESSION_COOKIE_NAME,
    USER_DISPLAY_NAME,
    USER_NAME,
    PasskeyAuthError,
    _default_passkeys_doc,
    _locked_json_doc,
    _pop_challenge,
    _read_json_unlocked,
    _resolve_bg_dir,
    _sanitize_credential,
    _store_challenge,
    get_passkey_summary,
    issue_web_session,
    resolve_rp_and_origins,
    revoke_all_web_sessions,
    revoke_web_session_from_headers,
    revoke_web_sessions_for_credential,
    verify_web_session_cookie,
)

__all__ = [
    "CHALLENGE_TTL_SECONDS",
    "DEFAULT_SESSION_TTL_SECONDS",
    "RP_NAME",
    "SESSION_COOKIE_NAME",
    "USER_DISPLAY_NAME",
    "USER_NAME",
    "PasskeyAuthError",
    "begin_authentication",
    "begin_registration",
    "complete_authentication",
    "complete_registration",
    "get_passkey_summary",
    "issue_web_session",
    "resolve_rp_and_origins",
    "revoke_all_web_sessions",
    "revoke_passkey",
    "revoke_web_session_from_headers",
    "revoke_web_sessions_for_credential",
    "verify_web_session_cookie",
]

_CRED_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,512}$")
_VALID_TRANSPORTS: frozenset[str] = frozenset(t.value for t in AuthenticatorTransport)


def _extract_transports(parsed: Any) -> list[str]:
    if not isinstance(parsed, Mapping):
        return []
    resp = parsed.get("response")
    raw = (resp.get("transports") if isinstance(resp, Mapping) else None) or parsed.get("transports")
    if not isinstance(raw, (list, tuple)):
        return []
    return list(dict.fromkeys(str(t).strip().lower() for t in raw if str(t).strip().lower() in _VALID_TRANSPORTS))


def begin_registration(
    bg_dir: Path | str | None,
    headers: Any,
    *,
    label: str = "",
    scope: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate WebAuthn registration options and persist a single-use 60s challenge."""
    root = _resolve_bg_dir(bg_dir)
    rp_ctx = resolve_rp_and_origins(headers, scope=scope)
    with _locked_json_doc(root / "passkeys.json", _default_passkeys_doc) as doc:
        uid = str(doc.get("user_id") or "").strip().rstrip("=") or bytes_to_base64url(os.urandom(32)).rstrip("=")
        doc["user_id"] = uid
        doc["user_name"] = USER_NAME
        doc["user_display_name"] = USER_DISPLAY_NAME
        exclude_creds = [
            PublicKeyCredentialDescriptor(
                id=base64url_to_bytes(str(c["id"])),
                transports=[AuthenticatorTransport(t) for t in (c.get("transports") or []) if t in _VALID_TRANSPORTS] or None,
            )
            for c in (doc.get("credentials") or [])
            if isinstance(c, Mapping) and c.get("id")
        ]
    opts = generate_registration_options(
        rp_id=rp_ctx["rp_id"],
        rp_name=rp_ctx["rp_name"],
        user_id=base64url_to_bytes(uid),
        user_name=USER_NAME,
        user_display_name=USER_DISPLAY_NAME,
        timeout=60000,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            require_resident_key=True,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
        exclude_credentials=exclude_creds,
    )
    cid = _store_challenge(root, kind="register", challenge_bytes=opts.challenge, rp_ctx=rp_ctx, label=label)
    return {
        "ok": True,
        "challenge_id": cid,
        "options": json.loads(options_to_json(opts)),
        "rp_id": rp_ctx["rp_id"],
        "is_https": rp_ctx["is_https"],
        "primary_origin": rp_ctx["primary_origin"],
    }


def complete_registration(
    bg_dir: Path | str | None,
    *,
    challenge_id: str,
    credential: Any,
    label: str = "",
) -> dict[str, Any]:
    """Verify WebAuthn registration response and store the new credential atomically."""
    root = _resolve_bg_dir(bg_dir)
    ch = _pop_challenge(root, challenge_id, expected_kind="register")
    try:
        parsed = json.loads(credential) if isinstance(credential, str) else credential
        verified = verify_registration_response(
            credential=parsed,
            expected_challenge=base64url_to_bytes(ch["challenge"]),
            expected_rp_id=ch["rp_id"],
            expected_origin=ch["expected_origins"],
            require_user_presence=True,
            require_user_verification=False,
        )
    except (WebAuthnException, json.JSONDecodeError, ValueError, TypeError) as exc:
        raise PasskeyAuthError(f"Passkey registration verification failed: {exc}", status=400, code="REGISTRATION_VERIFICATION_FAILED") from exc

    cred_id = bytes_to_base64url(verified.credential_id).rstrip("=")
    clean_label = re.sub(r"[\x00-\x1f\x7f]+", " ", str(label or ch.get("label") or "")).strip()[:80]
    new_entry = {
        "id": cred_id,
        "public_key": bytes_to_base64url(verified.credential_public_key).rstrip("="),
        "sign_count": int(verified.sign_count),
        "label": clean_label,
        "aaguid": str(verified.aaguid or ""),
        "device_type": verified.credential_device_type.value,
        "backed_up": bool(verified.credential_backed_up),
        "transports": _extract_transports(parsed),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "last_used_at": None,
    }
    with _locked_json_doc(root / "passkeys.json", _default_passkeys_doc) as doc:
        if not str(doc.get("user_id") or "").strip():
            doc["user_id"] = bytes_to_base64url(os.urandom(32)).rstrip("=")
        creds = list(doc.get("credentials") or [])
        if any(isinstance(c, Mapping) and c.get("id") == cred_id for c in creds):
            raise PasskeyAuthError("Passkey credential already registered.", status=409, code="DUPLICATE_CREDENTIAL")
        creds.append(new_entry)
        doc["credentials"] = creds
    return {"ok": True, "credential": _sanitize_credential(new_entry), "registered_count": len(creds)}


def begin_authentication(
    bg_dir: Path | str | None,
    headers: Any,
    scope: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate WebAuthn discoverable assertion options if at least one passkey is registered."""
    root = _resolve_bg_dir(bg_dir)
    if not (_read_json_unlocked(root / "passkeys.json", _default_passkeys_doc).get("credentials") or []):
        raise PasskeyAuthError("No passkeys registered.", status=404, code="NO_PASSKEYS_REGISTERED")
    rp_ctx = resolve_rp_and_origins(headers, scope=scope)
    opts = generate_authentication_options(
        rp_id=rp_ctx["rp_id"],
        timeout=60000,
        allow_credentials=[],
        user_verification=UserVerificationRequirement.PREFERRED,
    )
    cid = _store_challenge(root, kind="authenticate", challenge_bytes=opts.challenge, rp_ctx=rp_ctx)
    return {
        "ok": True,
        "challenge_id": cid,
        "options": json.loads(options_to_json(opts)),
        "rp_id": rp_ctx["rp_id"],
        "is_https": rp_ctx["is_https"],
        "primary_origin": rp_ctx["primary_origin"],
    }


def complete_authentication(
    bg_dir: Path | str | None,
    *,
    challenge_id: str,
    credential: Any,
) -> dict[str, Any]:
    """Verify WebAuthn assertion, enforce monotonic sign_count, and update last_used_at atomically."""
    root = _resolve_bg_dir(bg_dir)
    ch = _pop_challenge(root, challenge_id, expected_kind="authenticate")
    try:
        parsed = json.loads(credential) if isinstance(credential, str) else credential
    except json.JSONDecodeError as exc:
        raise PasskeyAuthError("Invalid assertion credential JSON.", status=400, code="INVALID_CREDENTIAL") from exc
    cred_id = str((parsed.get("id") or parsed.get("rawId")) if isinstance(parsed, Mapping) else getattr(parsed, "id", "") or "").strip().rstrip("=")
    if not cred_id:
        raise PasskeyAuthError("Missing credential ID in assertion.", status=400, code="INVALID_CREDENTIAL")

    with _locked_json_doc(root / "passkeys.json", _default_passkeys_doc) as doc:
        creds = list(doc.get("credentials") or [])
        idx = next((i for i, c in enumerate(creds) if isinstance(c, Mapping) and c.get("id") == cred_id), -1)
        if idx < 0:
            raise PasskeyAuthError("Passkey credential not found.", status=404, code="CREDENTIAL_NOT_FOUND")
        stored = dict(creds[idx])
        prev_sc = int(stored.get("sign_count") or 0)
        try:
            verified = verify_authentication_response(
                credential=parsed,
                expected_challenge=base64url_to_bytes(ch["challenge"]),
                expected_rp_id=ch["rp_id"],
                expected_origin=ch["expected_origins"],
                credential_public_key=base64url_to_bytes(str(stored["public_key"])),
                credential_current_sign_count=prev_sc,
                require_user_verification=False,
            )
        except (WebAuthnException, ValueError, TypeError) as exc:
            raise PasskeyAuthError(f"Passkey authentication failed: {exc}", status=401, code="AUTHENTICATION_FAILED") from exc
        new_sc = int(verified.new_sign_count)
        if (new_sc > 0 or prev_sc > 0) and new_sc <= prev_sc:
            raise PasskeyAuthError("Credential sign count replay detected.", status=401, code="SIGN_COUNT_REPLAY")
        stored["sign_count"] = new_sc
        stored["last_used_at"] = datetime.now(timezone.utc).isoformat()
        stored["backed_up"] = bool(verified.credential_backed_up)
        creds[idx] = stored
        doc["credentials"] = creds

    return {
        "ok": True,
        "authenticated": True,
        "credential_id": cred_id,
        "credential": _sanitize_credential(stored),
        "sign_count": new_sc,
        "user_verified": bool(verified.user_verified),
        "rp_id": ch["rp_id"],
        "is_https": bool(ch.get("is_https", False)),
    }


def revoke_passkey(bg_dir: Path | str | None, credential_id: str) -> dict[str, Any]:
    """Revoke a registered passkey credential after validating unpadded Base64URL format."""
    if not isinstance(credential_id, str) or not _CRED_ID_RE.fullmatch(credential_id):
        raise PasskeyAuthError("Invalid credential ID format.", status=400, code="INVALID_CREDENTIAL_ID")
    with _locked_json_doc(_resolve_bg_dir(bg_dir) / "passkeys.json", _default_passkeys_doc) as doc:
        creds = list(doc.get("credentials") or [])
        remaining = [c for c in creds if not (isinstance(c, Mapping) and c.get("id") == credential_id)]
        if len(remaining) == len(creds):
            raise PasskeyAuthError("Passkey credential not found.", status=404, code="CREDENTIAL_NOT_FOUND")
        doc["credentials"] = remaining
    sess_res = revoke_web_sessions_for_credential(bg_dir, credential_id)
    return {
        "ok": True,
        "revoked_id": credential_id,
        "remaining_count": len(remaining),
        "revoked_sessions_count": int(sess_res.get("revoked_count") or 0),
    }
