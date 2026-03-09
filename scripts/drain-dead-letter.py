from __future__ import annotations

import json
import os
import urllib.request


def main() -> None:
    api_key = os.environ.get("API_KEY", "local-task-key")
    base_url = os.environ.get("BASE_URL", "http://localhost:8095")
    request = urllib.request.Request(
        f"{base_url}/dead-letter",
        headers={"X-API-Key": api_key},
    )
    with urllib.request.urlopen(request, timeout=3) as response:
        payload = json.loads(response.read())
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
