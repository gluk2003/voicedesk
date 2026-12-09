import datetime
import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
samples = []
for i in range(12):
    raw = subprocess.check_output(
        ["docker", "stats", "--no-stream", "--format", "{{json .}}"], text=True
    )
    rows = [json.loads(line) for line in raw.splitlines() if line]
    samples.append(
        {
            "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "containers": [r for r in rows if r["Name"].startswith("voicedesk-")],
        }
    )
    if i < 11:
        time.sleep(5)
(ROOT / "results/resource-samples.json").write_text(json.dumps(samples, indent=2))
print("Saved 12 Docker resource snapshots")
