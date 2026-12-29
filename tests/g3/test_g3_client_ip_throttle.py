"""Gate G3 (CB-11): proxy-aware client IP (Fly-Client-IP, X-Forwarded-For) and a pruned, bounded login throttle."""

from types import SimpleNamespace

from cancelby_core.web import auth
from cancelby_core.web.auth import FAILURE_WINDOW, MAX_FAILURES, Sessions
from cancelby_core.web.client_ip import client_ip, parse_trusted

TRUSTED = parse_trusted("10.0.0.0/8")


def _req(peer, **headers):
    return SimpleNamespace(client=SimpleNamespace(host=peer),
                           headers={k.replace("_", "-").lower(): v for k, v in headers.items()})


def test_fly_client_ip_is_used_only_from_a_trusted_peer():
    assert client_ip(_req("10.1.2.3", Fly_Client_IP="203.0.113.9"), TRUSTED) == "203.0.113.9"
    assert client_ip(_req("198.51.100.7", Fly_Client_IP="203.0.113.9"), TRUSTED) == "198.51.100.7"
    assert client_ip(_req("198.51.100.7", Fly_Client_IP="203.0.113.9")) == "198.51.100.7"


def test_fly_client_ip_wins_over_forwarded_chain_and_bad_values_fall_back():
    req = _req("10.1.2.3", Fly_Client_IP="203.0.113.9", X_Forwarded_For="6.6.6.6, 1.2.3.4")
    assert client_ip(req, TRUSTED) == "203.0.113.9"
    bad = _req("10.1.2.3", Fly_Client_IP="not-an-ip", X_Forwarded_For="6.6.6.6, 1.2.3.4, 10.9.9.9")
    assert client_ip(bad, TRUSTED) == "1.2.3.4"
    assert client_ip(_req("10.1.2.3", Fly_Client_IP=""), TRUSTED) == "10.1.2.3"


def test_spoofed_forwarded_chain_from_untrusted_peer_is_ignored():
    req = _req("198.51.100.7", X_Forwarded_For="1.2.3.4")
    assert client_ip(req, TRUSTED) == "198.51.100.7"
    assert client_ip(_req("10.1.2.3", X_Forwarded_For="1.2.3.4, 10.9.9.9"), TRUSTED) == "1.2.3.4"


def test_two_clients_behind_one_trusted_proxy_are_throttled_separately():
    sessions = Sessions(ops=None, ttl_seconds=60)
    first = client_ip(_req("10.1.2.3", Fly_Client_IP="203.0.113.9"), TRUSTED)
    second = client_ip(_req("10.1.2.3", Fly_Client_IP="198.51.100.7"), TRUSTED)
    for _ in range(MAX_FAILURES):
        sessions.fail(first)
    assert sessions.throttled(first) and not sessions.throttled(second)
    assert "10.1.2.3" not in sessions.failures


def test_prune_drops_expired_ips_and_history_is_capped(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    sessions = Sessions(ops=None, ttl_seconds=60)
    sessions.fail("203.0.113.9")
    now[0] += FAILURE_WINDOW + 1
    for _ in range(MAX_FAILURES * 5):
        sessions.fail("198.51.100.7")
    assert sessions.prune() == 1 and "203.0.113.9" not in sessions.failures
    assert len(sessions.failures["198.51.100.7"]) == auth.MAX_FAILURES_KEPT


def test_tracked_ip_table_is_bounded(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(auth, "MAX_TRACKED_IPS", 5)
    sessions = Sessions(ops=None, ttl_seconds=60)
    for n in range(5):
        sessions.fail(f"192.0.2.{n}")
    now[0] += FAILURE_WINDOW + 1
    sessions.fail("203.0.113.9")
    assert list(sessions.failures) == ["203.0.113.9"]
    for n in range(20):
        sessions.fail(f"198.51.100.{n}")
    assert len(sessions.failures) <= 5
