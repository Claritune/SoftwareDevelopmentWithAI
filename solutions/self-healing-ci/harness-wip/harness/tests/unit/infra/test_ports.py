from __future__ import annotations

import socket
import threading
import time

import pytest

from heal.core.errors import HealError
from heal.infra.ports import PortPool, port_free

# dev-infra test range: 20000-20999
SVC_BASE, FLEET_BASE = 20100, 20600


def test_lease_yields_bindable_pair_and_releases() -> None:
    pool = PortPool(SVC_BASE, FLEET_BASE, 4)
    with pool.lease() as pair:
        assert SVC_BASE <= pair.service < SVC_BASE + 4
        assert pair.fleet - FLEET_BASE == pair.service - SVC_BASE
        first = pair
    with pool.lease() as again:
        assert again == first  # released and reused (lowest free index)


def test_nested_leases_differ() -> None:
    pool = PortPool(SVC_BASE + 10, FLEET_BASE + 10, 4)
    with pool.lease() as a, pool.lease() as b:
        assert {a.service, a.fleet}.isdisjoint({b.service, b.fleet})


def test_concurrent_leases_never_collide() -> None:
    pool = PortPool(SVC_BASE + 20, FLEET_BASE + 20, 3)
    held: set[int] = set()
    lock = threading.Lock()
    errors: list[str] = []

    def worker() -> None:
        for _ in range(5):
            with pool.lease() as p:
                with lock:
                    if p.service in held or p.fleet in held:
                        errors.append(f"collision on {p}")
                    held.update((p.service, p.fleet))
                time.sleep(0.005)
                with lock:
                    held.difference_update((p.service, p.fleet))

    threads = [threading.Thread(target=worker) for _ in range(8)]  # more threads than pairs
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not errors
    assert all(not t.is_alive() for t in threads)


def test_separate_pool_instances_share_leases() -> None:
    a, b = PortPool(SVC_BASE + 30, FLEET_BASE + 30, 2), PortPool(SVC_BASE + 30, FLEET_BASE + 30, 2)
    with a.lease() as p1, b.lease() as p2:
        assert p1 != p2


def test_occupied_port_is_skipped() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", SVC_BASE + 40))
        sock.listen(1)
        assert not port_free(SVC_BASE + 40)
        pool = PortPool(SVC_BASE + 40, FLEET_BASE + 40, 3)
        with pool.lease() as pair:
            assert pair.service == SVC_BASE + 41


def test_occupied_fleet_port_is_skipped() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("0.0.0.0", FLEET_BASE + 50))
        sock.listen(1)
        with PortPool(SVC_BASE + 50, FLEET_BASE + 50, 2).lease() as pair:
            assert pair.fleet == FLEET_BASE + 51


def test_no_usable_pair_raises() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", SVC_BASE + 60))
        sock.listen(1)
        with pytest.raises(HealError):
            with PortPool(SVC_BASE + 60, FLEET_BASE + 60, 1).lease():
                pass
