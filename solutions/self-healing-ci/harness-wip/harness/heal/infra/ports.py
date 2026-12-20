"""Pool of (service, fleet) port pairs with a bind check.

OWNER: dev-infra. Public signatures below are frozen for wave 1; implement the
bodies (and add private helpers freely). Signature changes go through the lead.

Leases are tracked process-wide (not per PortPool instance), so two pools over
overlapping ranges in the same process never hand out the same port. A pair is
only leased when both ports pass a bind test on 127.0.0.1 and 0.0.0.0, so ports
held by other processes are skipped. When every pair is leased by this process,
`lease()` waits for a release; when no pair is usable for any other reason it
raises `HealError` instead of waiting forever.
"""

from __future__ import annotations

import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from heal.contracts.models import PortPair
from heal.core.errors import HealError

_BIND_HOSTS: tuple[str, ...] = ("127.0.0.1", "0.0.0.0")
_cond = threading.Condition()
_leased: set[int] = set()  # guarded by _cond


def port_free(port: int) -> bool:
    """True when `port` can be bound on every address the service/fleet may use."""
    for host in _BIND_HOSTS:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
            except OSError:
                return False
    return True


class PortPool:
    """Pairs (service_base + i, fleet_base + i), i < size; thread-safe leases."""

    # Seconds to wait for a release when every pair is leased in-process.
    wait_timeout_s: float = 600.0

    def __init__(self, service_base: int, fleet_base: int, size: int) -> None:
        self.service_base, self.fleet_base, self.size = service_base, fleet_base, size

    def _pairs(self) -> list[PortPair]:
        return [PortPair(service=self.service_base + i, fleet=self.fleet_base + i) for i in range(self.size)]

    def _try_acquire(self) -> tuple[PortPair | None, bool]:
        """(pair, any_pair_busy_in_process). Caller holds _cond."""
        busy = False
        for pair in self._pairs():
            if pair.service in _leased or pair.fleet in _leased:
                busy = True
                continue
            if pair.service == pair.fleet:
                continue
            if port_free(pair.service) and port_free(pair.fleet):
                _leased.update((pair.service, pair.fleet))
                return pair, busy
        return None, busy

    @contextmanager
    def lease(self) -> Iterator[PortPair]:
        """Yield a free pair (both ports pass a bind test); release on exit."""
        with _cond:
            pair, busy = self._try_acquire()
            while pair is None:
                if not busy:
                    raise HealError(
                        f"no free port pair in service {self.service_base}+{self.size} / "
                        f"fleet {self.fleet_base}+{self.size}"
                    )
                if not _cond.wait(timeout=self.wait_timeout_s):
                    raise HealError("timed out waiting for a free port pair")
                pair, busy = self._try_acquire()
        try:
            yield pair
        finally:
            with _cond:
                _leased.difference_update((pair.service, pair.fleet))
                _cond.notify_all()
