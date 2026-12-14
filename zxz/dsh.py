import asyncio
import json
import os
import uuid
import time
import re
import platform
from websockets.sync.client import connect
from websockets.exceptions import WebSocketException
from pathlib import Path
from http.cookiejar import CookieJar
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener
from urllib.error import HTTPError, URLError


BASE = "http://127.0.0.1:3081"


CHAT_DATA = Path(__file__).resolve().parent / ".qq-chats"


OWNER_QQ = 303214986


class PresetLocked(ValueError):
    pass


class PresetUnavailable(ValueError):
    pass


class DshFailure(ValueError):
    """Only fixed stage names and protocol error codes may reach QQ."""


def error_code(value):
    return value if isinstance(value, str) and re.fullmatch(r"[a-z0-9-]+/[a-z0-9-]+", value) else "unknown"


def current_session(rpc, kind, chat_id, new_session, requested=None):
    if kind not in ("group", "private") or type(chat_id) is not int:
        raise ValueError("Invalid chat identity")
    key = f"{kind}-{chat_id}"
    project = CHAT_DATA / "projects" / key
    project.mkdir(parents=True, exist_ok=True)
    pointer = CHAT_DATA / (key + ".json")
    saved = json.loads(pointer.read_text("utf-8")) if pointer.exists() else {}
    default = None if kind == "private" and chat_id == OWNER_QQ else "group-query"
    preset = requested or saved.get("preset", default)
    session = saved.get("sessionId")
    if session and not new_session:
        if requested is None and ("preset" in saved or preset is None):
            return session
        # 首次迁移旧记录，或管理员显式切换。
        if rpc("agentPresets/composed", agentId=session) != preset:
            try:
                rpc("agentPresets/select", agentId=session, agentPreset=preset)
            except PresetLocked:
                new_session = True
    if not session or new_session:
        workspace = rpc("workspace/create", {"path": str(project)})["workspace"]
        request = {"workspaceId": workspace["workspaceId"], "sessionId": str(uuid.uuid4())}
        if preset is not None:
            request["agentPreset"] = preset
        session = rpc("session/create", request)["sessionId"]
    temporary = pointer.with_suffix(".tmp")
    temporary.write_text(json.dumps({"sessionId": session, "preset": preset}), encoding="utf-8")
    temporary.replace(pointer)
    return session


HELP = """/new (/new-session、/reset、/clear) 新会话
/archive 归档；/unarchive (/restore) 恢复
/compact 压缩历史
/model [provider/model] 查看或切换模型
/preset [id] 查看或切换预设
/bot-ping 连通延迟；/bot-version 版本；/bot-me 身份
/bot-status 会话状态；/bot-help 帮助
/hello 问候；/ping 固定回复"""

ALIASES = {"/new-session": "/new", "/reset": "/new", "/clear": "/new", "/restore": "/unarchive"}
ADMIN_COMMANDS = set(ALIASES) | set(ALIASES.values()) | {
    "/archive", "/compact", "/model", "/preset", "/bot-ping", "/bot-version",
    "/bot-me", "/bot-status", "/bot-help",
}


def is_archived(cookies, session):
    request = Request(BASE + "/api/remote.mux")
    cookies.add_cookie_header(request)
    with connect("ws://127.0.0.1:3081/api/remote.mux", origin=BASE,
                 additional_headers={"Cookie": request.get_header("Cookie", "")},
                 proxy=None, open_timeout=8, close_timeout=2) as stream:
        stream.send(json.dumps({"type": "open", "streamId": "archive-check",
                                "endpoint": "workspace/follow", "payload": {"args": {}}}))
        frame = json.loads(stream.recv(timeout=8))
        baseline = frame.get("value", {})
        if baseline.get("type") != "baseline":
            raise DshFailure("workspace/follow：" + error_code(frame.get("error", {}).get("code")))
        return session in baseline["value"]["archivedSessionIds"]


