"""The private vault repo: cloned into ./vault at the start of a job, committed back at the end."""
import os
import subprocess
import time

from .common import VAULT, log, settings


def _git(*args, check=True):
    return subprocess.run(["git", "-C", str(VAULT), *args], check=check, capture_output=True, text=True)


def clone():
    if (VAULT / ".git").exists():
        _git("pull", "-q", "--rebase", check=False)
        return
    tok = os.environ.get("VAULT_TOKEN")
    if not tok:
        raise SystemExit("VAULT_TOKEN secret is missing (fine-grained token with Contents read/write on the vault repo)")
    url = f"https://x-access-token:{tok}@github.com/{settings()['vault_repo']}.git"
    r = subprocess.run(["git", "clone", "-q", "--depth", "20", url, str(VAULT)], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("Couldn't clone the vault repo: " + r.stderr.replace(tok, "***")[:300])
    _git("config", "user.name", "ambiencebot")
    _git("config", "user.email", "ambiencebot@users.noreply.github.com")
    if not _git("rev-parse", "HEAD", check=False).returncode == 0:   # brand-new empty vault
        (VAULT / "data").mkdir(exist_ok=True)
        (VAULT / "README.md").write_text("Private data for ambiencebot. Written by the bot; edit with care.\n")
        _git("checkout", "-q", "-b", "main")
        commit("Start the vault")


def commit(msg: str):
    _git("add", "-A")
    if not _git("status", "--porcelain").stdout.strip():
        return
    _git("commit", "-q", "-m", msg)
    for i in range(5):
        if _git("push", "-q", "origin", "HEAD:main", check=False).returncode == 0:
            log.info("Vault saved: %s", msg)
            return
        _git("pull", "-q", "--rebase", "-X", "theirs", "origin", "main", check=False)
        time.sleep(3 * (i + 1))
    raise RuntimeError("Couldn't push to the vault after 5 tries")
