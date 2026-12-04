"""Tiny GitHub REST helper: issues and dispatches on the public repo (GITHUB_TOKEN),
files and release assets on the private vault (VAULT_TOKEN)."""
import os
import time
from pathlib import Path

import requests

from .common import log, settings

API = "https://api.github.com"
TOKEN_EXPIRY = None   # vault token expiry, read from GitHub's response header


def _tok(vault: bool) -> str:
    t = os.environ.get("VAULT_TOKEN" if vault else "GITHUB_TOKEN", "")
    if not t:
        raise SystemExit(f"{'VAULT_TOKEN' if vault else 'GITHUB_TOKEN'} is not set")
    return t


def _repo(vault: bool) -> str:
    s = settings()
    return s["vault_repo"] if vault else os.environ.get("GITHUB_REPOSITORY", s["public_repo"])


def api(method: str, path: str, vault=False, **kw):
    url = path if path.startswith("http") else f"{API}/repos/{_repo(vault)}{path}"
    headers = {"Authorization": f"Bearer {_tok(vault)}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", **kw.pop("headers", {})}
    for attempt in range(4):
        r = requests.request(method, url, headers=headers, timeout=kw.pop("timeout", 120), **kw)
        if r.status_code in (502, 503, 504) or (r.status_code == 403 and "rate limit" in r.text.lower()):
            time.sleep(10 * (attempt + 1))
            continue
        if vault and r.headers.get("github-authentication-token-expiration"):
            global TOKEN_EXPIRY
            TOKEN_EXPIRY = r.headers["github-authentication-token-expiration"]
        if r.status_code >= 400:
            raise RuntimeError(f"GitHub {method} {url} -> {r.status_code}: {r.text[:300]}")
        return r.json() if r.text and "json" in r.headers.get("content-type", "") else r
    raise RuntimeError(f"GitHub {method} {url} kept failing")


# ---------------------------------------------------------------- issues (public repo)
def issue(title: str, body: str, labels=()) -> int:
    return api("POST", "/issues", json={"title": title, "body": body, "labels": list(labels)})["number"]


def comment(n: int, body: str):
    api("POST", f"/issues/{n}/comments", json={"body": body})


def edit_issue(n: int, **fields):
    api("PATCH", f"/issues/{n}", json=fields)


def close(n: int, body: str | None = None):
    if body:
        comment(n, body)
    edit_issue(n, state="closed")


def dispatch(workflow: str, inputs: dict | None = None, ref="main"):
    api("POST", f"/actions/workflows/{workflow}/dispatches", json={"ref": ref, "inputs": inputs or {}})


# ---------------------------------------------------------------- release assets (either repo)
def release(tag: str, vault=True) -> dict:
    try:
        return api("GET", f"/releases/tags/{tag}", vault=vault)
    except RuntimeError as ex:
        if "404" not in str(ex):
            raise
    return api("POST", "/releases", vault=vault, json={"tag_name": tag, "name": tag, "body": "Managed by ambiencebot",
                                                        "prerelease": True})


def assets(tag: str, vault=True) -> list:
    rel = release(tag, vault)
    out, page = [], 1
    while True:
        batch = api("GET", f"/releases/{rel['id']}/assets?per_page=100&page={page}", vault=vault)
        out += batch
        if len(batch) < 100:
            return out
        page += 1


def upload_asset(tag: str, path: Path, name: str | None = None, vault=True) -> str:
    name = name or path.name
    rel = release(tag, vault)
    for a in assets(tag, vault):
        if a["name"] == name:
            api("DELETE", f"/releases/assets/{a['id']}", vault=vault)
    up = rel["upload_url"].split("{")[0]
    with open(path, "rb") as f:
        a = api("POST", f"{up}?name={name}", vault=vault, data=f, timeout=1800,
                headers={"Content-Type": "application/octet-stream"})
    log.info("Uploaded %s to release %s", name, tag)
    return a["browser_download_url"]


def download_asset(tag: str, name: str, dest: Path, vault=True) -> Path:
    for a in assets(tag, vault):
        if a["name"] == name:
            dest.parent.mkdir(parents=True, exist_ok=True)
            r = requests.get(a["url"], headers={"Authorization": f"Bearer {_tok(vault)}",
                                                "Accept": "application/octet-stream"}, stream=True, timeout=600)
            r.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
            return dest
    raise FileNotFoundError(f"{name} not found in release {tag}")


def delete_asset(tag: str, name: str, vault=True):
    for a in assets(tag, vault):
        if a["name"] == name:
            api("DELETE", f"/releases/assets/{a['id']}", vault=vault)
