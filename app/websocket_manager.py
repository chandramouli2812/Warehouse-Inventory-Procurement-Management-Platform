import asyncio
import json
from typing import Dict, List

from fastapi import WebSocket


class ConnectionManager:
    """
    Tracks active WebSocket connections per channel (inventory, alerts, transfers).
    Each channel can broadcast JSON-serializable events to all connected clients.
    """

    def __init__(self):
        self.channels: Dict[str, List[WebSocket]] = {
            "inventory": [],
            "alerts": [],
            "transfers": [],
        }

    async def connect(self, channel: str, websocket: WebSocket):
        await websocket.accept()
        self.channels.setdefault(channel, []).append(websocket)

    def disconnect(self, channel: str, websocket: WebSocket):
        if websocket in self.channels.get(channel, []):
            self.channels[channel].remove(websocket)

    async def broadcast(self, channel: str, event: str, payload: dict):
        message = json.dumps({"event": event, "data": payload})
        dead_connections = []
        for connection in self.channels.get(channel, []):
            try:
                await connection.send_text(message)
            except Exception:
                dead_connections.append(connection)
        for dc in dead_connections:
            self.disconnect(channel, dc)


manager = ConnectionManager()


def safe_broadcast(channel: str, event: str, payload: dict):
    """
    Fire-and-forget broadcast usable from sync FastAPI route handlers.
    No-ops quietly if there's no running event loop (e.g. under a sync
    TestClient / pytest run) instead of raising.
    """
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(manager.broadcast(channel, event, payload))
    except RuntimeError:
        pass

