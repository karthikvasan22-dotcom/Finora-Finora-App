from collections import defaultdict, deque
from email.message import EmailMessage
import hashlib
import hmac
import smtplib
import ssl
from threading import Lock
from time import time
from urllib.parse import quote, urlsplit

from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user, login_user, logout_user
from flask_wtf.csrf import generate_csrf
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app.api.utils import json_body
from app.extensions import db
from app.models import User

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

_LOGIN_WINDOW_SECONDS = 15 * 60
_LOGIN_MAX_FAILURES = 5
_login_failures = defaultdict(deque)
_login_lock = Lock()
_PASSWORD_RESET_MAX_AGE = 30 * 60
_PASSWORD_RESET_WINDOW_SECONDS = 15 * 60
_PASSWORD_RESET_MAX_REQUESTS = 5
_password_reset_requests = defaultdict(deque)


def _client_key():
    return request.remote_addr or "unknown"


def _too_many_failures(key, now):
    attempts = _login_failures[key]
    while attempts and now - attempts[0] >= _LOGIN_WINDOW_SECONDS:
        attempts.popleft()
    return len(attempts) >= _LOGIN_MAX_FAILURES


def _too_many_password_reset_requests(key, now):
    attempts = _password_reset_requests[key]
    while attempts and now - attempts[0] >= _PASSWORD_RESET_WINDOW_SECONDS:
        attempts.popleft()
    if len(attempts) >= _PASSWORD_RESET_MAX_REQUESTS:
        return True
    attempts.append(now)
    return False


def _password_version(user):
    digest = hmac.new(
        current_app.secret_key.encode(),
        user.password_hash.encode(),
        hashlib.sha256,
    )
    return digest.hexdigest()


def _reset_serializer():
    return URLSafeTimedSerializer(
        current_app.secret_key,
        salt="finora-password-reset",
    )


def _validate_mail_config():
    config = current_app.config
    required = ("MAIL_SERVER", "MAIL_DEFAULT_SENDER", "PUBLIC_BASE_URL")
    missing = [key for key in required if not config.get(key)]
    if missing:
        raise ValueError(
            "Password reset email is not configured. Set " + ", ".join(missing) + "."
        )
    if config.get("MAIL_USERNAME") and not config.get("MAIL_PASSWORD"):
        raise ValueError("MAIL_PASSWORD is required when MAIL_USERNAME is set.")
    if config.get("MAIL_USE_TLS") and config.get("MAIL_USE_SSL"):
        raise ValueError("Configure either MAIL_USE_TLS or MAIL_USE_SSL, not both.")

    parsed_base = urlsplit(config["PUBLIC_BASE_URL"])
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    if not parsed_base.netloc or (
        parsed_base.scheme != "https"
        and not (parsed_base.scheme == "http" and parsed_base.hostname in local_hosts)
    ):
        raise ValueError("PUBLIC_BASE_URL must use HTTPS, except for local development.")


def _send_password_reset_email(user):
    config = current_app.config
    _validate_mail_config()

    token = _reset_serializer().dumps(
        {"user_id": user.id, "password_version": _password_version(user)}
    )
    base_url = config["PUBLIC_BASE_URL"].rstrip("/")
    reset_link = f"{base_url}/#reset_token={quote(token)}"

    message = EmailMessage()
    message["Subject"] = "Reset your Finora password"
    message["From"] = config["MAIL_DEFAULT_SENDER"]
    message["To"] = user.email
    message.set_content(
        "We received a request to reset your Finora password.\n\n"
        f"Use this link within 30 minutes:\n{reset_link}\n\n"
        "If you did not request this, you can ignore this email."
    )

    server = config["MAIL_SERVER"]
    port = config["MAIL_PORT"]
    timeout = 10
    if config.get("MAIL_USE_SSL"):
        connection = smtplib.SMTP_SSL(
            server, port, timeout=timeout, context=ssl.create_default_context()
        )
    else:
        connection = smtplib.SMTP(server, port, timeout=timeout)
    with connection as smtp:
        if config.get("MAIL_USE_TLS"):
            smtp.starttls(context=ssl.create_default_context())
        if config.get("MAIL_USERNAME"):
            smtp.login(config["MAIL_USERNAME"], config["MAIL_PASSWORD"])
        smtp.send_message(message)


@auth_bp.get("/csrf")
def csrf_token():
    return jsonify(csrf_token=generate_csrf())


