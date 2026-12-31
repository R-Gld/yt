# Clipeur

A [Claude Code](https://claude.com/claude-code) skill for Mac that turns Twitch clips into vertical 1080x1920 videos: facecam on top, game below, word-by-word French subtitles. It is separate from the web page and is not part of the Docker image.

Based on [ai-stream-clipper](https://github.com/arcticloud/ai-stream-clipper) by Nikita Popov (MIT, see `LICENSE` and `THIRD_PARTY_NOTICES.md`). Added here: most viewed clips of a channel, French support, short clips.

Status: tested on a sample video only.

## Install

Requires [Homebrew](https://brew.sh).

```sh
bash clipeur/installer-mac.sh
```

Then open Claude Code and ask, for example: `top clips Twitch de la semaine pour <chaîne>`. Videos are saved in `~/Clipeur`.

Nothing is published automatically. Get the streamer's permission before posting. Subscriber-only VODs are not supported.
