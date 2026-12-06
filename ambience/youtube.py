"""YouTube login and uploads for the ambience channel.

Login (once): open the oauth_redirect page from settings, click Connect YouTube, choose the Long Night Inn channel,
copy the code into the "YouTube login" workflow. Same page and OAuth client as gta6bot (ported from bot/ytauth.py);
the login is stored encrypted (key = YT_CLIENT_SECRET) in the PRIVATE vault, never in this public repo.
Uploads (ported from uploaders/youtube.py): always private first; /approve sets publishAt.
"""
import base64
import hashlib
import json
import os
import time
from pathlib import Path

import requests

from .common import VAULT, log, settings

TOKEN_FILE = VAULT / "secrets" / "yt_token.enc"


def _client() -> tuple[str, str]:
    """The sign-in page's OAuth client (its ID is public) and the secret from YT_CLIENT_SECRET."""
    page_id = settings()["youtube"]["client_id"]
    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    if cid and cid != page_id:
        log.debug("The YT_CLIENT_ID secret isn't the sign-in page's client; using the page's client %s", page_id)
    return page_id, os.environ.get("YT_CLIENT_SECRET", "").strip()


def client_ok() -> tuple[bool, str]:
    """Checks the client secret without a sign-in code: Google answers invalid_grant if the pair is right."""
    cid, sec = _client()
    r = requests.post("https://oauth2.googleapis.com/token", timeout=30, data={
        "code": "setup-check", "client_id": cid, "client_secret": sec,
        "redirect_uri": settings()["youtube"]["oauth_redirect"], "grant_type": "authorization_code"})
    err = (r.json() if r.headers.get("content-type", "").startswith("application/json") else {}).get("error", str(r.status_code))
    return err == "invalid_grant", err


def _fernet():
    from cryptography.fernet import Fernet
    secret = os.environ.get("YT_CLIENT_SECRET", "").strip()
    if not secret:
        raise SystemExit("YT_CLIENT_SECRET secret is missing")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def login(code: str) -> str:
    code = code.strip()
    print(f"::add-mask::{code}")
    s = settings()
    cid, sec = _client()
    r = requests.post("https://oauth2.googleapis.com/token", timeout=30, data={
        "code": code, "client_id": cid, "client_secret": sec,
        "redirect_uri": s["youtube"]["oauth_redirect"], "grant_type": "authorization_code"})
    if r.status_code != 200:
        err = r.json().get("error", "") if r.headers.get("content-type", "").startswith("application/json") else ""
        if err == "invalid_client":
            raise SystemExit("Google doesn't accept YT_CLIENT_SECRET for the sign-in page's app "
                             f"(client {cid}). Paste THAT client's secret into YT_CLIENT_SECRET, then get a fresh code.")
        raise SystemExit(f"Google rejected the code ({r.status_code} {err}). Codes work once and expire in minutes: get a fresh one.")
    tok = r.json()
    if not tok.get("refresh_token"):
        raise SystemExit("No long-lived login returned. Remove the app at myaccount.google.com/permissions and sign in again.")
    print(f"::add-mask::{tok['refresh_token']}")
    print(f"::add-mask::{tok['access_token']}")
    ch = requests.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "snippet", "mine": "true"},
                      headers={"Authorization": f"Bearer {tok['access_token']}"}, timeout=30).json()
    items = ch.get("items") or []
    name = items[0]["snippet"]["title"] if items else "(no channel)"
    if s["channel_check"] not in name.lower():
        raise SystemExit(f"That login is for '{name}', not {s['channel']}. Nothing saved: sign in again and pick {s['channel']}.")
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_bytes(_fernet().encrypt(json.dumps({"rt": tok["refresh_token"], "scope": tok.get("scope", ""),
                                                          "channel_id": items[0]["id"], "channel": name}).encode()))
    print(f"Saved the YouTube login for {name} ({items[0]['id']})")
    return name


def logged_in() -> bool:
    return TOKEN_FILE.exists()


def _creds():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    if not TOKEN_FILE.exists():
        raise SystemExit("No YouTube login yet: run the 'YouTube login' workflow first")
    d = json.loads(_fernet().decrypt(TOKEN_FILE.read_bytes()))
    cid, sec = _client()
    c = Credentials(None, refresh_token=d["rt"], token_uri="https://oauth2.googleapis.com/token",
                    client_id=cid, client_secret=sec)
    c.refresh(Request())
    return c, d


