import os

from flask import Flask, render_template, request, url_for
from flask_wtf.csrf import CSRFProtect

from config import Config
from geo import ORIGIN
from images import register_image_helpers
from models import db, renew_daily_products


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY") or not app.config.get("SQLALCHEMY_DATABASE_URI"):
        raise RuntimeError("請先在環境變數或 .env 設定 SECRET_KEY 和 DATABASE_URL。")
    os.makedirs(app.instance_path, exist_ok=True)
    if app.config.get("TRUST_PROXY"):
        # Behind Tailscale Serve/Funnel or another reverse proxy: trust one hop for client IP and scheme.
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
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
    register_image_helpers(app)

    @app.before_request
    def renew_simulated_products():
        # 模擬商品截止後換成下一批，示範站不需要排程也不會變成空的。
        if request.endpoint not in (None, "static", "healthz"):
            renew_daily_products()

    @app.context_processor
    def map_origin():
        return {"origin": ORIGIN}

    @app.context_processor
    def pagination_links():
        def page_url(page):
            params = request.args.to_dict()
            params.update(request.view_args or {})
            params["page"] = page
            return url_for(request.endpoint, **params)
        return {"page_url": page_url}

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    def error_page(status, title, message):
        return render_template("error.html", title=title, message=message, status=status), status

    @app.errorhandler(400)
    def bad_request(error):
        return error_page(400, "請求無法完成", "請求無效或安全驗證已過期，請重新整理後再試。")

    @app.errorhandler(403)
    def forbidden(error):
        return error_page(403, "沒有權限", "您沒有權限執行此操作。")

    @app.errorhandler(404)
    def not_found(error):
        return error_page(404, "找不到想要的內容", "找不到此頁面或商品，可能已售完、下架或過期。")

    @app.errorhandler(405)
    def not_allowed(error):
        return error_page(405, "不支援此操作", "此頁面不支援這個操作方式。")

    @app.errorhandler(413)
    def too_large(error):
        return error_page(413, "檔案太大", "上傳資料超過 5 MB，請縮小圖片後再試。")

    @app.errorhandler(500)
    def server_error(error):
        db.session.rollback()
        return error_page(500, "系統暫時發生問題", "系統發生未預期的錯誤，請稍後再試。")

    return app


if __name__ == "__main__":
    create_app().run()
