from flask import Blueprint, current_app, render_template, send_from_directory

web_bp = Blueprint("web", __name__)


@web_bp.get("/")
def home():
    return render_template("dashboard.html")


@web_bp.get("/manifest.webmanifest")
def manifest():
    return send_from_directory(
        current_app.static_folder,
        "manifest.webmanifest",
        mimetype="application/manifest+json",
    )


@web_bp.get("/manifest.json")
def manifest_json():
    return send_from_directory(
        current_app.static_folder,
        "manifest.json",
        mimetype="application/manifest+json",
    )


@web_bp.get("/service-worker.js")
def service_worker():
    response = send_from_directory(
        current_app.static_folder,
        "service-worker.js",
        mimetype="application/javascript",
    )
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response
