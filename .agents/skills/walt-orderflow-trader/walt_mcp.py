#!/usr/bin/env python3
"""
walt_mcp.py — Pure-Python Streamable HTTP + OAuth 2.1 (PKCE + DCR) client for Wallet Perps (Walt MCP).

Uses `curl` for HTTP/2 transport (for reliable TLS/CDN compatibility) and stores OAuth state/tokens
locally under `.mcp-auth/` (gitignored, chmod 600). Zero pip installs required.

Commands:
  [--profile NAME] auth-start                         Register OAuth 2.1 client & print authorization URL
  [--profile NAME] auth-finish <CALLBACK_URL_OR_CODE> Exchange auth code for access + refresh tokens
  [--profile NAME] status                             Check token status (without printing secrets)
  [--profile NAME] list-tools                         List all MCP tools exposed by Walt
  [--profile NAME] call <TOOL_NAME> [JSON_ARGS]       Call a Walt MCP tool and print JSON result
  list-profiles                                       List all configured Walt profiles and status
"""

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MCP_URL = "https://wallettg.net/bot-relay/public-api/mcp"
AUTH_META_URL = "https://wallettg.net/.well-known/oauth-authorization-server/bot-relay/public-api"
REDIRECT_URI = "http://127.0.0.1:8765/callback"
SCOPES = "perps.trade perps.readonly"

ACTIVE_PROFILE = "default"


def validate_profile(name: str) -> str:
    clean = name.strip().lower()
    if not clean or not re.fullmatch(r"[a-z0-9_-]{1,32}", clean):
        raise ValueError(f"Invalid profile name '{name}'. Use lowercase letters, digits, '-' or '_'.")
    return clean


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def auth_dir() -> Path:
    d = repo_root() / ".mcp-auth"
    d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def pending_file(profile: Optional[str] = None) -> Path:
    p = validate_profile(profile or ACTIVE_PROFILE)
    return auth_dir() / ("walt_pending.json" if p == "default" else f"walt_pending_{p}.json")


def token_file(profile: Optional[str] = None) -> Path:
    p = validate_profile(profile or ACTIVE_PROFILE)
    return auth_dir() / ("walt_tokens.json" if p == "default" else f"walt_tokens_{p}.json")


def save_secret_json(path: Path, data: Dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def curl_request(
    url: str,
    method: str = "GET",
    headers: Optional[Dict[str, str]] = None,
    body: Optional[str] = None,
    timeout: int = 20,
) -> Tuple[int, Dict[str, str], str]:
    cmd = ["curl", "-sS", "-D", "-", "-o", "-", "--max-time", str(timeout), "-X", method]
    if headers:
        for k, v in headers.items():
            cmd.extend(["-H", f"{k}: {v}"])
    if body is not None:
        cmd.extend(["--data-raw", body])
    cmd.append(url)

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"curl failed ({proc.returncode}): {proc.stderr.strip()}")

    raw = proc.stdout
    # Split HTTP headers and body (handle 100/103 interim responses cleanly)
    sep = "\r\n\r\n" if "\r\n\r\n" in raw else "\n\n"
    parts = raw.split(sep)
    header_block = ""
    body_str = ""
    for i, part in enumerate(parts):
        if part.startswith("HTTP/"):
            header_block = part
            body_str = sep.join(parts[i + 1 :])
        else:
            break

    status_code = 0
    resp_headers: Dict[str, str] = {}
    lines = header_block.splitlines()
    if lines:
        status_parts = lines[0].split()
        if len(status_parts) >= 2 and status_parts[1].isdigit():
            status_code = int(status_parts[1])
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                resp_headers[k.strip().lower()] = v.strip()

    return status_code, resp_headers, body_str


def get_oauth_meta() -> Dict[str, Any]:
    code, _, body = curl_request(AUTH_META_URL, headers={"Accept": "application/json"})
    if code != 200:
        raise RuntimeError(f"Failed to fetch OAuth metadata (HTTP {code}): {body[:300]}")
    return json.loads(body)


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def cmd_auth_start() -> Dict[str, Any]:
    meta = get_oauth_meta()
    reg_payload = {
        "client_name": "Antigravity Walt Trader",
        "redirect_uris": [REDIRECT_URI],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        "scope": SCOPES,
    }
    code, _, body = curl_request(
        meta["registration_endpoint"],
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        body=json.dumps(reg_payload),
    )
    if code not in (200, 201):
        raise RuntimeError(f"Dynamic client registration failed (HTTP {code}): {body[:400]}")

    reg = json.loads(body)
    client_id = reg["client_id"]
    verifier = b64url(secrets.token_bytes(32))
    challenge = b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    state = b64url(secrets.token_bytes(16))

    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "resource": MCP_URL,
    }
    auth_url = f"{meta['authorization_endpoint']}?{urllib.parse.urlencode(params)}"

    save_secret_json(
        pending_file(),
        {
            "created_at": int(time.time()),
            "client_id": client_id,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": verifier,
            "state": state,
            "token_endpoint": meta["token_endpoint"],
        },
    )

    return {
        "status": "authorization_required",
        "authorization_url": auth_url,
        "redirect_uri": REDIRECT_URI,
        "scopes": SCOPES,
    }


