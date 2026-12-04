"""Paths, settings, small JSON store helpers. All state lives in the private vault repo (data/)."""
import datetime as dt
import json
import logging
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
VAULT = Path(os.environ.get("VAULT_DIR", ROOT / "vault"))
DATA = VAULT / "data"
TOOLS = ROOT / "tools"


def _work_dir() -> Path:
    if os.environ.get("WORK_DIR"):
        return Path(os.environ["WORK_DIR"])
    mnt = Path("/mnt")                     # GitHub runners have the big scratch disk here
    if mnt.exists() and os.access(mnt, os.W_OK):
        return mnt / "ambience"
    return ROOT / "work"


WORK = _work_dir()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ambience")


def settings() -> dict:
    return yaml.safe_load((ROOT / "config" / "settings.yaml").read_text())


def load(name: str, default):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def save(name: str, obj):
    p = DATA / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(cmd, **kw):
    log.info("$ %s", " ".join(str(c) for c in cmd)[:200])
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def projects() -> dict:
    return load("projects.json", {})


def save_projects(p: dict):
    save("projects.json", p)


def project_dir(pid: str) -> Path:
    d = DATA / "projects" / pid
    d.mkdir(parents=True, exist_ok=True)
    return d


class Stop(Exception):
    """A stage can't continue for a reason the owner should see (missing audio, QC fail...)."""