def service():
    from googleapiclient.discovery import build
    c, _ = _creds()
    return build("youtube", "v3", credentials=c, cache_discovery=False)


def check() -> str:
    yt = service()
    it = yt.channels().list(part="snippet,status", mine=True).execute()["items"][0]
    print(f"Logged in as {it['snippet']['title']} ({it['id']}), long uploads: {it['status'].get('longUploadsStatus')}")
    return it["snippet"]["title"]


def upload(video: Path, meta: dict, thumb: Path | None) -> str:
    """Uploads PRIVATE with no publish time. Returns the video id."""
    from googleapiclient.http import MediaFileUpload
    yt = service()
    from googleapiclient.errors import HttpError, ResumableUploadError
    title, desc = _clean(meta)
    body = {"snippet": {"title": title, "description": desc,
                        "tags": meta["tags"], "categoryId": settings()["youtube"]["category_id"],
                        "defaultLanguage": "en"},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}

    def start(b):
        return yt.videos().insert(part="snippet,status", body=b, notifySubscribers=True,
                                  media_body=MediaFileUpload(str(video), chunksize=32 * 1024 * 1024, resumable=True))
    req = start(body)
    resp, last, retried = None, -10, False
    while resp is None:
        try:
            status, resp = req.next_chunk()
        except (ResumableUploadError, HttpError) as ex:
            # YouTube rejects the whole upload over one field it doesn't accept: retry once with the bare minimum
            # (the rest can be set later with /title), rather than lose the render
            if retried or getattr(getattr(ex, "resp", None), "status", 0) != 400:
                raise
            log.warning("YouTube refused the metadata (%s): retrying with title, description and category only", ex)
            body = {"snippet": {k: body["snippet"][k] for k in ("title", "description", "categoryId")},
                    "status": body["status"]}
            req, retried, last = start(body), True, -10
            continue
        if status and status.progress() * 100 - last >= 10:
            last = status.progress() * 100
            log.info("YouTube upload %d%%", last)
    vid = resp["id"]
    if thumb:
        set_thumbnail(vid, thumb)
    log.info("Uploaded privately: https://youtu.be/%s", vid)
    return vid


def set_thumbnail(vid: str, thumb: Path):
    from googleapiclient.http import MediaFileUpload
    try:
        service().thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
    except Exception as ex:
        log.warning("Thumbnail not set: %s", ex)


def _clean(meta: dict) -> tuple[str, str]:
    title = meta["title"].replace("<", "").replace(">", "")[:100]
    desc = meta["description"].replace("<", "").replace(">", "")
    while len(desc.encode()) > 4900:            # the limit is 5000 bytes, not characters
        desc = desc[:-50]
    return title, desc


def update_meta(vid: str, meta: dict):
    """Title, description and tags, plus the translations when they were made for the current title."""
    title, desc = _clean(meta)
    body = {"id": vid, "snippet": {"title": title, "description": desc, "tags": meta["tags"],
                                   "categoryId": settings()["youtube"]["category_id"], "defaultLanguage": "en"}}
    part = "snippet"
    if meta.get("localizations") and meta.get("loc_for") == meta["title"]:
        body["localizations"], part = meta["localizations"], "snippet,localizations"
    service().videos().update(part=part, body=body).execute()


def languages() -> set[str]:
    """Language codes YouTube accepts for titles and descriptions (an unknown code fails the whole request)."""
    r = service().i18nLanguages().list(part="snippet", hl="en_US").execute()
    return {it["snippet"]["hl"] for it in r.get("items", [])} | {it["id"] for it in r.get("items", [])}


def schedule(vid: str, publish_at: str):
    service().videos().update(part="status", body={"id": vid, "status": {
        "privacyStatus": "private", "publishAt": publish_at, "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": True}}).execute()


def add_to_playlist(vid: str, playlist_id: str):
    service().playlistItems().insert(part="snippet", body={"snippet": {
        "playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()


def delete(vid: str):
    service().videos().delete(id=vid).execute()


def status(vid: str) -> dict:
    items = service().videos().list(part="status,processingDetails,contentDetails", id=vid).execute()["items"]
    return items[0] if items else {}


def wait_processed(vid: str, minutes=60) -> dict:
    end = time.time() + minutes * 60
    st = {}
    while time.time() < end:
        st = status(vid)
        if st.get("processingDetails", {}).get("processingStatus") in ("succeeded", "failed", "terminated"):
            break
        time.sleep(30)
    return st
