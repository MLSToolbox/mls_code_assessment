from flask import Flask, request, g
from flask_cors import CORS
import logging
import time
import config.settings as config

logger = logging.getLogger(__name__)


def setup_middleware(app: Flask) -> Flask:

    CORS(app, supports_credentials=True, origins=['*'])
    app.config["CORS_HEADERS"] = ["Content-Type", "X-Requested-With", "X-CSRFToken"]

    @app.before_request
    def log_request():
        g.start_time = time.time()
        logger.info(
            "Request: %s %s", request.method, request.path,
            extra={'method': request.method, 'path': request.path}
        )



    @app.after_request
    def log_response(response):
        duration = time.time() - g.start_time
        logger.info(
            "Response: %s - %.3fs", response.status_code, duration,
            extra={'status_code': response.status_code, 'duration_s': round(duration, 3)}
        )
        return response

    return app
