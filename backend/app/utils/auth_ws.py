from fastapi import HTTPException, WebSocket

from app.utils.auth import decode_access_token


def get_ws_token(websocket: WebSocket) -> str | None:
    auth_header = websocket.headers.get("authorization") or ""
    token = None
    if auth_header.lower().startswith("bearer "):
        token = auth_header.split(" ", 1)[1].strip()

    if not token:
        token = websocket.query_params.get("token")

    if not token:
        return None

    return token


async def get_ws_token_payload(websocket: WebSocket) -> dict | None:
    token = get_ws_token(websocket)
    if not token:
        return None
    try:
        return await decode_access_token(token)
    except HTTPException:
        return None
