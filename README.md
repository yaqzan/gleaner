# Gleaner

I had about two thousand videos sitting in my YouTube Watch Later list. Gleaner is how I work
through that pile. It pulls the transcript for any video, and on top of that it runs a whole
backlog system: every video gets a grade, the promising ones get a written gist you can read in
three minutes, and a board ranks what's left so I always know what's worth my evening.

(The app itself is now called **Rundown**; the repo and commands still say Gleaner for the moment.)

It does two jobs:

1. **Transcripts.** Paste a YouTube link, get the transcript on your clipboard, optionally
   wrapped in a triage prompt you can hand to Claude. Works from the command line, a small web
   app, or an iPhone share sheet.
2. **The Watch Later board** at `/wl`. Your whole list with grades, gists, your own ratings, and
   a compare mode that learns your taste from head-to-head picks.

The AI steps run through [Claude Code](https://claude.com/claude-code) subagents or a manual
paste into Claude. There is no API key anywhere in this repo; a Claude subscription is enough.

## Quick start

You need Windows, Python 3.10 or newer, and Microsoft Edge (for the browser fallback).

```powershell
git clone https://github.com/yaqzan/gleaner
cd gleaner
.\setup.ps1                # creates .venv and installs everything
.\gleaner.cmd --serve      # http://127.0.0.1:7778
```

Open http://127.0.0.1:7778/wl and you'll see a board with eight made-up videos on it. That's the
sample corpus in `examples/wl/`. It's read-only: the board shows it until you create your own
data folder, and any rating you try to save gets refused with a note telling you to run `init`.

The transcript tool works straight away:

```powershell
.\gleaner.cmd https://youtu.be/UF8uR6Z6KLc              # transcript to clipboard
.\gleaner.cmd <url> --prompt                             # full triage prompt instead
.\gleaner.cmd <url> --timestamps                         # [m:ss] on every line
.\gleaner.cmd batch <file|--clip>                        # many videos at once, plus index.csv
```

`gleaner.cmd` is a thin wrapper around `python -m gleaner`. I only run Gleaner on Windows, but
the code is plain Python, so `python -m gleaner` is the place to start anywhere else.

## Plugging in your own Watch Later list

Everything personal lives in one folder, `wl/`, which is gitignored. Pulling updates never
touches it.

### 1. Create your data folder

```powershell
.\gleaner.cmd init             # wl/ with template taste.md and channels.md, empty stores
.\gleaner.cmd init --sample    # or copy the sample corpus, to play with a board you can edit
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
  `GLEANER_COOKIES=.secrets/cookies.txt` to `.env`. Then `.\gleaner.cmd wl --out wl.txt` writes the
  list for you. Treat that cookie file like a password.
- **Google Takeout.** Export your YouTube playlists and copy the video ids from the Watch Later
  CSV's first column into `wl.txt`, one per line. Takeout has included and dropped Watch Later
  over the years, so check yours has it.

### 4. Sweep the transcripts

```powershell
.\gleaner.cmd wlrun --file wl.txt --out wl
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
- `scripts\curate_queue.py` picks the next batch of videos worth a full gist, and the
  `/gist-run` skill in `.claude/skills/` works through that queue one subagent at a time, writing
  a gist per video into `wl/summaries/`.

[`.claude/docs/watch-later.md`](.claude/docs/watch-later.md) has the full run order and the file
formats. Gists show up on the board as soon as they're written, with no restart.

### 6. Use the board

The list is on the left, best first. Click a video and its gist opens on the right: read it, grade
it, press **Done, next one**. Dashed grades are guesses made before reading, solid ones are Claude's
after reading, and a ring means you graded it after reading, which always wins. A guess you made earlier is
kept when you change your mind, because the gap between the two is what the system learns from.

Compare ranks what you've finished against each other. Paste a YouTube link in the search box to
find it on your list or get its transcript.

## Settings

All optional, in a `.env` file in the repo root (gitignored):

| key | what it does |
|---|---|
| `GLEANER_API_KEY` | Requires this key for the transcript API and the whole board API. Set it before you put Gleaner on the internet. |
| `GLEANER_COOKIES` | Path to a YouTube cookies.txt. Unlocks Watch Later and age-restricted videos. |
| `GLEANER_COOKIES_BROWSER` | Or let yt-dlp read cookies straight from a browser, e.g. `firefox`. |
| `GLEANER_PROJECT_URL` | A Claude project URL for the "copy prompt and open Claude" button. |
| `GLEANER_WATCHDOG_*` | Machine settings for the Windows watchdog, see [`ops/windows/README.md`](ops/windows/README.md). |

With a key set, the web app asks for it once and remembers it in the browser. You can also open
`/#key=<your key>` once; the part after `#` never leaves your browser.

## The web app and API

- `/` takes a link and gives you the transcript with buttons to copy it, copy the triage prompt,
  or download it. `/?url=<video url>` runs straight away.
- `GET /api/transcript?url=...` returns JSON. `GET /go?url=...&prompt=1` returns plain text,
  handy for scripts and Apple Shortcuts.
- The server binds to 127.0.0.1 only. It rate-limits per IP (reading `CF-Connecting-IP` when it
  sits behind a Cloudflare tunnel) and runs at most two extractions at a time.

### On an iPhone

1. Open your Gleaner URL with `#key=<your key>` on the end in Safari, once.
2. Share, then Add to Home Screen.
3. For the share sheet, make a Shortcut: **URL Encode** the Shortcut Input, then **Open URLs**
   with `https://<your gleaner url>/?url=[URL Encoded]`, and turn on Show in Share Sheet. Now
   YouTube's share button can send a video straight to Gleaner.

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

I run mine behind a Cloudflare tunnel so I can reach it from my phone. Copy
`ops/cloudflared-config.example.yml` to `ops/cloudflared-config.yml` (gitignored) and fill in
your own tunnel. On Windows, `ops/windows/install-tasks.ps1` registers a watchdog that restarts
the app and tunnel if either goes down; the details are in
[`ops/windows/README.md`](ops/windows/README.md).

Extraction runs on your own machine, so YouTube's blocking of datacenter IPs never comes up.

## Troubleshooting

- **401**: the API key is missing or wrong. It's `GLEANER_API_KEY` in `.env`.
- **409 `sample_data`**: the board is on the sample corpus. Run `.\gleaner.cmd init` and restart.
- **429**: you hit the per-IP rate limit; wait a minute.
- **`api: ip_blocked`**: YouTube is throttling the direct caption fetch. The chain falls through
  to the next strategy on its own.
- **Browser strategy fails**: YouTube changed its page. The selectors are at the top of
  [`gleaner/extractors/browser.py`](gleaner/extractors/browser.py); debug with
  `--strategy browser --headful --debug-dir debug`.
- **yt-dlp stops working**: `.venv\Scripts\python.exe -m pip install -U yt-dlp`.

## Layout

```
gleaner/            the Python package: CLI, extractors, web app, Elo scorer
gleaner/static/     the transcript page and the /wl board (plain HTML and JS)
gleaner/prompts/    the triage and gist prompts Claude works from (copy triage.example.md
                    to triage.md to make it your own; triage.md is gitignored)
examples/wl/        the sample corpus
wl/                 your corpus (gitignored)
scripts/            the Watch Later pipeline
tests/              python -m unittest discover tests
ops/                tunnel config example and the Windows watchdog
```

`.claude/` holds the guidance I give Claude Code when it works in this repo. I develop with
agents heavily, and the docs there are the project's memory.

This project used to be called Scribe. `scribe.cmd` still works and forwards to `gleaner.cmd`, and
settings spelled `SCRIBE_*` in an older `.env` are still read.

## License

MIT
