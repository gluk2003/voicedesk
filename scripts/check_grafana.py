import json
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
s = requests.Session()
s.auth = ("admin", "voicedesk_demo")
base = "http://localhost:3002"
r = s.get(base + "/api/dashboards/uid/voicedesk", timeout=20)
r.raise_for_status()
d = r.json()["dashboard"]
results = []
for p in d["panels"]:
    query = dict(p["targets"][0])
    query["datasource"] = {"uid": "voicedesk-postgres", "type": "postgres"}
    r = s.post(
        base + "/api/ds/query",
        json={"from": "now-24h", "to": "now", "queries": [query]},
        timeout=20,
    )
    r.raise_for_status()
    body = r.json()
    res = body["results"]["A"]
    assert not res.get("error"), (p["title"], res)
    results.append(
        {
            "panel": p["title"],
            "status": res.get("status", 200),
            "frames": len(res.get("frames", [])),
        }
    )
(ROOT / "results/grafana-check.json").write_text(
    json.dumps(results, ensure_ascii=False, indent=2)
)
print(f"All {len(results)} provisioned Grafana panels execute successfully")
