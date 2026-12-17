"""python -m live_minutes  [--config PATH] [--host 127.0.0.1] [--port 8125]"""
import argparse
import logging
import os

import uvicorn

from . import config
from .app import create_app


def main():
    ap = argparse.ArgumentParser(prog="live_minutes")
    ap.add_argument("--config", default=os.environ.get("LM_CONFIG", "/etc/live-minutes/config.yaml"))
    ap.add_argument("--host", default=os.environ.get("LM_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("LM_PORT", "8125")))
    a = ap.parse_args()
    cfg = config.load(a.config)
    logging.basicConfig(level=str(cfg["server"]["log_level"]).upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    uvicorn.run(create_app(cfg), host=a.host, port=a.port, proxy_headers=False, ws_max_size=256 * 1024,
                log_level=str(cfg["server"]["log_level"]).lower())


if __name__ == "__main__":
    main()
