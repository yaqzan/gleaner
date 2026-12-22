# /wl board conventions (gleaner/static/wl.html)

Single-file vanilla JS. One adaptive surface: list rows <900px, grid >=900px.
Top bar is exactly: wordmark · search · preset pills (Ready to read / Watch
picks / Consumed / All / conditional Backfill) · one sort dropdown · ⚙ Filters
(popover desktop, bottom sheet mobile; badge + removable summary strip when
active). New controls go in Filters, not the bar.

## Tile state machine (information grows with knowledge)

- **Provisional** (no gist): ghost gem = same plaque size/position/shadow as
  a verdict gem but a hollow shell (transparent interior, tier-colored
  border, muted letter — empty vs filled is the provenance signal, not
  size). Tappable → S–D popover; a user edit keeps the shell material + a
  small amber tick (estimates never look official).
- **Gisted**: card tap opens the gist; ▶+duration badge on thumb → YouTube.
  Trading-card corner gem (protruding, tier-scaled: S gold+shine → D rust)
  shows post_grade — user letter wins, Claude's shows in tooltip. Four
  sibling score pills, one line (Claude terracotta #D97757, Enjoy warm rose,
  Learn cool sky-blue, Utility sage/olive; icon+number in one bordered pill
  each) — full identity-color brightness in every state, predicted or
  user-actual; the ivory locked ring alone marks "rated by me" (no dim/ghost
  interior state — removed increment 23). The old 5-segment meters are
  tiles-only retired; still live unchanged in the scorecard modal
  (`statBlockHTML`). Description can wrap to 4 clamped lines (was 1 — freed
  by meters leaving tiles). wpm on tiles: nothing by default, except a
  single "visual-heavy" flag when a video's wpm is in the bottom ~15th
  percentile of the corpus (computed client-side per load, not a fixed
  cutoff). Watch-need badge: essential/adds only — "unnecessary" is never a
  badge, its absence IS the signal. Time-saved ("saves 13m", from server
  `read_min`/`saved_min`) sits on the channel·date-delta meta line right
  after the delta, omitted when watch_need is essential or nothing to
  salvage.
  Mobile row layout (increment 24): thumb LEFT; title/meta(+saves)/chips/
  description all in the RIGHT column (description shares the title's left
  edge, not full tile width); the four pills are their own full-width row
  at the very bottom, below both columns.
- **Evaluated/consumed**: pills go solid + locked-ring; corner gem keeps its
  tier fill (never flattens to amber) plus the locked ring; dimmed out of
  active queues, lives under Consumed.

- **Left the list** (`left` from the API, wl/left.json): `removed` reads as
  consumed plus a "likely watched" chip on the meta line, dropped if the user
  un-marks consumed. `gone` (private/deleted) is dimmed with a red "gone" chip
  and "gone" in place of the thumbnail (YouTube serves a grey image for dead
  ids, so onerror never fires). No Watch button or play badge, tap shows
  details, left out of Watch picks but kept in Ready to read: the gist still
  works. Filter chip `gone`, state group.

### Divider-gap bug — three layers, don't re-break

Symptom: dead vertical gap above/below tile content, worse at ~500-900px.
Root causes and fixes, all still load-bearing:
1. `align-items:stretch` (the flex default) + a stale `justify-content:
   center` on `.rrow-top`'s children (increment 25 fix: both `.rrow-media`
   and `.rrow-info` now use `justify-content:flex-start`, packed to their
   own top — CSS alone cannot fix this class since two independent columns
   can't agree on a height).
2. An uncapped 42%-width thumbnail at ~500-900px grows taller than the text
   column, and row height follows the tallest child. Fixed by
   `.rrow-media { width: min(42%, 200px) }` — the thumb is an identity
   marker, capped on purpose. Don't uncap it.
3. `equalizeRows()` in wl.html: render-time thumb-shrink toward the text
   column's height (aspect-true, 96px-tall floor), called from
   `renderBoardMore` + debounced resize; when the floor engages the row
   gets `.rrow-centered` so the residual splits symmetrically.
   Measured: 55px → max 17px symmetric at 693px, 8px flat at 375px.

Given `align-items:flex-start` on `.rrow-top` holding, `.rrow`'s own
`gap:8px` is the entire description-to-divider distance and
`.rrow-pills`'s `padding-top:8px` is the entire divider-to-pills distance —
both already under the 10px ceiling by construction. If the gap reappears,
fix `align-items`/`justify-content` on `.rrow-top`/`.rrow-info` again, not
these two padding numbers.

## Materials legend (provenance at a glance)

Fill vs. shell vs. ring — never conflated:
- **hollow shell** (transparent interior, tier-colored border) = pre-gist
  estimate, unread.
