"""Stops oversized uploads while the body is still arriving.

Starlette spools a whole multipart body to disk before a handler runs, so a check inside the handler is too
late. This counts bytes as they arrive on POST /uploads and answers 413 as soon as the limit (plus a little
slack for multipart framing) is passed. The handler still enforces the exact file size.
"""

from fastapi import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings

SLACK_BYTES = 64 * 1024
TOO_LARGE = "File is larger than the {mb} MB limit"


class UploadSizeLimit:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"].rstrip("/") != "/uploads":
            return await self.app(scope, receive, send)
        settings = get_settings()
        limit = settings.max_upload_bytes + SLACK_BYTES
        detail = TOO_LARGE.format(mb=settings.max_upload_mb)
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            response = JSONResponse({"detail": detail}, status_code=413)
            return await response(scope, receive, send)
        received = 0

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:  # an HTTPException here is turned into a 413 by FastAPI
                    raise HTTPException(413, detail)
            return message

        await self.app(scope, counting_receive, send)
