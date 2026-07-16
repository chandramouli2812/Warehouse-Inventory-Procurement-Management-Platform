from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.websocket_manager import manager

router = APIRouter(tags=["WebSockets"])


@router.websocket("/ws/inventory")
async def ws_inventory(websocket: WebSocket):
    await manager.connect("inventory", websocket)
    try:
        while True:
            await websocket.receive_text()  # keepalive / ping-pong from client
    except WebSocketDisconnect:
        manager.disconnect("inventory", websocket)


@router.websocket("/ws/alerts")
async def ws_alerts(websocket: WebSocket):
    await manager.connect("alerts", websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect("alerts", websocket)


@router.websocket("/ws/transfers")
async def ws_transfers(websocket: WebSocket):
    await manager.connect("transfers", websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect("transfers", websocket)
