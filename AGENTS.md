# Rundown — dev notes

**Installing this for someone? Follow [INSTALL.md](INSTALL.md) instead.** This file is for changing the code, and its
Production section describes the author's own computer.

(Yours over Tailscale, no key. Strangers get read-only video pages on the public name, owner 2026-12-25.
server.ps1 services `rundown` and `rundown-tunnel`.)

Two things in one repo: (1) YouTube URL → transcript → summary and grade, end to end
from the web page or the share button (CLI: transcript or triage prompt); (2) a full watch-later recommendation
system (Claude-gisted, Elo-ranked) on the /wl board.
AI steps run through `claude -p` or Claude Code subagents (global no-API-key rule).

**Public repo, plug and play.** Owner data never enters git: `wl/` (corpus,
ratings, gists, taste.md, channels.md), `.env`, `.secrets/`,
`ops/cloudflared-config.yml`. Reads fall back to the fictional sample in
`examples/wl/`; writes need a real `wl/` (`rundown init`). Contract detail in
watch-later.md "Data location".

## Documentation map

- [.claude/docs/watch-later.md](.claude/docs/watch-later.md) — the wl/ pipeline:
  data location, data files, scripts, gist system, Elo engine, calibration.
- [.claude/docs/board-ui.md](.claude/docs/board-ui.md) — /wl board conventions:
  look, grade boxes, reader, Compare mode, deploy/verify rules.
- [.claude/docs/extension.md](.claude/docs/extension.md) — the YouTube extension (`extension/`): the button and the Watch Later sync, how it reaches the server, how to test it.
- Elo scorer: read the docstring of `rundown/recelo.py` before touching it; its CRITICAL rules are constraints.
- [ops/windows/README.md](ops/windows/README.md) — watchdog + tunnel setup.
- [INSTALL.md](INSTALL.md), [extension/README.md](extension/README.md), README — for people and agents who install it. A
  changed command, port, check or setting changes there too. Pictures in `docs/` show the sample list only, never `wl/`.
  Never link the live public address there or on Foyer: anyone who has it can try ids to learn what is in the library.

## Commands

```powershell
.\setup.ps1                                          # create .venv + install deps
.\.venv\Scripts\python.exe -m unittest discover tests
.\rundown.cmd init [--sample]                        # create wl/ (never overwrites)
.\rundown.cmd <url> [--strategy api|ytdlp|browser] [--prompt] [--no-copy]
.\rundown.cmd batch <file|--clip>                    # bulk -> prompts + index.csv
.\rundown.cmd wl                                     # Watch Later via cookies
.\rundown.cmd --serve                                # FastAPI app on 127.0.0.1:7778
```

`/gist-run` skill (in `.claude/skills/`): how to run `scripts/gist_write.py` over many videos.

## Production

- **Public side, read-only** (owner, 2026-12-25): on `RUNDOWN_PUBLIC_HOST` (`.env`) a YouTube address with the
  domain swapped (`/watch?v=`, `/shorts/`, `/<id>`...) shows that video's summary. `server.py:guard` hands every request
  on that name to `rundown/public.py`: no route of the app is reachable there, not even with a key. Never add the
  owner's grades or notes, Claude's grade (a guess at the owner's taste), the list or transcripts to it. Tunnel `rundown`, config in
  `ops/cloudflared-config.yml` (gitignored). No Funnel.
- **Everything else, writes included: Tailscale only** (owner, 2026-12-22). The front door is **`http://rundown`**: a Docker Tailscale node + Caddy relay
  (`ops/tailscale/`), which redirects to https because `_own_device` needs the `Sec-Fetch-Site`
  header browsers only send there. Don't serve the app over plain http. Fallback when Docker is
  down: `tailscale serve --bg --https=8443 http://127.0.0.1:7778`. Not 443 (other tools repoint it) and never 7778: server.ps1 then
  takes Tailscale for a stale app, tries to kill it and won't start.
- With no `RUNDOWN_API_KEY`, `server.py:_own_device` is the only lock: it refuses public
  proxies, unknown host names and requests made by other websites. Don't loosen it.
- Service `rundown` is registered in the shared controller `C:\Development\server.ps1`; this machine's shared
  "Sites Watchdog" task (`C:\Development\Spore\ops\sites_watchdog.ps1`) restarts it.
- The repo's own `ops/windows/watchdog.ps1` (for a machine that runs Rundown alone; don't register it here) takes its
  values from `RUNDOWN_WATCHDOG_*` lines in `.env` (controller, service name).
