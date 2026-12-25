# Rundown

![The board on the sample list: eight made-up videos with grades, reading times and lengths](docs/board.webp)

I had about two thousand videos sitting in my YouTube Watch Later list. Rundown is how I work through
that pile. It gets the transcript of a video, Claude writes a summary I can read in a few minutes and
grades it, and a board shuffles the best of the list to the top so I always know what's worth my evening.

- **Paste a link** and the summary is there about a minute later, with the parts worth seeing for yourself
  marked in the video.
- **Work through a backlog.** Your whole Watch Later list on one board, with grades, search, topics and a
  compare mode that learns your taste from head-to-head picks.
- **Stay on YouTube.** A [browser extension](extension/README.md) puts a Rundown button beside Subscribe, shows
  the summary above the comments, and brings in what you add to Watch Later.
- **Share a summary, keep the rest.** Swap `www.youtube.com` in a video's address for your own domain and anyone can
  read that one summary. Your list, grades and notes stay on your own devices.

It runs on your own computer. The AI steps go through [Claude Code](https://claude.com/claude-code) on your
Claude subscription, so there is no API key to buy or store.

![A video open on the board: the player with its summary below, and the rest of the list beside it](docs/video.webp)

## Install

**Have an agent do it.** Give this to Claude Code, or any coding agent that can run commands on your PC:

```
Install Rundown from https://github.com/yaqzan/rundown on this computer. Clone it, then follow
INSTALL.md from the top. Run the check at the end of each step, and stop to ask me where it says to.
```

**Or do it yourself.** You need Windows, Python 3.10 or newer, Microsoft Edge, and Claude Code signed in for the
summaries.

```powershell
git clone https://github.com/yaqzan/rundown
cd rundown
powershell -ExecutionPolicy Bypass -File setup.ps1   # creates .venv and installs everything
.\rundown.cmd --serve                                # http://127.0.0.1:7778
```

Open http://127.0.0.1:7778/wl and you'll see a board with eight made-up videos on it. That's the sample
list in `examples/wl/`, and it's read-only. `.\rundown.cmd init` followed by a restart gives you an empty board
of your own, where a pasted link gets a summary.

[INSTALL.md](INSTALL.md) has the rest: importing your Watch Later list, the extension, your phone, and hosting.

The transcript tool works on its own too, with no Claude and no setup beyond the install:

```powershell
.\rundown.cmd https://youtu.be/UF8uR6Z6KLc              # transcript to clipboard
.\rundown.cmd <url> --prompt                             # wrapped in a triage prompt to paste into Claude
.\rundown.cmd <url> --timestamps                         # [m:ss] on every line
.\rundown.cmd batch <file|--clip>                        # many videos at once, plus index.csv
```

## Using the board

The front page is a feed, best first. Click a video and it opens with the player, its gist and, at the
end, your review: nothing is sent while you fill it in; it saves at Finish, or when you leave the video. Dashed grades are guesses made before reading, solid ones are Claude's
after reading, and a ring means you graded it after reading, which always wins. A guess you made earlier is
kept when you change your mind, because the gap between the two is what the system learns from.

The list is shuffled once a day, best videos most often, and what you pass over sinks. Compare ranks what you've finished against each other. Paste a YouTube link in the search box and it
opens that video, or queues it: it is summarized in the background while you carry on.

## What's yours stays yours

| where | what's in it |
|---|---|
| `wl/` | your list, transcripts, summaries, ratings and taste notes |
| `.env`, `.secrets/` | settings, and cookies if you use them |
| `ops/cloudflared-config.yml` | your tunnel, if you have one |

All of it is gitignored, and pulling updates never touches it. The server listens on 127.0.0.1 only. Without a key it
answers this computer and your own Tailscale network, and refuses everyone else.

## Settings

All optional, in a `.env` file in the repo root (gitignored):

| key | what it does |
|---|---|
| `RUNDOWN_PUBLIC_HOST` | A public name (`rundown.example.com`) where anyone can read your summaries, one page per video, and nothing else. See [INSTALL.md](INSTALL.md#7-optional-share-summaries-publicly). |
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
rundown/            the Python package: CLI, extractors, web app, ranking model
rundown/static/     the paste-a-link page and the /wl board (plain HTML and JS, no build step)
rundown/public.py   the read-only pages strangers can see, if you turn them on
rundown/prompts/    the prompts Claude works from (copy triage.example.md to triage.md
                    to make it your own; triage.md is gitignored)
extension/          the browser extension
examples/wl/        the sample list
wl/                 your list (gitignored)
scripts/            the Watch Later pipeline
tests/              .venv\Scripts\python.exe -m unittest discover tests
ops/                tunnel and Tailscale examples, the Windows watchdog
```

I build this with coding agents. [AGENTS.md](AGENTS.md) is where they start, and the docs in `.claude/` are the
project's memory.

## License

MIT