- **filled, protruding** (tier gradient/color fill) = Claude's post-read
  verdict.
- **filled + warm-ivory (#EEECE2) locked ring** = the user's own verdict,
  once consumed/evaluated (always wins display). Same tier fill as a Claude
  verdict — only the ring changes, never a flat amber swap. Applies to the
  corner gem and to any tile pill with a real user rating behind it.

Implementation note (increment 23, two real bugs): a plain CSS `border`
does not trace a `clip-path` polygon (borders draw perpendicular to the
element's rectangular edges, not the clip path's angled ones — comes out
uneven on a pentagon), and a `::before` with negative z-index does not sit
behind its own element's background (an element's own background always
paints before its children/pseudo, per spec, regardless of z-index). Fix:
a genuine wrapper ancestor (`.cornergem-lockring`, built by `cornerGemHTML`
only for the locked case) — a same-polygon shape 5px larger, ring-colored,
with the real `.cornergem` nested inside (centered, 2.5px inset); ordinary
DOM paint order does the rest. Pills don't need this (not clip-path'd — a
plain `box-shadow` ring is correct there).

## Eval + placement flow

Scorecard (desktop: centered modal, header band <=140px, gist owns >=70%
height; mobile: drawer): metadata band → markdown → collapsed-by-default
optional E/L/U → dual save **Watched | Gisted** (both set `watched:true` +
stage post; `consumed_via` records which) → modal auto-closes, tile leaves
the queue → optional "Place it now ⚔" toast → Compare. Metadata band keeps
the full wpm readout (tiles don't) plus, when present, the time-saved stat
("3m read · saves 13m") and an optional one-line `verdict_note` (accent
italic, own line — only on gists written after WATCH VERDICT prose was
retired in favor of this structured key).

## Date-delta format (fmtAge, wl.html)

Day-counted ladder, not calendar-month math (calendar-month produced a
useless "0mo" for anything uploaded in the last ~30 days): `today` (0d) →
`Nd` (<1wk) → `Nw` (<5wk) → `Nmo` (<1y) → `Ny`. Bracket boundaries
(7/35/365 days) are chosen so the smallest value in its bracket still
floors to >=1. Edge case: day 364 shows "12mo" not "1y" — the year gate is
an exact 365-day boundary, not `months>=12` (a month-based gate produces a
worse "0y" bug at the doorstep of a year). Applies everywhere a delta
shows: tile meta lines, scorecard band.

## Compare mode (Worth-Elo input; Consumed studio)

Blind cards (thumb+title+channel only — no scores, anchoring). Rail
left/pool right (desktop). Click=place; Shift/Ctrl-click=tie with the OPEN
group (grouping applies to the clicks you make, not the last-placed item);
drag to tie/insert; Backspace/S/Z. Auto-submit is an event with a
synchronous submitLock released only after the next set lands — the
double-submit render-effect bug is documented in the Archivist doc; never
reintroduce it. Set selection priority: unplaced → high-sigma → 12%
spot-check trickle (priority steering, not sigma-only).

## Server surface (gleaner/server.py)

`/api/wl/`: list (mtime-cached merge of all wl/ files incl. parsed gist
RATINGS as `post{}` + wpm + rec_elo), rate, eval, queue, gist, excerpt,
rank-set, rank-set-result, rank-set-undo. Auth = `X-API-Key` on the whole
`/api/wl` prefix. Gist parsing: LAST json fence wins (marathon artifact
tolerance); malformed file → post absent, never a 500.

`post{}` also carries `read_min` (gist body word count / 230, computed once
in `_wl_parse_gist_post`, cached with the rest of `post{}`) and `saved_min`
(`round(duration_s/60) - read_min`, finished separately in
`_wl_build_payload` since that function, not the gist parser, is where a
video's `duration_s` is in scope; always a copy of the cached post dict,
never a mutation) and optional `verdict_note` (from RATINGS json, None on
gists predating that key).

## Deploy + verify rules (for agents working here)

- wl.html + wl/ data = live on save (no restart). server.py = restart via
  controller (`Start-Process ... server.ps1 restart -Service <app service> -Wait`,
  NEVER piped).
- Verify on a temp instance, port 7779 ONLY; kill it by PID; never touch
  7778 or its process tree.
- **No browser-pane verification in agents** (owner directive 2026-07-29 —
  the pane wedges under automation): verify mechanically — `node --check`
  the extracted script block, python import check, unit tests, and API
  probes with curl/Invoke-RestMethod. Visual QA is the owner's job.
- Production wl/ data files are live user data: never reset/bulk-modify;
  test writes on one old-era video, restored byte-exact; treat concurrent
  growth (summaries/, ratings.json) as normal during verification.
