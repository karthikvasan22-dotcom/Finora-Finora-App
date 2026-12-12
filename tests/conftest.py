import pytest

from app import create_app
from app.extensions import db


@pytest.fixture
def app():
    from config import TestingConfig

    application = create_app(TestingConfig)
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()
