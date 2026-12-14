import json
import websockets
import asyncio

async def call_api(ws, action, params, echo=None):
    request = {
        "action": action,
        "params": params
    }

    if echo is not None:
        request["echo"] = echo

    await ws.send(
        json.dumps(request, ensure_ascii=False)
    )

async def send_private_msg(ws, user_id, message):
    await call_api(ws, "send_private_msg", {
        "user_id": user_id,
        "message": message
    })

async def send_group_msg(ws, group_id, message):
    await call_api(ws, "send_group_msg", {
        "group_id": group_id,
        "message": message
    })

async def delete_msg(ws, message_id):
    await call_api(ws, "delete_msg", {
        "message_id": message_id
    })

async def group_poke(ws, group_id, user_id):
    await call_api(ws, "group_poke", {
        "group_id": group_id,
        "user_id": user_id
    })

async def friend_poke(ws, user_id):
    await call_api(ws, "friend_poke", {
        "user_id": user_id
    })