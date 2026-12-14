from onebot import *
from message import *
from dsh import ask_dsh, ADMIN_COMMANDS, ALIASES, HELP, CHAT_DATA
import platform
from importlib.metadata import version
from pathlib import Path
import os

import random

ADMIN = {
    303214986: "庄主"
}
ALLOWED_FRIENDS = {
    303214986: "庄主",
    3436620894: "庄主的小号"
}

ALLOWED_GROUPS = {
    1140240471: "test"
}

BLOCKED_USERS = {
    1234567890: "恶意用户",
    114512: "其它机器人"
}

def is_poke_me(data):
    return (
        data.get("post_type") == "notice" and
        data.get("notice_type") == "notify" and
        data.get("sub_type") == "poke" and
        data.get("target_id") == data.get("self_id")
    )

async def chat_reply(ws, data, kind, chat_id, name):
    user_id = data["user_id"]
    segments = data.get("message", [])
    if not segments or any(seg["type"] != "text" for seg in segments):
        return None
    text = "".join(seg["data"]["text"] for seg in segments).strip()
    if not text:
        return None
    parts = text.split(maxsplit=1)
    token = parts[0]
    command = ALIASES.get(token, token) if token in ADMIN_COMMANDS else None
    argument = parts[1] if len(parts) == 2 else ""
    local = None
    if command and user_id not in ADMIN:
        local = "该指令仅管理员可用。"
    elif command and argument and command not in ("/model", "/preset"):
        local = "用法：" + token
    elif command == "/bot-help":
        local = HELP
    elif command == "/bot-me":
        local = f"OneBot QQ 号：{user_id}（此接口不提供腾讯官方 OpenID）"
    elif command == "/bot-version":
        package = Path(os.environ.get("APPDATA", "")) / "npm/node_modules/@deepseek-ai/dsh/package.json"
        cli = json.loads(package.read_text("utf-8"))["version"] if package.is_file() else "未知"
        local = f"庄小庄 · OneBot 11 · Python {platform.python_version()} · websockets {version('websockets')} · 本机 DSH CLI {cli}"
    elif text == "/hello":
        local = name + "泥嚎！"
    elif text == "/ping":
        local = "/pong"
    if local is not None:
        command = None
        if not (CHAT_DATA / f"{kind}-{chat_id}.json").exists():
            return local
    sender = data["sender"]
    identity = {"qq": str(user_id), "card": sender.get("card", ""),
                "nickname": sender.get("nickname", ""), "chat_type": kind}
    if kind == "group":
        identity["group_id"] = str(chat_id)
    reply = await ask_dsh(text, kind, chat_id, command, argument, identity, local)
    if command == "/bot-ping" and reply and reply.startswith("机器人 →"):
        waiter = await ws.ping()
        try:
            latency = await asyncio.wait_for(waiter, timeout=5)
            reply += f"；机器人 → LLBot WebSocket：{latency*1000:.0f} ms"
        except asyncio.TimeoutError:
            reply += "；LLBot WebSocket ping 超时"
    return reply


async def handle_private_msg(ws, data):
    user_id = data["user_id"]
    if user_id == data.get("self_id") or user_id in BLOCKED_USERS:
        return
    if user_id not in ADMIN and user_id not in ALLOWED_FRIENDS:
        return
    reply = await chat_reply(ws, data, "private", user_id, ADMIN.get(user_id) or ALLOWED_FRIENDS[user_id])
    if reply:
        await send_private_msg(ws, user_id, [msg_text(reply)])


async def handle_group_msg(ws, data):
    group_id = data["group_id"]
    if group_id not in ALLOWED_GROUPS or data["user_id"] in BLOCKED_USERS or data["user_id"] == data.get("self_id"):
        return
    sender = data["sender"]
    reply = await chat_reply(ws, data, "group", group_id, sender.get("card") or sender.get("nickname") or "群友")
    if reply:
        await send_group_msg(ws, group_id, [msg_reply(data["message_id"]), msg_text(reply)])


POKE_REPLIES = [
    "嘤，不要戳我啦！",
    "喵？",
    "干嘛呀！",
    "戳坏了你赔！",
    "（被戳成毛球）",
    "庄小庄正在运行，请勿拍打😾",
    "🤖检测到外部机械冲击",
    "再戳就要收取运维费用了！"
]

async def handle_poke(ws, data):

    if not is_poke_me(data):
        return

    user_id = data["user_id"]
    group_id = data.get("group_id")

    # 忽略机器人自己发起的戳一戳
    if user_id == data["self_id"] or user_id in BLOCKED_USERS:
        return

    if group_id is None:
        # 私聊
        if user_id not in ADMIN:
            return

        if random.random() < 0.5:
            await friend_poke(ws, user_id)
        else:
            await send_private_msg(ws, user_id, [
                msg_text(random.choice(POKE_REPLIES))
            ])

    else:
        # 群聊
        if group_id not in ALLOWED_GROUPS:
            return

        if random.random() < 0.5:
            await group_poke(ws, group_id, user_id)
        else:
            await send_group_msg(ws, group_id, [
                msg_at(user_id),
                msg_text(random.choice(POKE_REPLIES))
            ])




