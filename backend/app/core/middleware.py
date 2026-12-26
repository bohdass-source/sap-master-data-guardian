"""Pure ASGI middleware: request id, body size limit and security headers."""

import json
import logging
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger("app.access")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class _BodyTooLarge(Exception):
    pass


class RequestMiddleware:
    """Counts the bytes that actually arrive; the Content-Length header alone is not trusted."""

    def __init__(self, app: ASGIApp, *, max_body_bytes: int, upload_path: str, max_upload_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes
        self.upload_path = upload_path
        self.max_upload_bytes = max_upload_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        started = time.perf_counter()
        status = 500
        # JSON bodies are parsed in memory before the session is checked, so they stay small.
        is_upload = scope["method"] == "POST" and scope["path"] == self.upload_path
        limit = self.max_upload_bytes if is_upload else self.max_body_bytes
        received = 0
        too_large = False
        response_started = False

        async def counted_receive() -> Message:
            nonlocal received, too_large
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    too_large = True
                    raise _BodyTooLarge
            return message

        async def wrapped_send(message: Message) -> None:
            nonlocal status, response_started
            if too_large and not response_started:
                return  # FastAPI turned the abort into a generic 400; replaced by the 413 below
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        try:
            await self.app(scope, counted_receive, wrapped_send)
        except _BodyTooLarge:
            if response_started:
                raise
        finally:
            if too_large and not response_started:
                status = 413
                await self._too_large(send, request_id)
            # Path only: query strings may contain search terms with personal data.
            log.info(
                "%s %s %s %.0fms id=%s",
                scope["method"],
                scope["path"],
                status,
                (time.perf_counter() - started) * 1000,
                request_id,
            )

    @staticmethod
    async def _too_large(send: Send, request_id: str) -> None:
        error = {
            "code": "payload_too_large",
            "message": "Die Anfrage ist zu groß.",
            "details": None,
            "request_id": request_id,
        }
        body = json.dumps({"error": error}).encode()
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
        headers.append((b"x-request-id", request_id.encode()))
        await send({"type": "http.response.start", "status": 413, "headers": headers})
        await send({"type": "http.response.body", "body": body})
