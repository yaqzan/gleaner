# Gleaner — dev notes

**The product is named Rundown** (owner, 2026-12-22). The web UI says so; repo,
folder, CLI, `GLEANER_*`, domain and services stay `gleaner` until the cutover
(kanban: "Rename and full redesign"). New user-facing text says Rundown.

(Formerly Scribe, renamed 2026-09-23. Live at gleaner.yaqzan.dev; scribe.yaqzan.dev
redirects there. server.ps1 services `gleaner` / `gleaner-tunnel`; the cloudflared tunnel
itself is still named `scribe`.)

Two things in one repo: (1) YouTube URL → transcript → clipboard/web, feeding
a Claude "watch-later triage" project; (2) a full watch-later recommendation
system (Claude-gisted, Elo-ranked) on the /wl board.
AI steps run as Claude Code subagents or manual paste (global no-API-key rule);
`gleaner/prompt.py:build_prompt()` is the seam for automating the triage step.

**Public repo, plug and play.** Owner data never enters git: `wl/` (corpus,
ratings, gists, taste.md, channels.md), `.env`, `.secrets/`,
`ops/cloudflared-config.yml`. Reads fall back to the fictional sample in
`examples/wl/`; writes need a real `wl/` (`gleaner init`). Contract detail in
watch-later.md "Data location".

## Documentation map

- [.claude/docs/watch-later.md](.claude/docs/watch-later.md) — the wl/ pipeline:
  data location, data files, scripts, gist system, Elo engine, calibration.
- [.claude/docs/board-ui.md](.claude/docs/board-ui.md) — /wl board conventions:
  look, grade boxes, reader, Compare mode, deploy/verify rules.
- Elo scorer provenance: ported from
  `C:\Development\Archivist\.claude\docs\face-rank-elo.md` — read it before
  touching `gleaner/recelo.py`; its "don't silently revert" lessons apply here.
- [ops/windows/README.md](ops/windows/README.md) — watchdog + tunnel setup.

## Commands

```powershell
.\setup.ps1                                          # create .venv + install deps
.\.venv\Scripts\python.exe -m unittest discover tests
.\gleaner.cmd init [--sample]                        # create wl/ (never overwrites)
.\gleaner.cmd <url> [--strategy api|ytdlp|browser] [--prompt] [--no-copy]
.\gleaner.cmd batch <file|--clip>                    # bulk -> prompts + index.csv
.\gleaner.cmd wl                                     # Watch Later via cookies
.\gleaner.cmd --serve                                # FastAPI app on 127.0.0.1:7778
```

`scribe.cmd` is a forwarding shim to `gleaner.cmd`. `/gist-run` skill (in
`.claude/skills/`) runs the gist queue from a fresh session.

## Production (live at gleaner.yaqzan.dev)

- Services `gleaner` (app) + `gleaner-tunnel` (dedicated Cloudflare tunnel,
  config `ops/cloudflared-config.yml`, gitignored) registered in the shared
  controller `C:\Development\server.ps1`; Scheduled Task "Scribe Watchdog"
  (5 min) runs `ops/windows/watchdog.ps1` with no args.
- The watchdog takes its machine values from `GLEANER_WATCHDOG_*` lines in
  `.env` (currently controller + service names `gleaner`/`gleaner-tunnel` +
  tunnel `scribe`). Remove/rename those at cutover, or the watchdog calls
  services that no longer exist.
- **Gotcha (bitten twice)**: never pipe `server.ps1` output (`| Out-Null`,
  `| Select-Object`) — its children hold the pipe open forever. Use
  `Start-Process powershell ... -Wait -WindowStyle Hidden`.
- `.env` (gitignored): GLEANER_API_KEY (auth for /api + /go + /api/wl),
  GLEANER_PROJECT_URL (open-Claude button), GLEANER_COOKIES /
  GLEANER_COOKIES_BROWSER=firefox. `config.get` also accepts the old
  `SCRIBE_*` spelling, which the owner's `.env` still uses.


## Architecture (one-liners)

- `gleaner/data.py` — wl/ vs examples/wl resolution + `init`.
- `gleaner/videoid.py` — URL/id parsing incl. rich-text share blobs (tested).
- `gleaner/extractors/` — chain api → ytdlp → browser; video-level failures
  short-circuit the browser. Selectors live in `browser.py` (fix there when
  YouTube changes markup).
- `gleaner/prompt.py` + `gleaner/prompts/triage.md` — clipboard/triage payloads;
  triage.md mirrors the owner's Claude-project instructions (keep in sync); it is
  gitignored, the public repo ships `triage.example.md` and prompt.py falls back to it.
- `gleaner/prompts/gist.md` — the Phase-4 gist prompt contract (RATINGS json).
- `gleaner/server.py` — FastAPI: extraction API + the whole /wl board API.
- `gleaner/static/wl.html` — the board (single file, vanilla JS).
- `gleaner/recelo.py` + `tests/test_recelo.py` — Bradley-Terry/Plackett-Luce
  Worth-Elo scorer (Archivist port).
- `scripts/` — pipeline tooling (see watch-later.md for the run order).

## Keeping these docs honest

Global docs policy applies — update this file and `.claude/docs/*` in the same
change. **`.claude/docs/board-ui.md` specifically is a standing duty**: any
increment touching `gleaner/static/wl.html` must leave that file truthful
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
