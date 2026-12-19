from __future__ import annotations

from uuid import uuid4

from starlette.datastructures import MutableHeaders


class RequestIdMiddleware:
    """Выдаёт каждому запросу request_id: он попадает в тело ошибки и в заголовок X-Request-ID."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = "req_" + uuid4().hex[:8]
        scope.setdefault("state", {})["request_id"] = request_id

        async def send_with_header(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        await self.app(scope, receive, send_with_header)
