"""Задачи для тестов пула воркеров (top-level — для pickle в процесс-воркер)."""
import os
import time


def task_crash() -> None:
    os._exit(1)  # как segfault/OOM-kill: процесс умирает без исключения


def task_sleep(seconds: float) -> str:
    time.sleep(seconds)
    return "slept"


def task_pid() -> int:
    return os.getpid()
