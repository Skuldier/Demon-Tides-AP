"""Connect to a local AP server as a given slot, send !release, then disconnect.
Used during multi-world testing to push the named slot's remaining items to
their owners without needing a real client running for that slot."""
import asyncio
import json
import sys

import websockets


async def release(uri: str, game: str, name: str, password: str = "") -> None:
    print(f"connecting to {uri} as {name!r} (game={game!r})...")
    async with websockets.connect(uri, max_size=None) as ws:
        # 1) Receive RoomInfo (server's hello).
        room_info_raw = await ws.recv()
        room_info = json.loads(room_info_raw)[0]
        print(f"RoomInfo: version={room_info.get('version')}, "
              f"password={room_info.get('password')}, games={room_info.get('games')}")

        # 2) Get the DataPackage so the server knows we're alive (optional but safer).
        await ws.send(json.dumps([{
            "cmd": "GetDataPackage",
            "games": [game],
        }]))
        _ = await ws.recv()  # DataPackage reply, ignore

        # 3) Connect packet.
        await ws.send(json.dumps([{
            "cmd": "Connect",
            "password": password,
            "name": name,
            "version": {"major": 0, "minor": 6, "build": 7, "class": "Version"},
            "tags": ["TextOnly"],
            "items_handling": 0,  # don't bother receiving items
            "uuid": "demontides-ap-release-script",
            "game": game,
            "slot_data": False,
        }]))

        # 4) Wait for Connected or ConnectionRefused.
        while True:
            reply_raw = await ws.recv()
            replies = json.loads(reply_raw)
            for r in replies:
                cmd = r.get("cmd")
                print(f"  <- {cmd}: {json.dumps(r)[:300]}")
                if cmd == "Connected":
                    # 5) Send !release.
                    print(">>> !release")
                    await ws.send(json.dumps([{
                        "cmd": "Say",
                        "text": "!release",
                    }]))
                elif cmd == "ConnectionRefused":
                    raise SystemExit(f"Connection refused: {r.get('errors')}")
                elif cmd == "PrintJSON":
                    # The server echoes the release confirmation.
                    text = "".join(t.get("text", "") for t in r.get("data", []))
                    if text.strip():
                        print(f"  server: {text}")
                    if "release" in text.lower() or "no longer" in text.lower() or "forfeit" in text.lower():
                        print("released. closing.")
                        return


if __name__ == "__main__":
    uri  = sys.argv[1] if len(sys.argv) > 1 else "ws://localhost:38281"
    game = sys.argv[2] if len(sys.argv) > 2 else "Autopelago"
    name = sys.argv[3] if len(sys.argv) > 3 else "AutoRat"
    try:
        asyncio.run(asyncio.wait_for(release(uri, game, name), timeout=10))
    except asyncio.TimeoutError:
        print("(timeout — release may have still gone through; check server log)")
