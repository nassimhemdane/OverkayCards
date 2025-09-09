import asyncio
import json
import os
import sys
import websockets


async def main():
    uri = (
        sys.argv[1]
        if len(sys.argv) > 1
        else os.environ.get("WS_URL", "ws://127.0.0.1:8080/ws")
    )
    async with websockets.connect(uri) as ws:
        print("Connected to", uri)
        # Expect welcome
        msg = await ws.recv()
        print("<-", msg)
        await ws.send(json.dumps({"type": "ping"}))
        print("-> ping")
        reply = await ws.recv()
        print("<-", reply)


if __name__ == "__main__":
    asyncio.run(main())
