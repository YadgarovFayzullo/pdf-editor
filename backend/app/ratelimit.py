"""Ограничение частоты попыток входа и приглашений (в памяти процесса).

Бэкенд работает одним процессом uvicorn, поэтому счётчиков в памяти достаточно;
после перезапуска они обнуляются — это допустимо."""
import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request

WINDOW = 15 * 60
SWEEP_EVERY_KEYS = 10_000


class RateLimiter:
    """Скользящее окно: не больше limit попыток за window секунд на ключ."""

    def __init__(self, limit: int, window: float, clock: Callable[[], float] = time.monotonic):
        self.limit = limit
        self.window = window
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, q: deque[float], now: float) -> None:
        while q and q[0] <= now - self.window:
            q.popleft()

    def hit(self, key: str) -> int | None:
        """Засчитывает попытку. None — разрешено; число — через сколько секунд
        повторить (отклонённая попытка не засчитывается и окно не продлевает)."""
        with self._lock:
            now = self.clock()
            q = self._hits.setdefault(key, deque())
            self._prune(q, now)
            if len(q) >= self.limit:
                return max(1, math.ceil(q[0] + self.window - now))
            q.append(now)
            if len(self._hits) > SWEEP_EVERY_KEYS:
                self._sweep(now)
            return None

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def _sweep(self, now: float) -> None:
        for key in list(self._hits):
            q = self._hits[key]
            self._prune(q, now)
            if not q:
                del self._hits[key]

    def sweep(self) -> None:
        with self._lock:
            self._sweep(self.clock())


class AuthLimits:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.login_email = RateLimiter(10, WINDOW, clock)
        self.login_ip = RateLimiter(30, WINDOW, clock)
        self.invite_ip = RateLimiter(30, WINDOW, clock)


def client_ip(request: Request) -> str:
    """X-Real-IP ставит край Railway (прокси Next передаёт его дальше); бэкенд
    наружу не открыт, поэтому заголовку можно верить. Иначе — адрес соединения."""
    real = request.headers.get("x-real-ip", "").strip()
    if real:
        return real[:64]
    return request.client.host if request.client else "unknown"


def enforce(limiter: RateLimiter, key: str) -> None:
    retry = limiter.hit(key)
    if retry is not None:
        raise HTTPException(429, {"code": "rate_limited"}, headers={"Retry-After": str(retry)})


def get_auth_limits(request: Request) -> AuthLimits:
    return request.app.state.auth_limits


def limit_invites(request: Request) -> None:
    """Зависимость для ручек приглашения: свободный лимит по IP."""
    enforce(get_auth_limits(request).invite_ip, client_ip(request))
