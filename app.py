import os

from flask import Flask, render_template, request, url_for
from flask_wtf.csrf import CSRFProtect

from config import Config
from models import db


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY") or not app.config.get("SQLALCHEMY_DATABASE_URI"):
        raise RuntimeError("請先在環境變數或 .env 設定 SECRET_KEY 和 DATABASE_URL。")
    os.makedirs(app.instance_path, exist_ok=True)
    db.init_app(app)
    CSRFProtect(app)

    from routes.public import bp as public_bp
    from routes.auth import bp as auth_bp
    from routes.store import bp as store_bp
    from routes.admin import bp as admin_bp
    from commands import register_commands

    for blueprint in (public_bp, auth_bp, store_bp, admin_bp):
        app.register_blueprint(blueprint)
    register_commands(app)

    @app.context_processor
    def pagination_links():
        def page_url(page):
            params = request.args.to_dict()
            params.update(request.view_args or {})
            params["page"] = page
            return url_for(request.endpoint, **params)
        return {"page_url": page_url}

    @app.errorhandler(413)
    def too_large(error):
        return render_template("error.html", message="上傳資料超過 5 MB，請縮小圖片後再試。"), 413

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("error.html", message="請求無效或安全驗證已過期，請重新整理後再試。"), 400

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("error.html", message="您沒有權限執行此操作。"), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("error.html", message="找不到此頁面或商品。"), 404

    return app


if __name__ == "__main__":
    create_app().run()
