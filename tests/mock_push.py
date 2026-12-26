"""Captures push notifications (instead of ntfy) for tests."""
import json, sys
from aiohttp import web
log = sys.argv[1]
async def h(r):
    body = await r.text()
    with open(log, "a") as f: f.write(json.dumps({"title": r.headers.get("Title"), "click": r.headers.get("Click"), "body": body}) + "\n")
    return web.Response(text="ok")
app = web.Application(); app.router.add_post("/{t}", h)
web.run_app(app, host="127.0.0.1", port=int(sys.argv[2]), print=None)