def _ask(question, kind, chat_id, command, argument, identity, local_reply):
    started = time.monotonic()
    login = os.environ.get("DSH_WEB_LOGIN_URL", "").strip()
    url = urlsplit(login)
    if (url.scheme, url.netloc, url.path) != ("http", "127.0.0.1:3081", "/") or not parse_qs(url.query).get("token"):
        return "机器人还没配置好 DSH 登录链接喵"

    cookies = CookieJar()
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(cookies))
    with client.open(login, timeout=10):
        pass

    def rpc(endpoint, request=None, **args):
        rpc_id = str(uuid.uuid4())
        body = {"type": "client-request", "rpcId": rpc_id, "method": endpoint,
                "payload": {"args": args if request is None else {"request": request}}}
        req = Request(BASE + "/api/" + endpoint, data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json", "Origin": BASE})
        try:
            with client.open(req, timeout=180 if endpoint == "commands/execute" else 40) as response:
                envelope = json.load(response)
        except HTTPError as exc:
            raise DshFailure(f"{endpoint}：HTTP {exc.code}") from exc
        result = envelope["result"]
        if envelope["rpcId"] != rpc_id:
            raise DshFailure(endpoint + "：响应编号不匹配")
        if not result["ok"]:
            code = result.get("error", {}).get("code")
            if code == "agent-preset/locked":
                raise PresetLocked()
            if code in ("agent-preset/not-found", "agent-preset/invalid"):
                raise PresetUnavailable(code)
            raise DshFailure(endpoint + "：" + error_code(code))
        return result["value"]

    pointer = CHAT_DATA / f"{kind}-{chat_id}.json"
    session = json.loads(pointer.read_text("utf-8"))["sessionId"] if pointer.exists() else None
    if session and command == "/unarchive":
        rpc("workspace/unarchiveSession", {"sessionId": session})
        return "当前会话已恢复！"
    try:
        archived = bool(session and is_archived(cookies, session))
    except (OSError, WebSocketException, ValueError, KeyError, TypeError) as exc:
        if isinstance(exc, DshFailure):
            raise
        raise DshFailure("workspace/follow：" + type(exc).__name__) from exc
    if archived and command != "/bot-status":
        return None
    if local_reply is not None:
        return local_reply
    if command == "/unarchive":
        return "当前还没有会话喵"
    previous = session
    session = current_session(rpc, kind, chat_id, command == "/new",
                              argument if command == "/preset" and argument else None)
    target = {"sessionId": session}
    if command == "/new":
        return "已在当前项目中开启新对话喵！"
    if command == "/archive":
        rpc("workspace/archiveSession", target)
        return "已归档喵！管理员可用 /restore 恢复"
    if command == "/compact":
        execution = rpc("commands/execute", agentId=session, line="/compact", submittedAttachments=[])
        result = (execution or {}).get("result", {})
        if result.get("kind") != "success":
            return "压缩未完成捏，请在 DSH 网页查看"
        return result.get("text") or "历史已压缩🗃️"
    if command == "/model":
        if argument:
            provider, sep, model = argument.partition("/")
            if not sep or not provider or not model:
                return "用法：/model provider/model"
            selected = rpc("session/selectModel", dict(target, provider=provider, model=model))["selected"]
            return f"模型：{selected['provider']}/{selected['model']}"
        projection = rpc("session/projections", target) or {}
        selection = projection.get("values", {}).get("modelSelection") or {}
        catalog = rpc("models/catalog")
        selected = selection.get("next") or catalog["default"]
        lines = [f"当前模型：{selected['provider']}/{selected['model']}", "可用模型："]
        for group in catalog["groups"]:
            if group["models"]:
                lines.append(f"【{group['name']}】")
                lines.extend(f"{group['id']}/{model['id']}" for model in group["models"])
        if len(lines) == 2:
            lines.append("暂未获取到可用模型。")
        if catalog.get("failures"):
            lines.append("目录读取失败：" + "、".join(item["name"] for item in catalog["failures"]))
        lines.append("切换用法：/model provider/model")
        return "\n".join(lines)
    if command == "/preset":
        preset = rpc("agentPresets/composed", agentId=session)
        note = "（已在同一项目开启新会话，旧对话已保留）" if previous and previous != session else ""
        return "预设：" + (preset or "默认") + note
    if command == "/bot-status" and archived:
        return "当前会话已归档。"
    state = rpc("session/state", target)
    if command == "/bot-status":
        return f"会话 {session}，" + ("运行中" if state["running"] else "空闲")
    if command == "/bot-ping":
        return f"机器人 → DSH 往返（含认证和状态读取）：{(time.monotonic()-started)*1000:.0f} ms"
    cursor = state["cursor"]
    question = json.dumps({**identity, "text": question}, ensure_ascii=False)
    rpc("session/prompt", {"sessionId": session, "requestId": str(uuid.uuid4()), "mode": "queue",
                   "content": [{"type": "text", "text": question}]})
    for _ in range(4):
        turn = rpc("session/wait", {"sessionId": session, "afterSeq": cursor,
                                    "timeoutMs": 30000, "maxMessages": 1})
        if turn["reason"] == "timeout":
            continue
        if turn["reason"] == "input-required":
            return "这次查询需要在 DSH 网页中确认。"
        for record in turn["output"]["records"]:
            event = record["event"]
            if event["type"] == "assistant/message" and not event["data"].get("interrupted"):
                blocks = event["data"]["message"]["content"]
                answer = "".join(b["text"] for b in blocks if b["type"] == "text").strip()
                if answer:
                    return answer
        return "DSH 没有返回可发送的文字。"
    return "这次查询等待超时了。"


async def ask_dsh(question, kind, chat_id, command, argument, identity, local_reply=None):
    try:
        return await asyncio.to_thread(_ask, question, kind, chat_id, command, argument, identity, local_reply)
    except HTTPError as exc:
        return f"DSH 登录失败（HTTP {exc.code}）。请检查运行机器人的终端里的登录链接。"
    except PresetUnavailable as exc:
        return "DSH 未注册这个预设。" if str(exc) == "agent-preset/not-found" else "DSH 已找到预设，但预设配置未通过校验。"
    except DshFailure as exc:
        print("DSH 调用失败", str(exc))
        return f"DSH 调用失败（{exc}）。"
    except (WebSocketException, URLError, OSError, ValueError, KeyError, TypeError) as exc:
        print("DSH 调用异常", type(exc).__name__)
        return f"DSH 请求未完成（{type(exc).__name__}）。"
