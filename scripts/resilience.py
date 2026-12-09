"""Stop only VoiceDesk broker, submit, restore and verify durable outbox + redelivery."""

import json
import subprocess
import time
from smoke import call, wait, ROOT


def docker(*args):
    return subprocess.run(
        ["docker", "compose", *args],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )


def main():
    result = {}
    try:
        docker("stop", "rabbitmq")
        rid = call(
            "POST",
            "/api/requests/text",
            json={"text": "Как мне изменить адрес проживания?"},
        )["id"]
        time.sleep(3)
        queued = call("GET", "/api/requests/" + rid)
        assert queued["status"] == "queued", queued
        result["while_broker_down"] = queued
    finally:
        docker("start", "rabbitmq")
    done = wait(rid, timeout=120)
    assert done["status"] == "done"
    result["after_broker_restart"] = done
    # Re-send the same ID. Acknowledgement must not recompute or create a second row.
    code = (
        "from app.common import broker,QUEUE; import json; c,ch=broker(); ch.basic_publish(exchange='',routing_key=QUEUE,body=json.dumps({'id': '"
        + rid
        + "'})); c.close()"
    )
    docker("exec", "-T", "worker", "python", "-c", code)
    time.sleep(2)
    duplicate = call("GET", "/api/requests/" + rid)
    assert duplicate["completed_at"] == done["completed_at"]
    result["redelivery_unchanged"] = True
    (ROOT / "results/resilience.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2)
    )
    print("Broker outage, transactional outbox and duplicate delivery checks passed")


if __name__ == "__main__":
    main()
