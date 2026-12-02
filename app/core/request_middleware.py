import logging
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logs import request_id_var

logger = logging.getLogger("forge.access")


def _incoming_request_id(scope: Scope) -> str | None:
    # usage_logs.request_id is a UUID column, so only accept a client's ID
    # if it parses as one. Anything else gets replaced with a fresh ID.
    for name, value in scope["headers"]:
        if name == b"x-request-id":
            try:
                return str(uuid.UUID(value.decode("latin-1")))
            except ValueError:
                return None
    return None


class RequestContextMiddleware:
    """
    Gives every request an ID, returns it in the X-Request-ID header, and
    writes one JSON access log line when the response is finished.

    Plain ASGI for the same reason as MetricsMiddleware: the log line and
    duration should cover the whole stream, not just the headers.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _incoming_request_id(scope) or str(uuid.uuid4())
        token = request_id_var.set(request_id)
        start = time.perf_counter()
        status = 500  # stays 500 if the app crashes before sending a response

        async def send_with_request_id(message: Message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            # Prometheus scrapes every 15s, logging those would drown real traffic
            if scope["path"] != "/metrics":
                route = scope.get("route")
                logger.log(
                    logging.ERROR if status >= 500 else logging.INFO,
                    "request",
                    extra={
                        "method": scope["method"],
                        "route": route.path if route else "unmatched",
                        "status": status,
                        "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                        # set by the auth dependency, missing for unauthenticated requests
                        "client_id": scope.get("state", {}).get("client_id"),
                    },
                )
            request_id_var.reset(token)