def cmd_auth_finish(callback_or_code: str) -> Dict[str, Any]:
    if not pending_file().is_file():
        raise RuntimeError("No pending OAuth session found. Run auth-start first.")
    pending = json.loads(pending_file().read_text(encoding="utf-8"))

    raw = callback_or_code.strip()
    auth_code = raw
    returned_state: Optional[str] = None
    if "code=" in raw:
        parsed = urllib.parse.urlparse(raw)
        qs = urllib.parse.parse_qs(parsed.query if parsed.query else raw.split("?", 1)[-1])
        if "error" in qs:
            raise RuntimeError(f"OAuth error: {qs.get('error')} {qs.get('error_description', '')}")
        auth_code = qs.get("code", [""])[0]
        returned_state = qs.get("state", [None])[0]

    if not auth_code:
        raise RuntimeError("Could not extract 'code' from callback URL.")
    if returned_state and returned_state != pending["state"]:
        raise RuntimeError("OAuth state mismatch. Please re-run auth-start.")

    form = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": auth_code,
        "redirect_uri": pending["redirect_uri"],
        "client_id": pending["client_id"],
        "code_verifier": pending["code_verifier"],
        "resource": MCP_URL,
    })
    code, _, body = curl_request(
        pending["token_endpoint"],
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        body=form,
    )
    if code != 200:
        raise RuntimeError(f"Token exchange failed (HTTP {code}): {body[:400]}")

    tok = json.loads(body)
    now = int(time.time())
    expires_in = int(tok.get("expires_in", 3600))
    saved = {
        "client_id": pending["client_id"],
        "token_endpoint": pending["token_endpoint"],
        "access_token": tok["access_token"],
        "refresh_token": tok.get("refresh_token"),
        "token_type": tok.get("token_type", "Bearer"),
        "scope": tok.get("scope", SCOPES),
        "expires_at": now + expires_in,
        "updated_at": now,
    }
    save_secret_json(token_file(), saved)
    try:
        pending_file().unlink()
    except OSError:
        pass

    return {
        "status": "authenticated",
        "scope": saved["scope"],
        "has_refresh_token": bool(saved["refresh_token"]),
        "expires_in_sec": expires_in,
    }


def load_valid_access_token() -> str:
    if not token_file().is_file():
        raise RuntimeError("Walt MCP is not authenticated yet. Run auth-start first.")
    tok = json.loads(token_file().read_text(encoding="utf-8"))
    now = int(time.time())

    if tok.get("expires_at", 0) > now + 60:
        return tok["access_token"]

    if not tok.get("refresh_token"):
        raise RuntimeError("Access token expired and no refresh_token available. Run auth-start again.")

    form = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": tok["refresh_token"],
        "client_id": tok["client_id"],
        "resource": MCP_URL,
    })
    code, _, body = curl_request(
        tok["token_endpoint"],
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        body=form,
    )
    if code != 200:
        raise RuntimeError(f"Token refresh failed (HTTP {code}): {body[:300]}")

    new_tok = json.loads(body)
    tok["access_token"] = new_tok["access_token"]
    if new_tok.get("refresh_token"):
        tok["refresh_token"] = new_tok["refresh_token"]
    tok["expires_at"] = now + int(new_tok.get("expires_in", 3600))
    tok["updated_at"] = now
    save_secret_json(token_file(), tok)
    return tok["access_token"]


def parse_mcp_response(headers: Dict[str, str], body: str) -> Dict[str, Any]:
    ct = headers.get("content-type", "")
    if "text/event-stream" in ct:
        last_json: Optional[Dict[str, Any]] = None
        for line in body.splitlines():
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload:
                    try:
                        last_json = json.loads(payload)
                    except json.JSONDecodeError:
                        pass
        if last_json is not None:
            return last_json
        raise RuntimeError(f"Could not parse SSE MCP response: {body[:300]}")
    if not body.strip():
        return {}
    return json.loads(body)


