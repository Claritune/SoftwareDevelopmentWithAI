"""Run the URL monitor like production and capture its log.

What it does:
  1. Starts the simulated fleet (scripts/fake_fleet.py) on --fleet-port.
  2. Starts the service (the C++ binary, build/url-monitor) with the production seed file
     (data/monitors.seed.json), a fresh database and a log file in --out-dir.
  3. Sends API client traffic for --duration seconds: dashboards polling status,
     operators browsing history, automation creating, retagging, disabling and
     deleting monitors, and some malformed requests.
  4. Restarts the service once at --restart-at seconds, as a deploy would.
  5. Stops everything gracefully and prints a short summary.

Outputs in --out-dir:
  service.log          the service's application log (the thing to analyse)
  service-console.txt  stdout/stderr of the service processes
  fleet-console.txt    stdout/stderr of the simulated fleet
  url_monitor.db       the SQLite database at the end of the run

The service binary must be built first (cmake --build build, see README.md).

Usage:
    uv run python scripts/generate_load.py                # 180 s run
    uv run python scripts/generate_load.py --duration 600 --rps 30
"""

import argparse
import asyncio
import collections
import os
import random
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
SEED_FILE = ROOT / "data" / "monitors.seed.json"
SERVICE_BINARY = ROOT / "build" / "url-monitor"

RETAG_CHOICES = [
    ["prod", "tier-1"],
    ["prod", "on-call:team-a"],
    ["prod", "slo-99.9"],
    ["prod"],
    ["staging"],
]


def wait_http(url: str, timeout_s: float, proc: subprocess.Popen | None) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            if httpx.get(url, timeout=1.0).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    return False


def start_service(args: argparse.Namespace, out_dir: Path, console) -> subprocess.Popen:
    env = dict(os.environ)
    env.update(
        {
            "DATABASE_PATH": str(out_dir / "url_monitor.db"),
            "LOG_FILE": str(out_dir / "service.log"),
            "LOG_LEVEL": args.log_level,
            "SEED_FILE": str(args.seed_file),
            "COORDINATOR_TICK_SECONDS": "1",
            "HOST": "127.0.0.1",
            "PORT": str(args.service_port),
        }
    )
    return subprocess.Popen(
        [str(args.service_binary)],
        cwd=ROOT,
        env=env,
        stdout=console,
        stderr=subprocess.STDOUT,
    )


def stop_process(proc: subprocess.Popen, timeout_s: float) -> int | None:
    if proc.poll() is not None:
        return proc.returncode
    proc.send_signal(signal.SIGINT)
    try:
        return proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        return proc.wait()


