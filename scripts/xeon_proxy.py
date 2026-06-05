#!/usr/bin/env python3
"""Local header-injecting proxy: Odysseus -> (this) -> ngrok -> Xeon Ollama.

Odysseus's endpoint config can't send the ngrok browser-skip header or HTTP
basic-auth, so it points at this local proxy instead. We inject both and
forward (streaming) to the public ngrok URL.

When the ngrok URL rotates (free plan), update XEON_NGROK_URL and restart this
proxy — the Odysseus endpoint (http://127.0.0.1:11435/v1) never changes.

Run:
  XEON_NGROK_URL=https://....ngrok-free.app \
  XEON_USER=odysseus XEON_PASS='...' \
  ./venv/bin/python scripts/xeon_proxy.py
"""
import base64
import os

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.responses import StreamingResponse
from starlette.routing import Route

TARGET = os.environ.get(
    "XEON_NGROK_URL", "https://21ec-201-75-187-44.ngrok-free.app"
).rstrip("/")
USER = os.environ.get("XEON_USER", "odysseus")
PASS = os.environ.get("XEON_PASS", "Ody55eu5_Xeon_2026!")
_AUTH = "Basic " + base64.b64encode(f"{USER}:{PASS}".encode()).decode()
_TARGET_HOST = httpx.URL(TARGET).host

_client = httpx.AsyncClient(timeout=httpx.Timeout(None))

# Headers we must not copy verbatim from the incoming request to upstream.
_HOP = {"host", "content-length", "transfer-encoding", "connection",
        "keep-alive", "te", "trailer", "upgrade", "proxy-authorization",
        "authorization"}


async def _proxy(request):
    url = TARGET + request.url.path
    if request.url.query:
        url += "?" + request.url.query
    body = await request.body()

    headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP}
    headers["authorization"] = _AUTH
    headers["ngrok-skip-browser-warning"] = "true"
    headers["host"] = _TARGET_HOST

    req = _client.build_request(request.method, url, headers=headers, content=body)
    resp = await _client.send(req, stream=True)

    async def body_iter():
        try:
            async for chunk in resp.aiter_raw():
                yield chunk
        finally:
            await resp.aclose()

    drop = {"content-length", "transfer-encoding", "connection", "keep-alive"}
    out_headers = {k: v for k, v in resp.headers.items() if k.lower() not in drop}
    return StreamingResponse(body_iter(), status_code=resp.status_code, headers=out_headers)


app = Starlette(routes=[
    Route("/{path:path}", _proxy,
          methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"]),
])


if __name__ == "__main__":
    port = int(os.environ.get("XEON_PROXY_PORT", "11436"))
    print(f"[xeon_proxy] forwarding 127.0.0.1:{port} -> {TARGET} (user={USER})")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
