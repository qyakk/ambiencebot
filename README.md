# ambiencebot

The automation behind **Long Night Inn**, a YouTube channel of long, quiet ambience videos. Each video is one room of an imagined inn: a still image brought to life with code (slow zoom, firelight flicker, embers, rain or snow) and layered, licensed sound. Nothing is published until the owner approves it.

This repo holds code only. Data, the audio library, stills and the encrypted YouTube login live in a private vault repo. Everything runs on GitHub's free runners for public repos, so nothing is stored on a home PC.

## How it works

1. **Ideas (Sundays).** An issue lists 10 room ideas. Reply `/go 1 3 5` or `/go all`.
2. **Produce (one at a time).** For each queued room, the bot writes a short brief, makes 3 stills with xKiro and picks the cleanest. It renders a seamless 5-minute loop and stretches it to 1–3 hours, then mixes verified sounds to a loudness target. Every render goes through automated QC.
3. **Private upload + review.** The video goes up **private**, and a review issue shows the link, 3 thumbnails, 3 titles and the QC result.
4. **Approve.** `/approve` (next free slot: Mon, Wed or Fri at 7:30 p.m. ET) or `/approve 2026-12-16 19:30`. YouTube publishes it at that time.

Other replies on a review issue: `/title 2`, `/thumb 3`, `/redo still|audio|title|thumbnail`, `/reject`. `/status` works anywhere. Only the repo owner's comments count.

## Adding sounds

Upload recordings to the vault's **audio-inbox** release (open the release on GitHub, edit, and drag the files in). Name each file after what it is: `fire.m4a`, `rain.m4a`, `wind.m4a`, `pops.m4a` (a long recording of fire pops is cut into one-shots automatically). Add `-cc0` for CC0 downloads, for example `thunder-cc0.flac`.

The daily job converts each file, checks it and opens a **New sounds to check** issue. Reply `/verify all` for your own recordings, or `/verify aud_xxx https://page-it-came-from` for a CC0 file. Until then, no video can use it. Every file's source, license, date, attribution and SHA-256 is kept in `data/audio_assets.csv` in the vault.

| Profile | Needs (main bed first) | Optional detail sounds |
| --- | --- | --- |
| fireplace | `fire` | `room`, `pops`, `logs` |
| rain | `rain` | `rain-distant`, `drips` |
| storm | `rain` | `wind`, `thunder` |
| snowstorm | `wind` | `snow`, `creaks` |
| tavern | `fire` | `murmur`, `clinks` |

Room tone, wind, distant rain and snow hiss are generated in code when no recording exists.

## Secrets (Settings → Secrets and variables → Actions)

| Name | What |
| --- | --- |
| `XKIRO_API_KEY` | Same xKiro key as gta6bot |
| `YT_CLIENT_ID`, `YT_CLIENT_SECRET` | Same Google OAuth client as gta6bot (the audited project) |
| `VAULT_TOKEN` | Fine-grained token: only `ambiencebot-vault`, Contents read and write |
| `NTFY_TOPIC` | Optional, for phone pings |

Then run **YouTube login** once (instructions inside the workflow file) and choose the Long Night Inn channel.

## Files

`ambience/` is the pipeline. `tools/render_ambience.py` is the renderer and `tools/qc_ambience.py` the QC checks. `config/settings.yaml` holds the schedule, video and model settings.
