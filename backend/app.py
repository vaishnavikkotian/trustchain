"""Flask application factory."""
from flask import Flask, g, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from .config import BASE_DIR, Config
from .crypto_utils import Signer
from .db import init_schema
from .ledger import LedgerError, create_ledger
from .routes import admin, manufacturer, public
from .util import ApiError

PAGES = {
    "/": "index.html", "/verify": "verify.html", "/result": "result.html", "/account": "account.html",
    "/manufacturer/login": "manufacturer_login.html", "/manufacturer": "manufacturer.html",
    "/manufacturer/new-product": "product_form.html", "/manufacturer/qr": "qr.html",
    "/admin/login": "admin_login.html", "/admin": "admin.html",
}


def create_app(config=None):
    config = config or Config()
    app = Flask(__name__, template_folder=str(BASE_DIR / "frontend" / "templates"),
                static_folder=str(BASE_DIR / "frontend" / "static"))
    app.config.update(TC=config, MAX_CONTENT_LENGTH=64 * 1024)
    if not config.DB_PATH.exists():
        init_schema(config.DB_PATH)
    signer = Signer(config.INSTANCE_DIR / "signing_key.pem")
    app.extensions.update(signer=signer, ledger=create_ledger(config, signer))
    for module in (public, manufacturer, admin):
        app.register_blueprint(module.bp)

    for path, template in PAGES.items():
        app.add_url_rule(path, endpoint=template, view_func=lambda t=template: render_template(t))

    @app.teardown_appcontext
    def close_db(_):
        if "db" in g:
            g.pop("db").close()

    @app.errorhandler(ApiError)
    def api_error(err):
        return jsonify(error=err.message), err.status

    @app.errorhandler(LedgerError)
    def ledger_error(err):
        return jsonify(error=str(err)), 503

    @app.errorhandler(Exception)
    def other_error(err):
        if isinstance(err, HTTPException):
            return (jsonify(error=err.description), err.code) if request.path.startswith("/api/") else err
        app.logger.exception("Unhandled error")
        return jsonify(error="Something went wrong on the server."), 500

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob: https://tile.openstreetmap.org; media-src 'self' blob:; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
