import pytest
from django.core.management import call_command


@pytest.fixture
def lab(db, monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", "test-pass-123")
    call_command("seed_demo")


@pytest.fixture
def as_role(client, lab):
    def login(username):
        client.logout()
        assert client.login(username=username, password="test-pass-123")
        return client
    return login
