# Rundown

I had about two thousand videos sitting in my YouTube Watch Later list. Rundown is how I work
through that pile. It pulls the transcript for any video, and on top of that it runs a whole
backlog system: every video gets a grade, the promising ones get a written gist you can read in
three minutes, and a board ranks what's left so I always know what's worth my evening.

It does two jobs:

1. **One link at a time.** Paste a YouTube link into the web app and Claude summarizes and grades
   it, a minute or two end to end. The command line gets you the plain transcript, optionally
   wrapped in a triage prompt to paste into Claude.
2. **The Watch Later board** at `/wl`. Your whole list with grades, gists, your own ratings, and
   a compare mode that learns your taste from head-to-head picks.

The AI steps run through [Claude Code](https://claude.com/claude-code): `claude -p` or
subagents. There is no API key anywhere in this repo; a Claude subscription is enough.

## Quick start

You need Windows, Python 3.10 or newer, and Microsoft Edge (for the browser fallback).

```powershell
git clone https://github.com/yaqzan/rundown
cd rundown
.\setup.ps1                # creates .venv and installs everything
.\rundown.cmd --serve      # http://127.0.0.1:7778
```

Open http://127.0.0.1:7778/wl and you'll see a board with eight made-up videos on it. That's the
sample corpus in `examples/wl/`. It's read-only: the board shows it until you create your own
data folder, and any rating you try to save gets refused with a note telling you to run `init`.

The transcript tool works straight away:

```powershell
.\rundown.cmd https://youtu.be/UF8uR6Z6KLc              # transcript to clipboard
.\rundown.cmd <url> --prompt                             # full triage prompt instead
.\rundown.cmd <url> --timestamps                         # [m:ss] on every line
.\rundown.cmd batch <file|--clip>                        # many videos at once, plus index.csv
```

`rundown.cmd` is a thin wrapper around `python -m rundown`. I only run Rundown on Windows, but
the code is plain Python, so `python -m rundown` is the place to start anywhere else.

## Plugging in your own Watch Later list

Everything personal lives in one folder, `wl/`, which is gitignored. Pulling updates never
touches it.

### 1. Create your data folder

```powershell
.\rundown.cmd init             # wl/ with template taste.md and channels.md, empty stores
.\rundown.cmd init --sample    # or copy the sample corpus, to play with a board you can edit
```

`init` refuses to run if `wl/` already exists, so it can't overwrite anything. Restart the server
afterwards; it picks `wl/` over the sample at startup.

### 2. Write down your taste

Open `wl/taste.md` and `wl/channels.md` and rewrite them in your own words. Every grading agent
reads these two files first, so this is where the quality of the grades comes from. `taste.md`
says what you value and what makes a video skippable. `channels.md` holds a lean for channels you
save a lot (always gist this one, always watch that one). Both start as templates with the
structure I use.

### 3. Get your list

YouTube's official API has returned an empty Watch Later list for years, so there are three
workarounds:

- **Console snippet (no setup).** Open your Watch Later playlist, scroll to the bottom so every
  video loads, then paste [`scripts/wl-console.js`](scripts/wl-console.js) into the browser's
  DevTools console. It copies every URL. Paste them into a file called `wl.txt` in the repo root.
- **Cookies (repeatable).** Export your youtube.com cookies with a "Get cookies.txt
  LOCALLY"-style extension, save the file as `.secrets/cookies.txt`, and add
  `RUNDOWN_COOKIES=.secrets/cookies.txt` to `.env`. Then `.\rundown.cmd wl --out wl.txt` writes the
  list for you. Treat that cookie file like a password.
- **Google Takeout.** Export your YouTube playlists and copy the video ids from the Watch Later
  CSV's first column into `wl.txt`, one per line. Takeout has included and dropped Watch Later
  over the years, so check yours has it.

### 4. Sweep the transcripts

```powershell
.\rundown.cmd wlrun --file wl.txt --out wl
```

This fetches every transcript into `wl/transcripts/`, keeps a short excerpt of each, and writes
`wl/index.csv`. It's resumable: stop it whenever and run the same command again later. Then fill
in the gaps and work out roughly when you saved each video:

```powershell
.\.venv\Scripts\python.exe scripts\backfill_meta.py
.\.venv\Scripts\python.exe scripts\infer_added.py
```

Run the scripts from the repo root. Your board now shows every video, ungraded.

### 5. Grade and gist

This is the part Claude does. I run each step from a Claude Code session opened in this folder:

- `scripts\inherit_priors.py` fills in a free provisional grade from channels you've already
  judged.
- `scripts\meta_prep.py wl/meta 50` bundles the remaining videos into chunks. I ask Claude Code
  to have a subagent grade each chunk against `wl/taste.md` and `wl/channels.md` and write
  `wl/meta/verdicts-N.json`, then `scripts\merge_meta.py` validates and merges them.
- `scripts\gist_write.py --new 50 --apply` writes a summary for the next 50 videos into `wl/summaries/`,
  through `claude -p`. The `/gist-run` skill in `.claude/skills/` covers bigger runs.

[`.claude/docs/watch-later.md`](.claude/docs/watch-later.md) has the full run order and the file
formats. Gists show up on the board as soon as they're written, with no restart.

### 6. Use the board

The front page is a feed, best first. Click a video and it opens with the player, its gist and, at the
end, your review: nothing is sent while you fill it in; it saves at Finish, or when you leave the video. Dashed grades are guesses made before reading, solid ones are Claude's
after reading, and a ring means you graded it after reading, which always wins. A guess you made earlier is
kept when you change your mind, because the gap between the two is what the system learns from.

The list is shuffled once a day, best videos most often, and what you pass over sinks. Compare ranks what you've finished against each other. Paste a YouTube link in the search box and it
opens that video, or queues it: it is summarized in the background while you carry on.

## Settings

All optional, in a `.env` file in the repo root (gitignored):

| key | what it does |
|---|---|
| `RUNDOWN_PUBLIC_HOST` | A public name (`rundown.example.com`) where anyone can read your summaries, one page per video, and nothing else. See Hosting. |
| `RUNDOWN_API_KEY` | Only needed to reach your own board over the public internet: the transcript API and the whole board API then require it. Without one they answer only this machine and your own Tailscale network. |
| `RUNDOWN_COOKIES` | Path to a YouTube cookies.txt. For `rundown wl`, which lists your Watch Later. Transcripts are always fetched signed out. |
| `RUNDOWN_WATCHDOG_*` | Machine settings for the Windows watchdog, see [`ops/windows/README.md`](ops/windows/README.md). |

With a key set, the web app asks for it once and remembers it in the browser. You can also open
`/#key=<your key>` once; the part after `#` never leaves your browser.

## The web app and API

- `/` takes a link and runs it end to end: the video goes on your list with its transcript,
  `claude -p` writes and grades the summary, and the board opens on it. The transcript is there to
  copy or download meanwhile. This spends your Claude usage and needs the `claude` command (on the
  sample list you only get the transcript). Pasting a YouTube link sends it at once.
  `/?url=<video url>` runs straight away (from another website it waits for a click); add
  `&only=transcript` to skip the summary.
- `GET /api/transcript?url=...` returns JSON. `GET /go?url=...&prompt=1` returns plain text,
  handy for scripts and Apple Shortcuts.
- The server binds to 127.0.0.1 only. It rate-limits per IP (reading `CF-Connecting-IP` when it
  sits behind a Cloudflare tunnel) and runs at most two extractions at a time.

### On YouTube itself

The `extension/` folder is a browser extension for Edge and Chrome. It puts a Rundown button beside
Subscribe: click it and the video goes through the same steps as a pasted link (it joins your list and
spends your Claude usage), and the summary shows right above the comments,
with a short version of the board's review form under it.

1. Open `edge://extensions` (or `chrome://extensions`) and turn on Developer mode.
2. Click **Load unpacked** and pick the `extension` folder.

It also keeps your list current. While a YouTube page is open it reads your Watch Later about every half
hour, with the login your browser already has, and sends what you added since to Rundown, which fetches
and summarizes each one. It opens no video. It needs your list imported once first (step 3 above), sorted
on YouTube by date added, newest first. The board says so next to the video count when a read fails.

It looks for Rundown on the same computer, then at `http://rundown` on your Tailscale network. It
doesn't work with `RUNDOWN_API_KEY` set. After pulling a new version, press reload on its card there.

### On an iPhone

1. Open your Rundown URL in Safari. If you set a key, put `#key=<your key>` on the end this once.
2. Share, then Add to Home Screen.
3. For the share sheet, make a Shortcut and turn on Show in Share Sheet. **URL Encode** the Shortcut
   Input, then **Get Contents of URL** with `https://<your rundown url>/api/wl/save?url=[URL Encoded]`
   (with a key, add an `X-API-Key` header), then **Show Notification** with the result. Sharing a
   video from YouTube now saves it to your list and leaves you in YouTube. The transcript follows
   within a minute or so, and Claude's summary and grade a minute or two after that, on your own
   subscription. `ops\windows\install-gist-task.ps1` adds a daily run for any that didn't go through.
   To watch it happen, use **Open URLs** with `https://<your rundown url>/?url=[URL Encoded]`.

## How extraction works

Three strategies, first success wins, and every response lists what it tried.

| # | strategy | what it does | typical |
|---|---|---|---|
| 1 | `api` | youtube-transcript-api fetches captions directly | 1 to 2 s |
| 2 | `ytdlp` | yt-dlp caption tracks, plus title, channel and duration | 3 to 5 s |
| 3 | `browser` | Playwright drives Edge headless and scrapes the transcript panel | 10 to 20 s |

If the video itself is the problem (private, captions off, age-gated without cookies) the chain
stops in about two seconds. Very short or mostly-music transcripts get flagged as probably not
summarizable, so a trailer doesn't pretend to be a lecture.

## Hosting

I run mine on my [Tailscale](https://tailscale.com) network, so my phone can open it and nobody
else can. There's no key to enter:

```
tailscale serve --bg --https=8443 http://127.0.0.1:7778
```

Then open `https://<machine>.<tailnet>.ts.net:8443`. Use `serve`, never `funnel`: Funnel is public.

For a name you can remember, `ops/tailscale/docker-compose.yml` puts it at `http://rundown` with a
small Tailscale node and Caddy in Docker. The steps are at the top of that file.

To share summaries, set `RUNDOWN_PUBLIC_HOST=rundown.example.com`, copy
`ops/cloudflared-config.example.yml` to `ops/cloudflared-config.yml` (gitignored) and fill in
your own Cloudflare tunnel. Then take any YouTube address and put your name where `www.youtube.com` was:
`https://rundown.example.com/watch?v=<id>` shows the video and its summary. That name is read-only. It never
shows your list, your grades or your notes, and your key doesn't work there; you keep using the Tailscale
address. The icon at the end of the line under a title on the board copies the public link.

To reach the board itself without Tailscale, leave `RUNDOWN_PUBLIC_HOST` unset and set `RUNDOWN_API_KEY` instead. On Windows, `ops/windows/install-tasks.ps1` registers a watchdog that restarts
the app and tunnel if either goes down; the details are in
[`ops/windows/README.md`](ops/windows/README.md).

Extraction runs on your own machine, so YouTube's blocking of datacenter IPs never comes up.

## Troubleshooting

- **401**: the API key is missing or wrong. It's `RUNDOWN_API_KEY` in `.env`.
- **403 `own_devices_only`**: no key is set and the request came from a public address or another
  website. Use the 127.0.0.1 or `.ts.net` address, or set a key.
- **409 `sample_data`**: the board is on the sample corpus. Run `.\rundown.cmd init` and restart.
- **429**: you hit the per-IP rate limit; wait a minute.
- **`api: ip_blocked`**: YouTube is throttling the direct caption fetch. The chain falls through
  to the next strategy on its own.
- **Browser strategy fails**: YouTube changed its page. The selectors are at the top of
  [`rundown/extractors/browser.py`](rundown/extractors/browser.py); debug with
  `--strategy browser --headful --debug-dir debug`.
- **yt-dlp stops working**: `.venv\Scripts\python.exe -m pip install -U yt-dlp`.

## Layout

```
rundown/            the Python package: CLI, extractors, web app, Elo scorer
rundown/static/     the paste-a-link page and the /wl board (plain HTML and JS)
rundown/prompts/    the triage and gist prompts Claude works from (copy triage.example.md
                    to triage.md to make it your own; triage.md is gitignored)
examples/wl/        the sample corpus
wl/                 your corpus (gitignored)
scripts/            the Watch Later pipeline
tests/              python -m unittest discover tests
ops/                tunnel config example and the Windows watchdog
```

`.claude/` holds the guidance I give Claude Code when it works in this repo. I develop with
agents heavily, and the docs there are the project's memory.

## License

MIT
