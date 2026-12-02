import threading

import pytest

from app.ratelimit import AuthLimits, RateLimiter


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_limiter_allows_up_to_limit_then_retry_after():
    clock = FakeClock()
    rl = RateLimiter(3, 60, clock)
    assert [rl.hit("k") for _ in range(3)] == [None, None, None]
    clock.t += 10
    assert rl.hit("k") == 50  # до выхода первой попытки из окна
    assert rl.hit("other") is None
    clock.t += 50
    assert rl.hit("k") is None


def test_limiter_drops_empty_keys():
    clock = FakeClock()
    rl = RateLimiter(1, 60, clock)
    for i in range(100):
        rl.hit(f"k{i}")
    clock.t += 61
    rl.sweep()
    assert len(rl._hits) == 0


@pytest.fixture
def clock(app):
    c = FakeClock()
    app.state.auth_limits = AuthLimits(clock=c)
    return c


def _login(client, email, password="wrong-password", ip=None):
    headers = {"X-Real-IP": ip} if ip else {}
    return client.post("/auth/login", json={"email": email, "password": password}, headers=headers)


def test_login_limited_per_email(client, clock, login_as):
    login_as("user", "victim@test.uz")
    for i in range(10):
        assert _login(client, "Victim@test.uz ", ip=f"10.0.0.{i}").status_code == 401
    r = _login(client, "victim@test.uz", "secret123", ip="10.0.1.1")
    assert r.status_code == 429 and r.json() == {"detail": {"code": "rate_limited"}}
    assert 0 < int(r.headers["Retry-After"]) <= 900
    clock.t += 901
    assert _login(client, "victim@test.uz", "secret123", ip="10.0.1.1").status_code == 204


def test_login_limited_per_ip_from_x_real_ip(client, clock):
    for i in range(30):
        assert _login(client, f"u{i}@test.uz", ip="1.2.3.4").status_code == 401
    assert _login(client, "u99@test.uz", ip="1.2.3.4").status_code == 429
    assert _login(client, "u99@test.uz", ip="5.6.7.8").status_code == 401


def test_login_ip_falls_back_to_peer(client, clock):
    for i in range(30):
        _login(client, f"u{i}@test.uz")
    assert _login(client, "u99@test.uz").status_code == 429


def test_invites_limited_per_ip(client, clock):
    for _ in range(20):
        assert client.get("/invites/nope", headers={"X-Real-IP": "9.9.9.9"}).status_code == 200
    for _ in range(10):
        r = client.post(
            "/invites/nope/accept",
            json={"email": "a@b.uz", "password": "password1"},
            headers={"X-Real-IP": "9.9.9.9"},
        )
        assert r.status_code == 410
    r = client.get("/invites/nope", headers={"X-Real-IP": "9.9.9.9"})
    assert r.status_code == 429 and "Retry-After" in r.headers
    assert client.get("/invites/nope", headers={"X-Real-IP": "8.8.8.8"}).status_code == 200


def test_argon2_concurrency_capped(monkeypatch):
    from app import auth

    active = 0
    peak = 0
    lock = threading.Lock()
    gate = threading.Event()

    class SlowHasher:
        def verify(self, h, p):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            gate.wait(0.2)
            with lock:
                active -= 1
            return True

    monkeypatch.setattr(auth, "_hasher", SlowHasher())
    threads = [threading.Thread(target=auth.verify_password, args=("p", "h")) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak == auth.ARGON2_CONCURRENCY == 4
