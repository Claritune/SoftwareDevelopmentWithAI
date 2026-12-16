"""Simulated production fleet: the backend services that the URL monitor watches.

Every monitored URL in ``data/monitors.seed.json`` that points at
``http://127.0.0.1:8900/<service>/...`` is answered by this process. Each service
has a behaviour profile (healthy, degraded, flapping, slow, hard down, scheduled
outage, redirecting, wrong path) so that a monitoring run produces the mix of
signals a real production system would.

Behaviour is driven by a seeded RNG per service and by the time elapsed since the
fleet started, so two runs with the same seed and timing produce similar traffic.

Usage:
    python scripts/fake_fleet.py --port 8900 --seed 42
"""

import argparse
import asyncio
import random
import time
from dataclasses import dataclass, field

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, RedirectResponse, Response


@dataclass
class Profile:
    kind: str
    # degraded / slow_sometimes: probability of the bad outcome per request
    p: float = 0.0
    # status code for failures (degraded, down, outage, flapping)
    code: int = 503
    # latency range in seconds for slow responses
    latency: tuple[float, float] = (0.0, 0.0)
    # flapping half-period / outage window, in seconds since fleet start
    period: float = 0.0
    window: tuple[float, float] = (0.0, 0.0)
    # redirect target (relative to the fleet root)
    location: str = ""
    healthy_paths: tuple[str, ...] = field(default_factory=tuple)


def healthy() -> Profile:
    return Profile("healthy")


PROFILES: dict[str, Profile] = {
    "payments-api": healthy(),
    "payments-webhooks": Profile("degraded", p=0.08, code=500),
    "checkout-web": healthy(),
    "checkout-api": Profile("outage", window=(90.0, 150.0), code=503),
    "cart-service": healthy(),
    "auth-service": healthy(),
    "auth-jwks": healthy(),
    "user-profile": Profile("slow", latency=(2.5, 4.0)),
    "search-api": Profile("flapping", period=45.0, code=503),
    "search-indexer": Profile("down", code=503),
    "inventory-api": healthy(),
    "pricing-engine": healthy(),
    "recommendations": Profile("slow_sometimes", p=0.35, latency=(0.8, 1.6)),
    "notifications-email": healthy(),
    "notifications-sms": Profile("degraded", p=0.2, code=502),
    "notifications-push": healthy(),
    "cdn-assets": healthy(),
    "image-resizer": Profile("slow_sometimes", p=0.15, latency=(2.2, 3.0)),
    "docs-portal": Profile("redirect", code=301, location="/docs-portal/en/"),
    "status-page": Profile("redirect", code=302, location="/status-page/current"),
    # The service moved its health check to /healthz; /health returns 404.
    "legacy-billing": Profile("wrong_path", healthy_paths=("/healthz",)),
    "reporting-api": healthy(),
    "analytics-collector": healthy(),
    "feature-flags": healthy(),
    "config-service": healthy(),
    "admin-console": healthy(),
    "order-history": healthy(),
    "shipping-rates": Profile("degraded", p=0.05, code=504),
    "tax-calculator": healthy(),
    "fraud-check": Profile("slow_sometimes", p=0.25, latency=(2.1, 2.8)),
    "loyalty-points": healthy(),
    "gift-cards": Profile("down", code=410),
    "support-chat": healthy(),
    "partner-gateway": Profile("redirect", code=307, location="/partner-gateway/v2/health"),
    "warehouse-api": healthy(),
    "returns-service": healthy(),
    "session-store": healthy(),
    "media-upload": healthy(),
    "catalog-api": healthy(),
    "reviews-service": healthy(),
    "coupon-service": Profile("outage", window=(200.0, 230.0), code=500),
    "currency-rates": healthy(),
    "email-tracking": healthy(),
    "geo-ip": Profile("slow_sometimes", p=0.1, latency=(2.1, 2.5)),
    "subscription-billing": healthy(),
    "invoice-renderer": Profile("flapping", period=60.0, code=500),
    "data-export": healthy(),
    "audit-log": healthy(),
    "rate-limiter": healthy(),
    "webhooks-out": Profile("degraded", p=0.1, code=500),
    "marketing-site": Profile("redirect", code=308, location="/marketing-site/home"),
    "canary-eu": healthy(),
}

# Load-generator canaries (POSTed at runtime) are named canary-<n>; treat as healthy.
CANARY_PREFIX = "canary-"


def build_app(seed: int) -> FastAPI:
    app = FastAPI(title="Simulated fleet", docs_url=None, redoc_url=None)
    started = time.monotonic()
    rngs: dict[str, random.Random] = {}

    def rng_for(service: str) -> random.Random:
        if service not in rngs:
            rngs[service] = random.Random(f"{seed}:{service}")
        return rngs[service]

    @app.get("/__fleet/health")
    async def fleet_health() -> dict[str, object]:
        return {"status": "ok", "uptime_s": round(time.monotonic() - started, 1)}

    @app.api_route("/{service}/{rest:path}", methods=["GET", "HEAD"])
    async def serve(service: str, rest: str, request: Request) -> Response:
        path = "/" + rest
        if service in PROFILES:
            profile = PROFILES[service]
        elif service.startswith(CANARY_PREFIX):
            profile = healthy()
        else:
            return PlainTextResponse(f"unknown service {service}", status_code=404)

        rng = rng_for(service)
        elapsed = time.monotonic() - started
        base_latency = rng.uniform(0.004, 0.060)

        if profile.kind == "redirect" and not request.url.path.startswith(profile.location):
            await asyncio.sleep(base_latency)
            return RedirectResponse(profile.location, status_code=profile.code)

        if profile.kind == "wrong_path" and path not in profile.healthy_paths:
            await asyncio.sleep(base_latency)
            return PlainTextResponse("not found", status_code=404)

        if profile.kind == "slow":
            await asyncio.sleep(rng.uniform(*profile.latency))
        elif profile.kind == "slow_sometimes" and rng.random() < profile.p:
            await asyncio.sleep(rng.uniform(*profile.latency))
        else:
            await asyncio.sleep(base_latency)

        failing = (
            profile.kind == "down"
            or (profile.kind == "degraded" and rng.random() < profile.p)
            or (profile.kind == "flapping" and int(elapsed // profile.period) % 2 == 1)
            or (profile.kind == "outage" and profile.window[0] <= elapsed < profile.window[1])
        )
        if failing:
            return PlainTextResponse(f"{service} unavailable", status_code=profile.code)
        return PlainTextResponse(f"{service} ok")

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8900)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    uvicorn.run(
        build_app(args.seed), host=args.host, port=args.port, log_level="warning", access_log=False
    )


if __name__ == "__main__":
    main()