- **Gotcha (bitten twice)**: never pipe `server.ps1` output (`| Out-Null`,
  `| Select-Object`) — its children hold the pipe open forever. Use
  `Start-Process powershell ... -Wait -WindowStyle Hidden`.
- `.env` (gitignored): RUNDOWN_PUBLIC_HOST (the public name; unset = no public side), RUNDOWN_API_KEY (unset here),
  RUNDOWN_COOKIES (for `rundown wl` only:
  transcripts are always fetched signed out).


## Architecture (one-liners)

- `rundown/data.py` — wl/ vs examples/wl resolution + `init`.
- `rundown/videoid.py` — URL/id parsing incl. rich-text share blobs (tested).
- `rundown/extractors/` — chain api → ytdlp → browser; video-level failures
  short-circuit the browser. Selectors live in `browser.py` (fix there when
  YouTube changes markup).
- `rundown/prompt.py` + `rundown/prompts/triage.md` — clipboard/triage payloads;
  triage.md mirrors the owner's Claude-project instructions (keep in sync); it is
  gitignored, the public repo ships `triage.example.md` and prompt.py falls back to it.
- `rundown/prompts/gist.md` — the Phase-4 gist prompt contract (RATINGS json); the funnel in `gist_write.py` uses `summary.md`, `verdict.md`, `parts.md`, `take.md`, `headline.md`, `subtitle.md`.
- `rundown/server.py` — FastAPI: extraction API + the whole /wl board API.
- `rundown/public.py` — the public address: one read-only page per video, rendered here.
- `rundown/static/wl.html` — the board (single file, vanilla JS).
- `rundown/static/jobs.js` — pasted links being summarized in the background, on the board and the paste page.
- `rundown/leaving.py` + `scripts/leaving.py` + `scripts/wl-remove.js` — videos on their way off YouTube's Watch Later: staged, confirmed, removed.
- `scripts/topic_page.py` — one page about a whole topic (the Topics tab).
- `rundown/wlsync.py` — new Watch Later adds, read by the extension (`extension/sync.js`).
- `rundown/shown.py` — what the feed has shown (`wl/shown.json`), for the daily "For you" order.
- `rundown/search.py` — search inside summaries and transcripts (SQLite full text, `wl/search.db`, a cache).
- `rundown/saved.py` — the phone's share button and pasted links: one video onto the list (share: transcript in the background).
- `scripts/gist_write.py` — summaries through `claude -p`; `rundown/summarize.py` runs it on a pasted or shared link,
  the "Rundown Gists" task daily on what that missed; each run also tags new videos.
- `scripts/gist_voice.py` — moves older third-person summaries into the presenter's voice (`voice-edit.md`, `voice-read.md`).
- `rundown/recelo.py` + `tests/test_recelo.py` — Bradley-Terry/Plackett-Luce
  Worth-Elo scorer.
- `scripts/` — pipeline tooling (see watch-later.md for the run order).

## Keeping these docs honest

Global docs policy applies — update this file and `.claude/docs/*` in the same
change. **`.claude/docs/board-ui.md` specifically is a standing duty**: any
increment touching `rundown/static/wl.html` must leave that file truthful
before the increment is done, every time.

## Gotchas

- Endpoints are sync `def` on purpose (threadpool → sync Playwright works).
- wl.html + all wl/ data files are read per-request (mtime caches) — UI/data
  changes need NO restart; `server.py` changes DO (restart via controller).
  The wl/-vs-sample choice is made at startup: restart after `init`.
- Gist files may carry trailing tool-call artifacts from the marathon session;
  both parsers take the LAST json fence — don't "clean" this into an anchor.
- **No browser-pane verification when working on wl.html** (owner directive
  2026-07-29 — the pane wedges under automation): verify mechanically —
  `node --check` the extracted `<script>` block, a Python `ast.parse` import
  check on `server.py`, `unittest discover tests`, curl/Invoke-RestMethod API
  probes against a temp instance on port 7779. Full detail in
  `.claude/docs/board-ui.md`'s "Deploy + verify rules". Visual QA is the
  owner's job, not the agent's.
- Nothing personal in tracked files: no real titles/channels/ids, no machine
  paths beyond this file's own ops notes, no domain in code.
