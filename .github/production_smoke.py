"""Read-only checks for the public production domains after each deployment."""

import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.request import urlopen

API = "https://incubyte-backend-seven.vercel.app"
WEB = "https://incubyteassessmentkata.netlify.app"


def fetch(url):
    with urlopen(url, timeout=15) as response:
        return response.read()


def check(target):
    if target == "api":
        if json.loads(fetch(API + "/health")).get("status") != "healthy":
            raise ValueError("API health check failed")
        origin = API
    elif target == "web":
        dist = Path(os.environ["RUNNER_TEMP"]) / "web"
        entry = re.search(rb'src="(/assets/[^"]+\.js)"', (dist / "index.html").read_bytes())
        if not entry or entry[1] not in fetch(WEB + "/"):
            raise ValueError("Live page does not reference the CI bundle")
        path = entry[1].decode()
        if fetch(WEB + path) != (dist / path.lstrip("/")).read_bytes():
            raise ValueError("Live JavaScript differs from CI")
        origin = WEB
    else:
        raise ValueError("Expected api or web")

    ready = json.loads(fetch(origin + "/api/ready"))
    if ready != {"status": "ready", "release": os.environ["GITHUB_SHA"]}:
        raise ValueError("Expected API release is not ready")


if __name__ == "__main__":
    for attempt in range(6):
        try:
            check(sys.argv[1])
            print("Production checks passed for", sys.argv[1])
            break
        except (OSError, ValueError) as error:
            if attempt == 5:
                raise
            print(f"{error}. Retrying in 10 seconds.", flush=True)
            time.sleep(10)
