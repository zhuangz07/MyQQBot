import msg_handler as mh

import asyncio
import json
import websockets



WS_URL = "ws://127.0.0.1:3001"
TOKEN = "zhuangzhu0717"  # 填写你设置的 Access Token


async def main():
    headers = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}

    async with websockets.connect(
        WS_URL,
        additional_headers=headers
    ) as ws:
        print("已连接 LLBot！")

        async for raw_message in ws:
            data = json.loads(raw_message)

            if data.get("meta_event_type") != "heartbeat":
                print(json.dumps(
                                data,
                                ensure_ascii=False,
                                indent=2
                            ))

            if data.get("post_type") == "message":
                if data.get("message_type") == "private":
                    await mh.handle_private_msg(ws, data)

                elif data.get("message_type") == "group":
                    await mh.handle_group_msg(ws, data)

            elif data.get("post_type") == "notice":
                if mh.is_poke_me(data):
                    await mh.handle_poke(ws, data)

asyncio.run(main())