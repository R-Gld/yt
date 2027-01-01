# yt

[![CI](https://github.com/R-Gld/yt/actions/workflows/ci.yml/badge.svg)](https://github.com/R-Gld/yt/actions/workflows/ci.yml)

A small self-hosted web page to download video or audio in 25 formats, powered by yt-dlp and ffmpeg.
It can be public, or reserved for people with an account. The interface is in English and French, following the browser language.

## Supported sites

YouTube, SoundCloud, Dailymotion, Twitch, Kick, TikTok, X / Twitter, Instagram, Facebook, Bluesky, LinkedIn, Pinterest, VK, Mixcloud, Apple Podcasts, Streamable, Imgur, 9GAG, Coub, Loom, Medal, Odysee, Rutube, BiliBili, Niconico, TED, RTS / SRF / RSI, BBC.

Each one was tested in December 2026 from a datacenter server, with one or a few public videos. Left out because they failed: Reddit and Vimeo (login required), Bandcamp and Rumble (server blocked), Internet Archive (MP4 conversion fails), CNN (too slow).

The list is `SITES` in `app/ytdlp.py`. It is closed on purpose: accepting any link on a public site would let visitors make the server query its internal network.

## Features

- **Formats**: the catalogue is in `app/formats.py`, and the page is generated from it. MP4, MP3 and WAV have their own buttons, and the rest are under "Other". Each format defaults to its best quality. Formats that re-encode video are limited to 10 minutes and 1080p.
- **Cover art**: embedded in MP4, MKV, MP3, M4A, FLAC, Opus and OGG files, except in MKV, Opus and OGG clips.
- **Several downloads**: paste several links at once, separated by spaces or new lines. The list is kept in the browser, so it survives a page reload.
- **Playlists**: paste a YouTube playlist or a SoundCloud set and tick the titles you want, 30 at a time at most, among the first 100. For a video opened from a playlist, "Choose from the playlist" does the same.
- **Title and artist**: editable before downloading audio. AAC, AC3 and MP2 files cannot store them, so only the file name changes.
- **Sponsor removal** (off by default): on YouTube, removes the sponsored segments reported by [SponsorBlock](https://sponsor.ajay.app) users. Not available for clips.
- **Retention**: files are kept for 30 minutes, or 24 hours if the visitor asks for it. Past 20 GB per visitor or 60 GB overall, 24-hour files fall back to 30 minutes.
- **Accounts** (optional): the first visit asks for an administrator account. Administrators add and remove accounts, reset passwords, and manage the YouTube cookie. Sessions last a year. Links to finished files still work without signing in, since their address cannot be guessed.
- **YouTube blocking**: YouTube often blocks servers ("Sign in to confirm you're not a bot"). The app tries IPv6, then IPv4, then the cookie of a YouTube account, which an administrator pastes in the Account page, and which is tested before being saved. Use a secondary account, as YouTube may suspend it. The cookie needs accounts to be enabled. It is stored unencrypted in the `config` volume and never displayed again.
- **Preview**: title, thumbnail, duration and estimated size of the link.
- **Clips**: tick "Cut a clip" and set a start and an end. For MP4, only that part is downloaded and it is cut without re-encoding, so older players may show a few extra seconds at the start.
- **Chat notifications** (optional): a kChat or Mattermost message for each finished download, with the title, size, original link and a link to the file, which works until the file expires. No visitor information is included.
- **Fair queue**: 3 downloads at a time overall and 1 per visitor, with up to 30 per visitor including those waiting. Visitors take turns, so a long list does not block the others. A visitor is an account or, without accounts, an IPv4 address or an IPv6 /64 network, read from the `X-Real-IP` header set by Apache.
- **Android sharing**: open the site in Chrome, then ⋮ menu > "Add to Home screen" > "Install". The app then appears in the Share menu.
- **iPhone sharing**: in the Shortcuts app, create a shortcut and turn on "Show in Share Sheet" (URL type). Add a "URL Encode" action on the shortcut input, then "Open URLs" with `https://yt.example.com/?url=` followed by the encoded text.

## Installation

Replace `yt.example.com` with your own domain, here and in `deploy/yt.example.com.conf`.

1. **DNS**: create `yt.example.com` with A and AAAA records pointing to the server.

2. **Container**:

   ```sh
   git clone https://github.com/R-Gld/yt.git /opt/yt
   cd /opt/yt
   docker compose pull
   docker compose up -d
   ```

   This uses the prebuilt image, `ghcr.io/r-gld/yt` (amd64). To build from source instead: `docker compose up -d --build`.

   | Tag | Content |
   |---|---|
   | `latest`, `1.2.3`, `1.2` | Releases (git tags `v*`) |
   | `main` | Last commit of `main` that passed the tests |
   | `sha-<commit>` | A given commit |

   Set `IMAGE_TAG` in `.env` or the shell to pin a version, e.g. `IMAGE_TAG=1.1.0`.

   For chat notifications, create a `.env` file next to `compose.yml`, then run `chmod 600 .env`:

   ```sh
   KCHAT_WEBHOOK_URL=https://chat.example.com/hooks/...
   PUBLIC_URL=https://yt.example.com
   ```

   For the nightly site check, create a "Push" monitor in Uptime Kuma with a heartbeat interval of 7200 seconds (2 hours) and add its address to `.env`:

   ```sh
   KUMA_PUSH_URL=https://kuma.example.com/api/push/...
   ```

   To require an account, add `SETUP_CODE=...` to `.env`, with a long random value such as the output of `openssl rand -hex 16`. Then open `https://yt.example.com/#code=...` to create the administrator. The code protects the site until then, and is useless afterwards.

   If you forget your password, `docker exec yt python -m app.auth <name>` prints a new one.

   The container uses IPv6 when the host has it. This needs Docker 27 or later.

3. **Certificate**, with the certbot validation method of your choice:

   ```sh
   sudo certbot certonly --deploy-hook "systemctl reload apache2" -d yt.example.com
   ```

4. **Apache**:

   ```sh
   sudo cp deploy/yt.example.com.conf /etc/apache2/sites-available/
   sudo a2ensite yt.example.com
   sudo apache2ctl configtest && sudo systemctl reload apache2
   ```

5. **Cron** (the installed file name must not contain a dot, or cron ignores it):

   ```sh
   sudo install -m 644 -o root -g root deploy/yt.cron /etc/cron.d/yt
   ```

   Every 10 minutes, it installs the new release if there is one. Every hour, it checks that YouTube still answers. Every night at 5:05, it also restarts the container, which updates yt-dlp, then downloads one video from each of 7 major sites, tests the YouTube cookie if there is one, and reports to Uptime Kuma. The paths assume `/opt/yt`.

6. **Check**:

   ```sh
   curl -s -o /dev/null -w '%{http_code}\n' https://yt.example.com/   # 200
   ```

## Operations

- **A site stopped working?** Restart first, which updates yt-dlp: `docker compose restart`. The cron job does this every night.
- **Updates** are automatic. They wait until no download is running. The nightly run waits one hour at most. Run `git pull && docker compose up -d` yourself when `compose.yml` or `deploy/` changes.
- **Check the sites now**: `docker exec yt python -m app.check`
- **Cron logs**: `journalctl -t yt-update`
- **Logs**: `docker compose logs -f`
- **Limits**: durations are at the top of `app/formats.py` (3 hours by default). The rest is at the top of `app/jobs.py`: 50 GB per job, 30 GB always kept free, 100 jobs waiting, and how long files are kept.
- A restart drops running and waiting jobs. Finished files are kept until they expire.

## Tests

```sh
docker run --rm -v "$PWD:/w:ro" -w /w -e PYTHONDONTWRITEBYTECODE=1 python:3.13-slim \
  sh -c 'pip install -q pytest && pytest -q -p no:cacheprovider tests'
```

## Releasing

Push a `v*` tag. GitHub Actions runs the tests, checks that the image starts, publishes it, then creates the release.

If the `KCHAT_WEBHOOK_URL` repository secret is set (kChat or Mattermost incoming webhook), a message is sent for each release and each failed run on `main` or a tag.

```sh
git tag -a v1.2.3 -m v1.2.3 && git push origin v1.2.3
```

## License

[MIT](LICENSE)
