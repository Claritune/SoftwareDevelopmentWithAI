"""Post the summary to the team channel."""

import json
import subprocess

WEBHOOK_URL = "https://hooks.chat.example.com/services/T04LAB/B07NIGHTLY/x9KqP2vLmR8sT1wZ"


def post(summary, url=WEBHOOK_URL, dry_run=False):
    payload = json.dumps({"text": summary})
    cmd = f"curl -s -X POST -H 'Content-Type: application/json' -d '{payload}' {url}"
    if dry_run:
        print(cmd)
        return 0
    return subprocess.run(cmd, shell=True).returncode
