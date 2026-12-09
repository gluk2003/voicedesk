"""Capture explicit machine/container limits without usernames or credentials."""

import json
import subprocess
import platform
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


result = {
    "client_platform": platform.platform(),
    "client_arch": platform.machine(),
    "docker_version": run("docker", "version", "--format", "{{.Server.Version}}"),
    "compose_version": run("docker", "compose", "version", "--short"),
    "docker_cpus": int(run("docker", "info", "--format", "{{.NCPU}}")),
    "docker_memory_bytes": int(run("docker", "info", "--format", "{{.MemTotal}}")),
}
containers = json.loads(
    run("docker", "inspect", *run("docker", "compose", "ps", "-q").splitlines())
)
result["services"] = [
    {
        "name": c["Name"].lstrip("/"),
        "image": c["Config"]["Image"],
        "memory_limit_bytes": c["HostConfig"]["Memory"],
        "nano_cpus": c["HostConfig"]["NanoCpus"],
        "oom_killed": c["State"]["OOMKilled"],
        "status": c["State"]["Status"],
    }
    for c in containers
]
(ROOT / "results/environment.json").write_text(
    json.dumps(result, ensure_ascii=False, indent=2)
)
print("Environment recorded")
