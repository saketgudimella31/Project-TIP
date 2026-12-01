import json
import os
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


def main() -> int:
    prefix = os.environ.get("API_V1_PREFIX", "/api/v1")
    if not prefix.startswith("/") or any(character in prefix for character in ("?", "#", " ")):
        return 1
    try:
        # Loopback probes must not be routed through an enterprise HTTP proxy.
        opener = build_opener(ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:8000{prefix}/health/live", timeout=3) as response:
            payload = json.load(response)
            return 0 if response.status == 200 and payload["data"]["status"] == "UP" else 1
    except (URLError, TimeoutError, ValueError, KeyError, TypeError):
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
