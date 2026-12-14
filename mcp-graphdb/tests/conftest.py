import pytest

from mcp_graphdb.config import Settings
from mcp_graphdb.config_client import ConfigClient
from mcp_graphdb.graphdb import GraphDBClient
from mcp_graphdb.tools import KGTools

from .fakes import TOKEN, FakeGraphDB, backend_transport, config


@pytest.fixture
def settings():
    return Settings(_env_file=None, mcp_token=TOKEN, backend_internal_url="http://backend.test")


@pytest.fixture
def backend_state():
    return {"config": config(), "calls": 0}


@pytest.fixture
def fake_graphdb():
    return FakeGraphDB()


@pytest.fixture
def tools(settings, backend_state, fake_graphdb):
    cc = ConfigClient(settings.backend_internal_url, TOKEN, 30, transport=backend_transport(backend_state))
    return KGTools(settings, cc, GraphDBClient(settings.query_timeout_seconds, transport=fake_graphdb.transport()))