@auth_bp.post("/register")
def register():
    try:
        data = json_body()
        username = str(data.get("username", "")).strip()
        email = str(data.get("email", "")).strip().lower()
        password = data.get("password", "")
        if not 2 <= len(username) <= 80:
            raise ValueError("Username must be between 2 and 80 characters.")
        if not isinstance(password, str) or len(password) < 8:
            raise ValueError("Password must be at least 8 characters.")
        if len(email) > 255 or "@" not in email:
            raise ValueError("Enter a valid email address.")
        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
        )
        db.session.add(user)
        db.session.commit()
        login_user(user)
        return jsonify(user={"id": user.id, "username": user.username, "email": user.email}), 201
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except IntegrityError:
        db.session.rollback()
        return jsonify(error="That username or email is already in use."), 409


@auth_bp.post("/login")
def login():
    now = time()
    key = _client_key()
    with _login_lock:
        if _too_many_failures(key, now):
            return jsonify(error="Too many sign-in attempts. Try again in 15 minutes."), 429
    try:
        data = json_body()
    except ValueError as error:
        return jsonify(error=str(error)), 400
    identity = str(data.get("identity", data.get("email", ""))).strip().lower()
    password = data.get("password", "")
    user = User.query.filter(
        or_(User.email == identity, User.username.ilike(identity))
    ).first()
    if not user or not isinstance(password, str) or not check_password_hash(
        user.password_hash, password
    ):
        with _login_lock:
            _login_failures[key].append(now)
        return jsonify(error="Email, username, or password is incorrect."), 401
    with _login_lock:
        _login_failures.pop(key, None)
    login_user(user, remember=bool(data.get("remember", False)))
    return jsonify(user={"id": user.id, "username": user.username, "email": user.email})


@auth_bp.post("/password-reset")
def request_password_reset():
    now = time()
    key = _client_key()
    with _login_lock:
        if _too_many_password_reset_requests(key, now):
            return jsonify(
                error="Too many reset requests. Please try again in 15 minutes."
            ), 429
    try:
        data = json_body()
        email = str(data.get("email", "")).strip().lower()
        if len(email) > 255 or "@" not in email:
            raise ValueError("Enter a valid email address.")
    except ValueError as error:
        return jsonify(error=str(error)), 400

    if current_app.secret_key == "local-development-key-change-me":
        return jsonify(
            error="Password recovery is not ready. Set a unique SECRET_KEY, configure "
            "SMTP mail settings, and set PUBLIC_BASE_URL before requesting a link."
        ), 503
    try:
        _validate_mail_config()
    except ValueError as error:
        return jsonify(error=str(error)), 503

    user = User.query.filter_by(email=email).first()
    if user:
        try:
            _send_password_reset_email(user)
        except ValueError as error:
            return jsonify(error=str(error)), 503
        except (OSError, smtplib.SMTPException):
            current_app.logger.exception("Password reset email delivery failed")
            return jsonify(
                error="We could not send the reset email right now. Please try again later."
            ), 503

    return jsonify(
        message="If an account exists for this email, a password reset link has been sent."
    )


@auth_bp.post("/password-reset/confirm")
def confirm_password_reset():
    try:
        data = json_body()
        token = data.get("token", "")
        password = data.get("password", "")
        if not isinstance(token, str) or not token:
            raise ValueError("This reset link is invalid or expired. Request a new one.")
        if not isinstance(password, str) or len(password) < 8:
            raise ValueError("Password must be at least 8 characters.")
        payload = _reset_serializer().loads(token, max_age=_PASSWORD_RESET_MAX_AGE)
        user = db.session.get(User, payload.get("user_id"))
        if (
            not user
            or not isinstance(payload.get("password_version"), str)
            or not hmac.compare_digest(
                payload["password_version"], _password_version(user)
            )
        ):
            raise ValueError("This reset link is invalid or expired. Request a new one.")
        user.password_hash = generate_password_hash(password)
        db.session.commit()
        if current_user.is_authenticated and current_user.id == user.id:
            logout_user()
    except SignatureExpired:
        return jsonify(error="This reset link has expired. Request a new one."), 400
    except BadSignature:
        return jsonify(error="This reset link is invalid. Request a new one."), 400
    except ValueError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400

    return jsonify(message="Your password has been updated. You can now sign in.")


@auth_bp.post("/logout")
def logout():
    if current_user.is_authenticated:
        logout_user()
    return jsonify(message="You are signed out.")


@auth_bp.get("/me")
def me():
    if not current_user.is_authenticated:
        return jsonify(user=None)
    return jsonify(
        user={
            "id": current_user.id,
            "username": current_user.username,
            "email": current_user.email,
            "currency": current_user.currency,
            "theme": current_user.theme,
        }
    )
