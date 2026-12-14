"""Exercise the built judge demo without installing application dependencies."""

import json
import os
import re
from urllib.request import Request, urlopen

base = "http://127.0.0.1:" + os.getenv("IRL_PORT", "8088")


def fetch(path, token=None, payload=None):
    request = Request(base + path)
    if token:
        request.add_header("Authorization", "Bearer " + token)
    if payload is not None:
        request.add_header("Content-Type", "application/json")
        request.data = json.dumps(payload).encode()
    with urlopen(request, timeout=15) as response:
        return response.read()


index = fetch("/")
assert json.loads(fetch("/api/ready"))["status"] == "ready"
assert fetch("/admin/profile") == index
script = re.search(rb'src="(/assets/[^"]+\.js)"', index)
assert script and b"<html" not in fetch(script[1].decode())[:100]
assert json.loads(fetch("/api/auth/options"))["email_verification"] is False
for role in ("customer", "admin"):
    credentials = {"email": role + "@example.com", "password": "Demo1234!"}
    token = json.loads(fetch("/api/auth/login", payload=credentials))["access_token"]
    user = json.loads(fetch("/api/auth/me", token))
    assert user["is_admin"] == (role == "admin")
    events = json.loads(fetch("/api/events?page=1", token))["items"]
    assert any(event["seats_available"] > 0 for event in events)
print("Demo UI, deep links, both logins and bookable events passed.")
