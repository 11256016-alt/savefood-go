"""Local-only SQLite demo. Use app.py and explicit configuration for deployments."""
import secrets
from pathlib import Path

from sqlalchemy import URL

from app import create_app

DEMO_DATABASE = Path(__file__).resolve().parent / "instance" / "demo.sqlite3"


def create_demo_app():
    return create_app({
        "SECRET_KEY": secrets.token_hex(32),
        "SQLALCHEMY_DATABASE_URI": URL.create("sqlite", database=str(DEMO_DATABASE)),
        "SESSION_COOKIE_SECURE": False,
        "DEMO_MODE": True,
    })


if __name__ == "__main__":
    if not DEMO_DATABASE.is_file():
        raise SystemExit("示範資料庫尚未建立。請先依 README 的 SQLite 示範版步驟初始化。")
    create_demo_app().run(host="127.0.0.1", port=5087, use_reloader=False)
