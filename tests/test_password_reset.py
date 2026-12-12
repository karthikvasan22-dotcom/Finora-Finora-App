from urllib.parse import unquote

from werkzeug.security import check_password_hash

from app.models import User


class FakeSMTP:
    def __init__(self, _server, _port, **_kwargs):
        self.messages = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def login(self, _username, _password):
        return None

    def send_message(self, message):
        self.messages.append(message)


def register(client):
    response = client.post(
        "/api/auth/register",
        json={
            "username": "resetuser",
            "email": "reset@example.com",
            "password": "old-password-123",
        },
    )
    assert response.status_code == 201


def configure_mail(app):
    app.config.update(
        MAIL_SERVER="smtp.example.test",
        MAIL_PORT=587,
        MAIL_USERNAME="mailer",
        MAIL_PASSWORD="test-password",
        MAIL_USE_TLS=False,
        MAIL_USE_SSL=False,
        MAIL_DEFAULT_SENDER="Finora <no-reply@example.test>",
        PUBLIC_BASE_URL="https://finora.example.test",
    )


def test_password_reset_email_link_resets_password_once(client, app, monkeypatch):
    register(client)
    configure_mail(app)
    smtp = FakeSMTP("smtp.example.test", 587)
    monkeypatch.setattr("app.api.auth.smtplib.SMTP", lambda *args, **kwargs: smtp)

    requested = client.post(
        "/api/auth/password-reset", json={"email": "reset@example.com"}
    )

    assert requested.status_code == 200
    assert "If an account exists" in requested.get_json()["message"]
    assert len(smtp.messages) == 1
    email = smtp.messages[0]
    assert email["To"] == "reset@example.com"
    link = next(
        line for line in email.get_content().splitlines() if "#reset_token=" in line
    )
    token = unquote(link.split("#reset_token=", 1)[1])

    changed = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "password": "new-password-123"},
    )

    assert changed.status_code == 200
    user = User.query.filter_by(email="reset@example.com").one()
    assert check_password_hash(user.password_hash, "new-password-123")
    reused = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "password": "another-password-123"},
    )
    assert reused.status_code == 400

    client.post("/api/auth/logout")
    logged_in = client.post(
        "/api/auth/login",
        json={"identity": "reset@example.com", "password": "new-password-123"},
    )
    assert logged_in.status_code == 200


def test_password_reset_reports_missing_mail_configuration(client):
    response = client.post(
        "/api/auth/password-reset", json={"email": "unknown@example.com"}
    )

    assert response.status_code == 503
    assert "MAIL_SERVER" in response.get_json()["error"]


def test_password_reset_does_not_disclose_unknown_email(client, app, monkeypatch):
    configure_mail(app)
    smtp = FakeSMTP("smtp.example.test", 587)
    monkeypatch.setattr("app.api.auth.smtplib.SMTP", lambda *args, **kwargs: smtp)

    response = client.post(
        "/api/auth/password-reset", json={"email": "unknown@example.com"}
    )

    assert response.status_code == 200
    assert "If an account exists" in response.get_json()["message"]
    assert smtp.messages == []
