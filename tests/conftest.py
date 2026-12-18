import pytest

from .testlab import PASSWORD, build


@pytest.fixture
def lab(db):
    build()


@pytest.fixture
def as_role(client, lab):
    def login(username):
        client.logout()
        assert client.login(username=username, password=PASSWORD)
        return client
    return login
