"""Retrieve only a pinned private snapshot. Never accept URLs or filenames from requests."""
from hashlib import file_digest
from pathlib import Path
import json
import os
import re


def initialize():
    manifest = json.loads(Path("manifest.json").read_text())
    if len(manifest) != 9:
        raise RuntimeError("Expected all nine deployment artifacts")
    local = os.getenv("LOCAL_MODELS")
    token = os.environ.pop("MODEL_READ_TOKEN", None)
    if local:
        directory = Path(local).resolve()
    else:
        import requests
        repo, revision = os.environ["MODEL_REPO"], os.environ["MODEL_REVISION"]
        if not token or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not re.fullmatch(r"[a-f0-9]{40}", revision):
            raise RuntimeError("Configure a private model repository, commit SHA and read secret")
        directory = Path("/home/app/frozen")
        for name, spec in manifest.items():
            target = directory / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                with target.open("rb") as stream:
                    if file_digest(stream, "sha256").hexdigest() == spec["sha256"]:
                        continue
            temp = target.with_suffix(".part")
            try:
                with requests.get(f"https://huggingface.co/{repo}/resolve/{revision}/{name}",
                                  headers={"Authorization": "Bearer " + token},
                                  stream=True, timeout=(10, 90)) as response:
                    response.raise_for_status()
                    with temp.open("wb") as out:
                        for chunk in response.iter_content(1024 * 1024):
                            if out.tell() + len(chunk) > spec["bytes"]:
                                raise RuntimeError("Artifact exceeds manifest size")
                            out.write(chunk)
                temp.replace(target)
            except requests.RequestException:
                raise RuntimeError(f"Could not retrieve {name}") from None
            finally:
                temp.unlink(missing_ok=True)
    for name, spec in manifest.items():
        path = directory / name
        with path.open("rb") as stream:
            if path.stat().st_size != spec["bytes"] or file_digest(stream, "sha256").hexdigest() != spec["sha256"]:
                raise RuntimeError(f"Invalid model artifact: {name}")
    for agent in ("a0", "a2"):
        os.environ[agent.upper() + "_MODEL_DIR"] = str(directory / agent)

