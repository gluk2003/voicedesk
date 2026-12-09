"""Fetch an immutable checkpoint once and verify cached files on subsequent starts."""

import hashlib
import json
import os
from pathlib import Path
from huggingface_hub import snapshot_download

REV = "536b0662742c02347bc0e980a01041f333bce120"
MODEL = "Systran/faster-whisper-small"
path = Path(os.getenv("ASR_PATH", "/models/whisper-small"))
files = ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]
marker = path / "voicedesk-ready.json"


def digest(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


if marker.exists():
    manifest = json.loads(marker.read_text())
    if manifest["revision"] == REV and all(
        (path / f).exists() and digest(path / f) == manifest["sha256"][f] for f in files
    ):
        print("Verified cached Whisper small; no download needed")
        raise SystemExit(0)
snapshot_download(
    MODEL,
    revision=REV,
    local_dir=path,
    allow_patterns=files,
    force_download=marker.exists(),
)
marker.write_text(
    json.dumps(
        {
            "model": MODEL,
            "revision": REV,
            "sha256": {f: digest(path / f) for f in files},
        },
        indent=2,
    )
)
print("Whisper small ready")
