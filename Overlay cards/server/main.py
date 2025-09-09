from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse
import json
from typing import Set

app = FastAPI(title="Overlay Cards Server")


class ConnectionManager:
    def __init__(self) -> None:
        self.active: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.add(ws)
        await self.broadcast_players()

    def disconnect(self, ws: WebSocket):
        if ws in self.active:
            self.active.remove(ws)

    async def send_json(self, ws: WebSocket, obj):
        await ws.send_text(json.dumps(obj))

    async def broadcast(self, obj):
        data = json.dumps(obj)
        for w in list(self.active):
            try:
                await w.send_text(data)
            except Exception:
                # drop broken connections
                self.disconnect(w)
        # After broadcast, also ensure counts are correct if any dropped

    async def broadcast_players(self):
        await self.broadcast({"type": "players", "count": len(self.active)})


manager = ConnectionManager()


@app.get("/", response_class=PlainTextResponse)
def root():
    return "Overlay Cards Server running. Connect via ws://<host>:8080/ws"


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await manager.connect(ws)
    try:
        await manager.send_json(ws, {"type": "welcome", "message": "connected"})
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except Exception:
                await manager.send_json(ws, {"type": "error", "message": "invalid json"})
                continue

            t = msg.get("type")
            if t == "ping":
                await manager.send_json(ws, {"type": "pong"})
            else:
                # echo anything else for now
                await manager.send_json(ws, {"type": "echo", "data": msg})
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(ws)
        # Notify everyone about new player count
        await manager.broadcast_players()
