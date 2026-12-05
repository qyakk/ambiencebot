"""Entry point for every workflow: python run.py <command>. Clones the private vault first and saves it back after."""
import argparse
import os
import sys

from ambience import gh, pipeline, vault, youtube
from ambience.common import load
from ambience.common import log


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ideas")
    pr = sub.add_parser("produce")
    pr.add_argument("--project", default="")
    pr.add_argument("--redo", default="")
    sub.add_parser("command")      # reads ISSUE, COMMENT_BODY, COMMENT_AUTHOR from the environment
    sub.add_parser("daily")
    sub.add_parser("yt-login")     # reads LOGIN_CODE
    sub.add_parser("yt-check")
    sub.add_parser("setup")        # creates the releases and checks every secret
    sm = sub.add_parser("samples")   # sample room pictures to pick a look
    sub.add_parser("from-loop")  # reads LOOP_URL, STILL, CONCEPT, HOURS from the environment
    sm.add_argument("--theme", default="christmas-fireplace")
    a = ap.parse_args()

    if a.cmd == "setup":
        return setup()
    if not os.environ.get("VAULT_TOKEN") and os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        print("Not set up yet (no VAULT_TOKEN secret): skipping this scheduled run. See the README's Secrets section.")
        return

    vault.clone()
    msg = f"{a.cmd}"
    try:
        if a.cmd == "ideas":
            pipeline.ideas()
        elif a.cmd == "produce":
            pipeline.produce(a.project or None, a.redo or None)
            msg = f"produce {a.project or 'next'} {a.redo}".strip()
        elif a.cmd == "command":
            pipeline.command(int(os.environ["ISSUE"]), os.environ.get("COMMENT_BODY", ""),
                             os.environ.get("COMMENT_AUTHOR", ""))
            msg = f"command on #{os.environ['ISSUE']}"
        elif a.cmd == "daily":
            pipeline.daily()
        elif a.cmd == "yt-login":
            youtube.login(os.environ["LOGIN_CODE"])
            msg = "Save YouTube login (encrypted)"
            if load("queue.json", []):
                print("Videos were waiting for this login: starting the first one now.")
                gh.dispatch("produce.yml")
        elif a.cmd == "yt-check":
            youtube.check()
        elif a.cmd == "from-loop":
            pipeline.from_loop(os.environ["LOOP_URL"], os.environ["STILL"], os.environ["CONCEPT"],
                               float(os.environ.get("HOURS") or 3))
            msg = f"queue {os.environ['CONCEPT']} from loop"
        elif a.cmd == "samples":
            from ambience import samples
            n = samples.make(a.theme)
            print(f"Samples posted in issue #{n}")
            msg = f"samples {a.theme}"
    finally:
        try:
            vault.commit(msg)
        except Exception as ex:
            log.error("Vault not saved: %s", ex)
            sys.exit(1)


def setup():
    """One-time check: every secret works, and the release 'folders' exist. Prints a checklist."""
    import requests
    from ambience import gh
    ok = True

    def line(good, text):
        nonlocal ok
        ok &= good
        print(("OK    " if good else "FIX   ") + text)

    try:
        vault.clone()
        line(True, "VAULT_TOKEN: the private vault can be read and written")
        for tag in ("audio-inbox", "audio-library", "stills"):
            gh.release(tag)
        line(True, "Vault releases ready: audio-inbox (drop recordings here), audio-library, stills")
    except BaseException as ex:
        line(False, f"VAULT_TOKEN: {ex}")
    try:
        gh.release("previews", vault=False)
        line(True, "Previews release ready in this repo")
    except Exception as ex:
        line(False, f"Previews release: {ex}")
    key = os.environ.get("XKIRO_API_KEY", "")
    if key:
        r = requests.get("https://api.xkiro.com/v1/models", headers={"Authorization": f"Bearer {key}"}, timeout=60)
        line(r.status_code == 200, f"XKIRO_API_KEY: {'works' if r.status_code == 200 else r.status_code}")
    else:
        line(False, "XKIRO_API_KEY is missing")
    good, err = youtube.client_ok()
    line(good, "YT_CLIENT_SECRET matches the sign-in page's Google app" if good else
         f"YT_CLIENT_SECRET is not the secret of the sign-in page's Google app ({err}). In Google Cloud, open OAuth "
         f"client {youtube.settings()['youtube']['client_id'][:12]}... and paste its secret (or Add secret)")
    try:
        youtube.check()
        line(True, "YouTube login works")
    except BaseException as ex:
        line(False, f"YouTube login: {ex} (run the YouTube login workflow)")
    print("\nAll set." if ok else "\nFix the FIX lines, then run this again.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
