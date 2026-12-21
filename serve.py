"""Production-style local server (waitress) that only listens on 127.0.0.1.

Put Tailscale Serve/Funnel (or another reverse proxy) in front of it; never bind it to 0.0.0.0.
  * If DATABASE_URL is set in .env, the real configuration (app.py) is used.
  * Otherwise the SQLite demo database from demo.py is used.
"""
import os
import sys

from dotenv import load_dotenv
from waitress import serve

load_dotenv()

PORT = int(os.environ.get("PORT", "5087"))


def build_app():
    if os.environ.get("DATABASE_URL"):
        from app import create_app
        return create_app()
    from demo import DEMO_DATABASE, create_demo_app
    if not DEMO_DATABASE.is_file():
        sys.exit("示範資料庫尚未建立。請先依 README 的 SQLite 示範版步驟初始化。")
    return create_demo_app()


if __name__ == "__main__":
    print(f"惜食 GO 已啟動：http://127.0.0.1:{PORT}/（按 Ctrl+C 停止）")
    serve(build_app(), host="127.0.0.1", port=PORT, threads=6)
