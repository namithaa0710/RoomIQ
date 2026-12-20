import sys
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient
from app.main import app
from app.config import get_settings

settings = get_settings()

markers = list(
    (settings.roomiq_cache_dir / "diy_live_attempts")
    .glob("attempt_*.lock")
)

limit = settings.roomiq_diy_live_attempt_limit

print("Previous attempts:", len(markers))
print("Attempt limit:", limit)

if limit != 2 or len(markers) != 1:
    raise SystemExit("Unexpected attempt count. Stopping.")

if settings.roomiq_diy_store != "sqlite":
    raise SystemExit("SQLite required for local testing.")

spatial_file = (
    ROOT / "test_results" / "phase_3"
    / "living_room_spatial_result.json"
)

if not spatial_file.exists():
    raise SystemExit("Phase 3 spatial result missing.")

output = ROOT / "test_results" / "phase_6" / "diy"
output.mkdir(parents=True, exist_ok=True)

request = {
    "instruction": "Suggest simple and safe DIY room decorations.",
    "budget_inr": 500,
    "available_materials": [
        "scrap fabric",
        "cardboard",
        "jute twine",
        "old magazine"
    ],
    "language": "en",
    "groq_consent": True,
    "allow_live": True
}


def generate(client, payload):
    with spatial_file.open("rb") as f:
        return client.post(
            "/api/v1/diy/generate",
            files={
                "spatial_file": (
                    spatial_file.name,
                    f,
                    "application/json"
                )
            },
            data={"request_json": json.dumps(payload)}
        )


with TestClient(app) as client:
    print("\nRunning remaining approved live attempt...")

    response = generate(client, request)

    print("HTTP status:", response.status_code)
    print(response.text)

    (output / "diy_attempt_2.json").write_text(
        response.text,
        encoding="utf-8"
    )

    if response.status_code != 200:
        raise SystemExit("Validation failed. No retries.")

    result = response.json()

    request["allow_live"] = False
    replay = generate(client, request)

    print("\nCache replay status:", replay.status_code)
    print(replay.text)

    (output / "diy_cache_replay.json").write_text(
        replay.text,
        encoding="utf-8"
    )

    assert replay.status_code == 200

    cached = replay.json()

    assert cached["requests"] == 0
    assert cached["ideas"] == result["ideas"]

    print("\nDIY generation and cache replay passed.")