class Traffic:
    def __init__(self, base_url: str, fleet_url: str, rng: random.Random):
        self.base_url = base_url
        self.fleet_url = fleet_url
        self.rng = rng
        self.counter = 0
        self.canaries: list[int] = []
        self.known_ids: list[int] = list(range(1, 61))
        self.results: collections.Counter[str] = collections.Counter()

    async def one(self, client: httpx.AsyncClient) -> None:
        self.counter += 1
        rid = f"lg-{self.counter:06d}"
        action = self.rng.choices(
            [
                "summary",
                "list",
                "get",
                "checks",
                "transitions",
                "probe",
                "retag",
                "rename",
                "disable",
                "create",
                "create_invalid",
                "create_duplicate",
                "delete",
            ],
            weights=[20, 18, 14, 14, 7, 8, 2, 2, 2, 3, 2, 1, 2],
        )[0]
        method, path, body = self.build(action)
        try:
            resp = await client.request(
                method, path, json=body, headers={"x-request-id": rid}, timeout=10.0
            )
            self.results[f"{action}:{resp.status_code}"] += 1
            if action == "create" and resp.status_code == 201:
                self.canaries.append(resp.json()["id"])
        except httpx.HTTPError as exc:
            self.results[f"{action}:{type(exc).__name__}"] += 1

    def build(self, action: str) -> tuple[str, str, dict | None]:
        rng = self.rng
        some_id = rng.choice(self.known_ids + [rng.randint(61, 120)])
        if action == "summary":
            return "GET", "/api/v1/status/summary", None
        if action == "list":
            limit = rng.choice([10, 20, 25, 50, 100])
            offset = rng.choice([0, 0, 0, 10, 20, 40])
            return "GET", f"/api/v1/monitors?limit={limit}&offset={offset}", None
        if action == "get":
            return "GET", f"/api/v1/monitors/{some_id}", None
        if action == "checks":
            return "GET", f"/api/v1/monitors/{some_id}/checks?limit={rng.choice([10, 20, 50])}", None
        if action == "transitions":
            return "GET", f"/api/v1/monitors/{some_id}/transitions", None
        if action == "probe":
            return "GET", rng.choice(["/health", "/ready"]), None
        if action == "retag":
            return "PATCH", f"/api/v1/monitors/{some_id}", {"tags": rng.choice(RETAG_CHOICES)}
        if action == "rename" and self.canaries:
            canary = rng.choice(self.canaries)
            return "PATCH", f"/api/v1/monitors/{canary}", {"display_name": f"Canary #{canary}"}
        if action == "rename":
            return "GET", f"/api/v1/monitors/{some_id}", None
        if action == "disable" and self.canaries:
            return "PATCH", f"/api/v1/monitors/{rng.choice(self.canaries)}", {"enabled": False}
        if action == "disable":
            return "GET", f"/api/v1/monitors/{some_id}", None
        if action == "create":
            n = rng.randint(1000, 9999)
            return (
                "POST",
                "/api/v1/monitors",
                {
                    "url": f"{self.fleet_url}/canary-{n}/health",
                    "display_name": f"Canary {n}",
                    "tags": ["canary"],
                    "check_interval_seconds": 10,
                    "timeout_seconds": 2,
                },
            )
        if action == "create_invalid":
            return "POST", "/api/v1/monitors", rng.choice(
                [
                    {"url": "not-a-url"},
                    {"display_name": "missing url"},
                    {"url": f"{self.fleet_url}/x/health", "tags": "prod"},
                    {"url": f"{self.fleet_url}/x/health", "check_interval_seconds": "often"},
                ]
            )
        if action == "create_duplicate":
            return "POST", "/api/v1/monitors", {"url": f"{self.fleet_url}/payments-api/health"}
        # delete: prefer our own canaries, sometimes a non-existent id
        if self.canaries and rng.random() < 0.8:
            return "DELETE", f"/api/v1/monitors/{self.canaries.pop(0)}", None
        return "DELETE", f"/api/v1/monitors/{rng.randint(500, 900)}", None

    async def run(self, seconds: float, rps: float) -> None:
        deadline = time.monotonic() + seconds
        async with httpx.AsyncClient(base_url=self.base_url) as client:
            while time.monotonic() < deadline:
                tick = time.monotonic()
                n = max(1, int(rps))
                await asyncio.gather(*(self.one(client) for _ in range(n)))
                await asyncio.sleep(max(0.0, 1.0 - (time.monotonic() - tick)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--duration", type=float, default=180.0, help="seconds of traffic")
    parser.add_argument("--restart-at", type=float, default=None, help="default: duration / 2")
    parser.add_argument("--rps", type=float, default=15.0, help="API requests per second")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "ci-artifacts")
    parser.add_argument("--seed-file", type=Path, default=SEED_FILE)
    parser.add_argument("--service-binary", type=Path, default=SERVICE_BINARY)
    parser.add_argument("--service-port", type=int, default=8000)
    parser.add_argument("--fleet-port", type=int, default=8900)
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    args.service_binary = args.service_binary.resolve()
    if not args.service_binary.is_file():
        print(f"service binary not found: {args.service_binary} (build it first)", file=sys.stderr)
        return 2

    out_dir: Path = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in ("service.log", "url_monitor.db"):
        (out_dir / name).unlink(missing_ok=True)

    restart_at = args.restart_at if args.restart_at is not None else args.duration / 2
    fleet_url = f"http://127.0.0.1:{args.fleet_port}"
    service_url = f"http://127.0.0.1:{args.service_port}"
    rng = random.Random(args.seed)
    exit_codes: list[int | None] = []
    traffic = Traffic(service_url, fleet_url, rng)

    with (
        open(out_dir / "fleet-console.txt", "w") as fleet_console,
        open(out_dir / "service-console.txt", "w") as service_console,
    ):
        fleet = subprocess.Popen(
            [sys.executable, str(ROOT / "scripts" / "fake_fleet.py"),
             "--port", str(args.fleet_port), "--seed", str(args.seed)],
            cwd=ROOT,
            stdout=fleet_console,
            stderr=subprocess.STDOUT,
        )
        try:
            if not wait_http(f"{fleet_url}/__fleet/health", 15, fleet):
                print("fleet failed to start, see fleet-console.txt", file=sys.stderr)
                return 2
            print(f"fleet up on {fleet_url}")

            segments = [restart_at, args.duration - restart_at]
            for i, seconds in enumerate(segments):
                if seconds <= 0:
                    continue
                service = start_service(args, out_dir, service_console)
                if not wait_http(f"{service_url}/ready", 30, service):
                    code = stop_process(service, 10)
                    exit_codes.append(code)
                    print(f"service failed to become ready (exit={code}); see service.log "
                          "and service-console.txt", file=sys.stderr)
                    continue
                print(f"service up on {service_url} (run {i + 1}/{len(segments)}), "
                      f"sending ~{args.rps:g} rps for {seconds:g}s")
                asyncio.run(traffic.run(seconds, args.rps))
                exit_codes.append(stop_process(service, 15))
        finally:
            stop_process(fleet, 10)

    log_path = out_dir / "service.log"
    lines = log_path.read_text(encoding="utf-8").count("\n") if log_path.exists() else 0
    print(f"\nservice exit codes: {exit_codes}")
    print(f"log: {log_path} ({lines} lines)")
    by_status: collections.Counter[str] = collections.Counter()
    for key, count in traffic.results.items():
        by_status[key.split(":", 1)[1]] += count
    print("client-side responses:", dict(sorted(by_status.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
