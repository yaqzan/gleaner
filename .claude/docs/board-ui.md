# /wl board conventions (gleaner/static/wl.html)

The product is called **Rundown** (owner, 2026-12-22). Only what people see says so: repo, CLI,
`GLEANER_*` settings, `gleaner-*` localStorage keys and services keep the old name until the cutover.

Single-file vanilla JS, light only. Design C, "the run sheet" (owner's pick, 2026-12-22): the
ranked list on the left, an always-open reader on the right. Below 900px the reader is a full-screen
sheet over the same list, with a Back button. One row markup for both; CSS decides the shape.

## Look

- Archivo (Google Fonts), condensed (`font-stretch:75%`) for the wordmark, numbers and titles.
- Ground #ECEEF0, ink #15171A, white reader, red #D41C1A. Red means S, "what the gist costs you" in
  the time bar, and the one main action. Don't spend it elsewhere.
- Square corners. The icon stays (owner), and its two halves are the glyphs: triangle = watch,
  shrinking lines = read.
- Plain words, sentence case, no emoji. "Done", not "consumed"; "Use", not "Utility". Data keys keep
  their old names (`consumed`, `interest`, `utility`, `watched`).

## Header, tabs, tools

- Tabs: All, Read (`ready`), Watch, Done (`consumed`), Compare, plus Backfill only while it has
  videos. Compare is a mode of Done with its own tab; its number is how many still need placing.
- One box for search and links. A YouTube link in it finds that video on any tab or filter, and
  always offers its transcript (`/?url=`). Enter on a link that isn't listed goes straight there.
- Tools row: count, sort, Filter. New controls go in Filter, not the header.
- Default sort is **Best first**: done videos sink, then grade, then score inside the grade. In Done,
  one axis at a time (Worth / Enjoy / Learn / Use / Claude) replaces the sort menu.

## Row

No. (position on screen), grade box, title + channel · age · flags, your time.

**Grade box**: colour and weight are the tier (S red, A ink, B ink outline, C and D grey outline).
The edge says who gave it; never mix the two up:
- **dashed** = a guess before reading. A small square on the corner = the user's own guess. It is a
  button that opens the guess picker.
- **solid** = Claude's grade after reading.
- **ringed** = the user's own verdict: `stage: post`, or a guess they later gave Enjoy/Learn/Use scores
  (a note or `watch_need` alone doesn't count). Always wins.

**A bare guess is not a verdict.** Once a gist exists, a guess the user made earlier steps aside for
Claude's grade in the box, the sort AND the grade filter, until they grade it for real. They used to
disagree (box showed Claude's, sort used the guess). The guess stays on file; see Server surface.

**Your time**: bar length = video length, full width = this list's 95th percentile (longer gets a
cut end, so one 11-hour stream doesn't flatten the rest). Readable: grey bar, red part = the gist's
`read_min`, "Read 3, not 14". Watch-type (`watch_need` essential or mode watch): solid ink, "Watch
31 min". No gist: grey, "14 min, no gist".

Flags in the meta line: `visual-heavy` only for the bottom ~15% wpm of this list (computed per load,
not a fixed cutoff); `gone` (private/deleted: no Watch button, no thumbnail because YouTube serves a
grey image for dead ids, left out of Watch, kept in Read); `likely watched` (`left: removed`, dropped
if the user puts it back).

## Reader

Title, facts, one bold line (`expect`), "Worth watching?" (`watch_need` + `watch_why` +
`verdict_note`), gist, three meters (Claude's guess for you until you score), "Score it yourself"
(closed unless there are scores). Foot, always visible: grade buttons and **Done, next one**.

- Selecting never needs a second click: any row opens the reader, gist or not. Videos without a gist
  show the pitch, a queue button and a transcript sample.
- Grade buttons save at once. Pressing the active one clears it.
- **Done, next one** saves `watched` + `consumed_via` + touched scores, then opens the next
  unfinished video in the order on screen. `consumed_via` is `watched` if Watch was pressed for that
  video in this browser, else `gisted`; the button and the score form both show it, the form changes it.
- **Not for me** (owner, 2026-12-22) hides an unfinished video everywhere, then opens the next one, with
  Undo for 8 seconds (or until another toast). It is `dropped: true` in ratings.json: not watched, not a grade, so it never reaches
  Compare. The "not for me" filter shows them, each with "Bring it back?"; a pasted link finds one too.
- Scores on an unfinished video are saved by Done; "Save scores" exists only on done ones (scores
  without `consumed_via` land in Backfill).
- Only touched score fields are sent. Fractions from dragging (3.5) match no button, so sending the
  whole form would wipe them.
- A failed save rolls back and says so in the foot; if they've moved on, it names the video there
  and at the top of the list. The Done lock is per video, so a slow save never swallows the next Done.
- The second half of a double click is ignored (it would undo the first).
- From 4 done videos, Done shows "Compare now" (anchors that video). The toast (shared with Undo) sits under the header: at the
  bottom it covered Done and Watch.
- A failed gist load is not cached.
- Re-renders after one video changes use `renderBoard({keep:true})`: holds scroll and depth.

## Drag to reorder (Done, under Enjoy / Learn / Use)

Press and hold, then move: a hold without movement is a slow click and must write nothing. The new value is the midpoint of the neighbours' (the values they are sorted by,
Claude's guess included). The list runs high to low: last place is `prev - 0.5`, first is
`next + 0.5` (it was the other way round, which stored a wrong score).

## Date format (fmtAge)

Counted in days: `today`, `Nd` (<1wk), `Nw` (<5wk), `Nmo` (<1y), `Ny`. The 7/35/365 edges keep every
bracket at 1 or more; calendar months gave "0mo", and a 12-month gate gives "0y".

## Compare mode (Worth-Elo input)

Blind cards (thumb, title, channel; no grades, they anchor). Rail left, pool right. Click = place;
Shift/Ctrl-click = tie with the OPEN group (grouping applies to the clicks you make, not the
last-placed item); drag to tie or insert; Backspace/S/Z. Auto-submit is an event with a synchronous
submit lock released only after the next set lands. The double-submit bug it prevents is in the
Archivist doc; never reintroduce it. Set priority: unplaced, then high sigma, then a 12% spot check.

## Server surface (gleaner/server.py)

`/api/wl/`: list (mtime-cached merge of all wl/ files incl. parsed gist RATINGS as `post{}` + wpm +
rec_elo), rate, eval, queue, gist, excerpt, rank-set, rank-set-result, rank-set-undo. Auth =
`X-API-Key` on the whole prefix. Gist parsing: LAST json fence wins; malformed file = no `post`,
never a 500.

- `rate` with `stage: post` over an earlier guess moves the guess to `pre_rating` /
  `pre_user_score` (first one wins, kept even when the verdict is cleared). The page sends `stage: post`
  with a clear too, so clearing a guess after reading files it. Guesses calibrate the
  pre-gist grades; test: `tests/test_ratings.py`.
- Setting `watched` clears `dropped`: a Done from a stale tab wins for good.
- `eval` with `watched: true` sets `stage: post` only when there is no rating: finishing a video
  doesn't turn a guess into a verdict.
- `post{}` carries `read_min` (body words / 230) and `saved_min` (from `duration_s`, added in
  `_wl_build_payload` on a copy, never on the cached dict) and optional `verdict_note`.

## Deploy + verify rules (for agents working here)

- wl.html + wl/ data = live on save (no restart). server.py = restart via
  controller (`Start-Process ... server.ps1 restart -Service <app service> -Wait`,
  NEVER piped). A page that needs a new server field goes in after the restart.
- Verify on a temp instance, port 7779 ONLY; kill it by PID; never touch
  7778 or its process tree.
- **No browser-pane verification in agents** (owner directive 2026-07-29 —
  the pane wedges under automation): verify mechanically — `node --check`
  the extracted script block, python import check, unit tests, API probes, and
  for behaviour the page in jsdom against a scratch copy on 7779 with the sample
  as a writable `wl/`. Visual QA is the owner's job.
- Production wl/ data files are live user data: never reset/bulk-modify;
  test writes on one old-era video, restored byte-exact; treat concurrent
  growth (summaries/, ratings.json) as normal during verification.
