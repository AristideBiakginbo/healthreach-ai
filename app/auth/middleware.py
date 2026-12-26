"""Secure HTTP middleware for local sessions, origins, and CSRF."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from starlette.types import ASGIApp, Receive, Scope, Send

from app.auth.store import can_access_study_area, get_session, validate_csrf
from app.config import get_settings

PUBLIC_UI_PREFIXES = (
    "/_nicegui",
    "/static",
)
PUBLIC_EXACT_UI = (
    "/",
    "/login",
    "/access-denied",
    "/session-expired",
)
PUBLIC_API_PREFIXES = (
)
PUBLIC_API_EXACT = (
    "/api/health",
    "/api/auth/status",
    "/api/auth/login",
    "/api/auth/bootstrap",
)


def _same_origin(request_url: str, origin: str | None) -> bool:
    if origin is None:
        return False
    request_host = urlsplit(request_url)
    origin_host = urlsplit(origin)
    if (request_host.scheme, request_host.hostname, request_host.port) == (
        origin_host.scheme,
        origin_host.hostname,
        origin_host.port,
    ):
        return True
    allowed = get_settings().auth_allowed_origins
    return origin.rstrip("/") in {item.rstrip("/") for item in allowed}


class AuthenticationMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        settings = get_settings()
        session_raw = self._cookie(headers.get("cookie"), settings.auth_cookie_name)
        csrf_raw = self._cookie(headers.get("cookie"), settings.auth_csrf_cookie_name)

        session = get_session(session_raw) if session_raw else None
        principal = session[0] if session is not None else None
        scope["state"] = dict(scope.get("state", {}))
        scope["state"]["principal"] = principal
        scope["state"]["csrf_token"] = csrf_raw

        public_api = path in PUBLIC_API_EXACT or path.startswith(PUBLIC_API_PREFIXES)
        public_ui = path in PUBLIC_EXACT_UI
        if scope["type"] == "http":
            public_ui = public_ui or path.startswith("/static") or path.startswith("/_nicegui")
        protected = not public_api and not public_ui

        if protected and principal is not None:
            query = parse_qs(scope.get("query_string", b"").decode("ascii", "ignore"))
            study_area_id = next(iter(query.get("study_area_id", [])), None)
            if study_area_id and not can_access_study_area(principal, study_area_id):
                if path.startswith("/api/"):
                    await self._send_json(send, 403, "Study area access denied.")
                else:
                    await self._send_redirect(send, "/access-denied")
                return

        if public_api and method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = headers.get("origin")
            scheme = "https" if scope.get("scheme") == "https" else "http"
            request_url = f"{scheme}://{headers.get('host', 'localhost')}{path}"
            if origin is not None and not _same_origin(request_url, origin):
                await self._send_json(send, 403, "Request origin rejected.")
                return
            if origin is None:
                referer = headers.get("referer")
                if referer is not None and not _same_origin(request_url, referer):
                    await self._send_json(send, 403, "Request origin rejected.")
                    return

        if scope["type"] == "websocket":
            origin = headers.get("origin")
            scheme = "https" if scope.get("scheme") == "https" else "http"
            request_url = f"{scheme}://{headers.get('host', 'localhost')}{path}"
            if origin is not None and not _same_origin(request_url, origin):
                await send({"type": "websocket.close", "code": 1008})
                return
            await self.app(scope, receive, send)
            return

        if protected and principal is None:
            if path.startswith("/api/"):
                await self._send_json(send, 401, "Authentication required.")
                return
            location = "/session-expired" if session_raw else "/login"
            await self._send_redirect(send, location)
            return

        if protected and method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = headers.get("origin")
            scheme = "https" if scope.get("scheme") == "https" else "http"
            request_url = f"{scheme}://{headers.get('host', 'localhost')}{path}"
            if origin is not None and not _same_origin(request_url, origin):
                await self._send_json(send, 403, "Request origin rejected.")
                return
            if origin is None:
                referer = headers.get("referer")
                if referer is not None and not _same_origin(request_url, referer):
                    await self._send_json(send, 403, "Request origin rejected.")
                    return
            if path.startswith("/api/") and session_raw:
                csrf_header = headers.get("x-csrf-token")
                if not csrf_header or not validate_csrf(session_raw, csrf_header):
                    await self._send_json(send, 403, "CSRF validation failed.")
                    return

        await self.app(scope, receive, send)

    @staticmethod
    def _cookie(cookie_header: str | None, name: str) -> str | None:
        if not cookie_header:
            return None
        for item in cookie_header.split(";"):
            key, separator, value = item.strip().partition("=")
            if separator and key == name:
                return value
        return None

    @staticmethod
    async def _send_json(send: Send, status: int, detail: str) -> None:
        import json

        body = json.dumps({"detail": detail}).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    @staticmethod
    async def _send_redirect(send: Send, location: str) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 303,
                "headers": [(b"location", location.encode("ascii"))],
            }
        )
        await send({"type": "http.response.body", "body": b""})
