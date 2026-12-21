# -*- coding: utf-8 -*-
"""Entry point: starts the HTTP server and the TCP game server."""
import argparse
import asyncio
import json
import logging
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

import game
import httpd
from store import Store


def load_config(path):
    with open(path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    for key in ("db_path", "data_dir"):
        if key in cfg and not os.path.isabs(cfg[key]):
            cfg[key] = os.path.join(_here, cfg[key])
    return cfg


async def amain(cfg):
    store = Store(cfg["db_path"])
    http_server = httpd.HttpServer(cfg, store)
    game_server = game.GameServer(cfg, store)
    await http_server.start()
    await game_server.start()
    logging.getLogger("mj").info("server ready: game=%s:%s http=%s:%s zone=%s",
                                 cfg["public_host"], cfg["game_port"],
                                 cfg["public_host"], cfg["http_port"], cfg["zone_id"])
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await game_server.stop()
        await http_server.stop()
        store.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(_here, "config.json"))
    ap.add_argument("--log-level", default="INFO")
    args = ap.parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
    cfg = load_config(args.config)
    try:
        asyncio.run(amain(cfg))
    except KeyboardInterrupt:
        print("bye")


if __name__ == "__main__":
    main()
