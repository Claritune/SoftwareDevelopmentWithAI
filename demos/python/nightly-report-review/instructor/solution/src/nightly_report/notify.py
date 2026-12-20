"""Post the summary to the team channel."""

import json
import os
import urllib.request

WEBHOOK_ENV = "NIGHTLY_WEBHOOK_URL"


def post(summary: str, dry_run: bool = False) -> bool:
    url = os.environ.get(WEBHOOK_ENV)
    if not url:
        print(f"{WEBHOOK_ENV} is not set, summary not posted")
        return False
    if dry_run:
        print(f"Would post {len(summary)} characters to the webhook")
        return True
    request = urllib.request.Request(
        url, data=json.dumps({"text": summary}).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return 200 <= response.status < 300
