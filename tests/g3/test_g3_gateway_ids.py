"""Gate G3: Pinecone/Deepgram gateway discovery via URL overrides and Sprites connection ids."""

import json
from types import SimpleNamespace

import pytest

from cancelby_core.connectors import gateway

PINE = "http://sprite.internal/v1/gateway/pinecone/example-conn"
LISTING = {"connections": [{"provider": "pinecone", "id": "c3", "gateway_base_url": PINE},
                           {"provider": "deepgram", "id": "c4", "gateway_base_url": "http://sprite.internal/dg/"}]}


def _runner(argv, **_kw):
    return SimpleNamespace(returncode=0, stdout=json.dumps(LISTING).encode())


def _never(argv, **_kw):
    raise AssertionError("connectors list must not run when an override or connection id is set")


@pytest.mark.parametrize("provider", ["pinecone", "deepgram"])
def test_url_overrides_win_for_new_providers(provider):
    upper = provider.upper()
    for name in (f"CANCELBY_{upper}_GATEWAY_URL", f"CANCELBY_{upper}_CONNECTOR_URL"):
        env = {name: "http://override.test/x/", f"{upper}_CONNECTION_ID": "example-id"}
        assert gateway.discover(provider, env=env, runner=_never) == "http://override.test/x"


@pytest.mark.parametrize("provider", ["pinecone", "deepgram"])
def test_connection_id_uses_default_sprites_gateway(provider):
    env = {f"{provider.upper()}_CONNECTION_ID": " example-id "}
    expected = f"https://api.sprites.dev/v1/gateway/{provider}/example-id"
    assert gateway.discover(provider, env=env, runner=_never) == expected


def test_connection_id_honours_custom_gateway_and_strips_slash():
    env = {"DEEPGRAM_CONNECTION_ID": "example-id", "SPRITES_GATEWAY_URL": "http://gw.test/ "}
    assert gateway.discover("deepgram", env=env, runner=_never) == "http://gw.test/v1/gateway/deepgram/example-id"
    env["SPRITES_GATEWAY_URL"] = "   "
    assert gateway.discover("deepgram", env=env, runner=_never).startswith("https://api.sprites.dev/")


def test_connection_ids_only_apply_to_their_provider():
    env = {"PINECONE_CONNECTION_ID": "example-id", "CANCELBY_GATEWAY_DISCOVERY": "off"}
    assert gateway.discover("deepgram", env=env, runner=_never) is None
    assert gateway.discover("box", env=env, runner=_never) is None


def test_list_discovery_still_works_for_new_providers():
    assert gateway.discover("pinecone", env={}, runner=_runner) == PINE
    assert gateway.discover("deepgram", env={}, runner=_runner) == "http://sprite.internal/dg"
    assert gateway.discover("pinecone", env={"PINECONE_CONNECTION_ID": ""}, runner=_runner) == PINE