def mcp_request(
    access_token: str,
    payload: Dict[str, Any],
    session_id: Optional[str] = None,
) -> Tuple[Optional[str], Dict[str, Any]]:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id

    code, resp_headers, body = curl_request(
        MCP_URL,
        method="POST",
        headers=headers,
        body=json.dumps(payload),
        timeout=30,
    )
    if code not in (200, 202):
        raise RuntimeError(f"MCP HTTP {code}: {body[:400]}")
    new_sid = resp_headers.get("mcp-session-id") or session_id
    return new_sid, parse_mcp_response(resp_headers, body)


def mcp_session_init(access_token: str) -> Optional[str]:
    sid, init_resp = mcp_request(
        access_token,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "walt-orderflow-cli", "version": "1.0"},
            },
        },
    )
    if "error" in init_resp:
        raise RuntimeError(f"MCP initialize error: {init_resp['error']}")
    # Send initialized notification
    mcp_request(
        access_token,
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        session_id=sid,
    )
    return sid


def cmd_status() -> Dict[str, Any]:
    if not token_file().is_file():
        return {"authenticated": False, "pending_auth": pending_file().is_file()}
    tok = json.loads(token_file().read_text(encoding="utf-8"))
    now = int(time.time())
    return {
        "authenticated": True,
        "scope": tok.get("scope"),
        "has_refresh_token": bool(tok.get("refresh_token")),
        "expires_in_sec": max(0, int(tok.get("expires_at", 0)) - now),
    }


def cmd_list_tools() -> Dict[str, Any]:
    token = load_valid_access_token()
    sid = mcp_session_init(token)
    _, resp = mcp_request(
        token,
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        session_id=sid,
    )
    if "error" in resp:
        raise RuntimeError(f"tools/list error: {resp['error']}")
    tools = resp.get("result", {}).get("tools", [])
    return {
        "count": len(tools),
        "tools": [{"name": t.get("name"), "description": t.get("description", "")[:140]} for t in tools],
    }


def cmd_call(tool_name: str, args_json: str) -> Dict[str, Any]:
    arguments = json.loads(args_json) if args_json else {}
    token = load_valid_access_token()
    sid = mcp_session_init(token)
    _, resp = mcp_request(
        token,
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        },
        session_id=sid,
    )
    if "error" in resp:
        raise RuntimeError(f"tools/call error: {resp['error']}")
    return resp.get("result", resp)


def cmd_list_profiles() -> Dict[str, Any]:
    d = auth_dir()
    now = int(time.time())
    profiles: Dict[str, Dict[str, Any]] = {}
    for p in sorted(d.glob("walt_tokens*.json")):
        if p.name == "walt_tokens.json":
            name = "default"
        else:
            name = p.name[len("walt_tokens_") : -len(".json")]
        tok = json.loads(p.read_text(encoding="utf-8"))
        profiles[name] = {
            "authenticated": True,
            "scope": tok.get("scope"),
            "has_refresh_token": bool(tok.get("refresh_token")),
            "expires_in_sec": max(0, int(tok.get("expires_at", 0)) - now),
        }
    for p in sorted(d.glob("walt_pending*.json")):
        if p.name == "walt_pending.json":
            name = "default"
        else:
            name = p.name[len("walt_pending_") : -len(".json")]
        if name not in profiles:
            profiles[name] = {"authenticated": False, "pending_auth": True}
    return {"profiles": profiles, "count": len(profiles)}


def main() -> int:
    global ACTIVE_PROFILE
    parser = argparse.ArgumentParser(description="Walt MCP Streamable HTTP + OAuth 2.1 CLI")
    parser.add_argument("--profile", default="default", help="Account profile name (default: 'default')")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("auth-start")
    p_fin = sub.add_parser("auth-finish")
    p_fin.add_argument("callback", help="Full callback URL or authorization code")
    sub.add_parser("status")
    sub.add_parser("list-profiles")
    sub.add_parser("list-tools")
    p_call = sub.add_parser("call")
    p_call.add_argument("tool_name")
    p_call.add_argument("arguments", nargs="?", default="{}")

    args = parser.parse_args()
    try:
        ACTIVE_PROFILE = validate_profile(args.profile)
        if args.command == "auth-start":
            out = cmd_auth_start()
        elif args.command == "auth-finish":
            out = cmd_auth_finish(args.callback)
        elif args.command == "status":
            out = cmd_status()
            out["profile"] = ACTIVE_PROFILE
        elif args.command == "list-profiles":
            out = cmd_list_profiles()
        elif args.command == "list-tools":
            out = cmd_list_tools()
        elif args.command == "call":
            out = cmd_call(args.tool_name, args.arguments)
        else:
            return 2
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
