# Watch-Later pipeline (wl/)

Backlog system over a watch-later corpus. Everything is file-state; every
stage is resumable and rerunnable.

## Data location (plug-and-play contract)

- `wl/` at the repo root is the owner's corpus and is gitignored wholesale
  (incl. taste.md + channels.md). `rundown/data.py` decides the board's root
  once at server start: `wl/` if it exists, else the read-only fictional
  sample in `examples/wl/` (8 videos, ids `sample000NN`).
- On the sample, every POST under `/api/wl/` returns 409 `sample_data`
  (middleware guard in server.py); `/api/health` reports `sample_data`.
- `rundown init` creates `wl/` with template taste/channels + empty stores;
  `init --sample` copies the whole sample. Never overwrites an existing `wl/`.
- Pipeline scripts use CWD-relative `wl/`: run them from the repo root.
- Never put real titles/channels/ids into `examples/` or tracked docs.

## Data files (wl/)

| File | Owner | Contents |
|---|---|---|
| index_enriched.csv | wlrun + infer_added | per-video extraction row: rank (1=newest add), status, title/channel/upload_date, words, wpm inputs, inferred_added, sought_out |
| transcripts/ excerpts/ | wlrun | full text + ~850-word samples |
| details/<id>.json | wlrun + edge_grab | timed lines, description, chapters, most-replayed curve, tags, counts (`rundown/details.py`). Fetched since 2026-12-22 only. `gist_input.py` reads the timed lines and chapters |
| tiers.csv | tiering batches + inherit | PRE-gist verdicts: grade S–D, mode watch/either/gist, score, reason, confidence (append-only, last row per id wins) |
| ratings.json | board | user ratings: rating, mode, stage (when the rating was given: pre = guess, post = verdict), watched, dropped ("Not for me"), user_score, pre_rating/pre_user_score (the guess a verdict replaced) |
| evals.json | board | post-gist evals: enjoyment/interest/utility (floats 1–5), watch_need, consumed_via watched/gisted/both, note |
| watch-whole.json | sweeps and the owner's rulings | `{id: why}`: watched whole or not at all (comedy, basketball footage). For summaries from before the verdict set `watch_whole`; the server reads both and then shows no parts |
| summaries/NNNN-<id>.md | gist agents | the gists; end with a RATINGS json fence (see gist.md contract) |
| gist-queue.json | curate_queue + board + skill | pending/done/skipped gist work |
| saved.json | rundown/saved.py | videos added one at a time (share button, pasted link, or the sync; `listed` = when read off YouTube's list), and which still owe a transcript |
| sync.json | rundown/wlsync.py | when the extension's next read of Watch Later is due, the last good one, why the last one failed |
| left.json | mark_left | videos no longer on the list: `removed` (owner took it off = watched) or `gone` (private/deleted) |
| shown.json, events.jsonl | rundown/shown.py | what the feed passed over (today's draw), and every showing, opening, finish and grade (what "For you" leans on) |
| leaving.json | board + scripts/leaving.py | videos the owner confirmed for removal from YouTube's list, kept there, or that are removed |
| tag-list.json | the owner's approved list (2026-12-24), by hand | shelf -> tag -> what it covers: the only tags there are, and the order of the Topics tab |
| tag-icons.json | by hand | tag -> `{icon, svg}`: what goes inside a 24x24 svg (Lucide, ISC), one per tag, for the watch page. A tag added to the list wants one here |
| tags.json | gist_write / by hand | video id -> its tags, main one first; `[]` = none fits. An entry is never written over |
| cleared.json | board | the owner's answer for a tag of old videos |
| pages/<name>.json | topic_page | topic pages; `pages/reading/` keeps what each transcript gave |
| rec-matches.jsonl + rec-elo.json | Compare mode | Worth-Elo pairwise history + fitted scores |
| anchors.md | analyze_ratings | user's own ratings as few-shot anchors for agents |

Also in wl/: `taste.md` (the rubric — grade=appeal, mode, datedness,
visual-necessity, already-known discount, fickle-human rule),
`channels.md` (per-channel priors incl. `assess=prior-only` = skip gist).

**Backups under `wl/`** (gitignored, from the 2026-12-23 rewrite): `summaries-old/` (July), `summaries-before-funnel3/`, `summaries-before-voice1/`,
`summaries-backup-20261223*/`, `ratings-before-*.json`, `evals-before-*.json`. Safe to delete once the owner is happy with what replaced them.

## Scripts (run order for a fresh corpus)

wlrun (sweep) → backfill_meta → infer_added → gen_worksheet →
inherit_priors (free channel-prior fill) → meta_prep + Haiku agents →
merge_meta → batch_prep/calib_prep + Sonnet agents (excerpt tiering) →
gist_write --new (summaries; `/gist-run` skill) → pilot_select/analyze_ratings as needed.

## Regrabbing the list

New adds come in by themselves through the extension (extension.md "Watch Later sync"). A regrab is for the first
import and for `mark_left.py`, which needs the whole list.

New saves go on top, so wl_rank (1 = newest) shifts. Before `wlrun` on a fresh
wl.txt, add the number of new videos to every existing wl_rank in index.csv, or
new and old rows share ranks. The phone can save a video at any moment and only the server's own lock guards the
index files: stop the `rundown` service while wlrun, backfill_meta, infer_added or an import runs, or a save (or half
the page) is lost without a word. Same reason: no second server on the live `wl/`. Then `python scripts/mark_left.py [--apply]`.

Owner rule (2026-12-22): a video that left the list was watched, unless YouTube
took it down, which is `gone` and not watched, or it was marked "Not for me"
(`dropped` in ratings.json), which is never watched. Both vanish from the list the same
way, so mark_left asks YouTube about each one. A half-loaded list would mark the
backlog watched, so it refuses when the oldest known video is missing (a short
load always loses that end; `--tail-ok` if it really is gone) or over 100 left at
once. An existing `watched` value is never changed, and a video that is re-added
loses only a mark this script made (`set_watched` in left.json).

## Saving one video from the phone

`GET /api/wl/save?url=` (`rundown/saved.py`) is what the iPhone Shortcut calls; it answers in words for the
notification. The video gets rank 1 in both index files (all others move down) with status `pending`, then one
background thread fetches the transcript (`ytdlp,api`, never the browser).
- A block means nobody asks YouTube for 6 h (`quiet_until`), and costs the video no try; other failures retry after 10 min, 1 h, 6 h, 24 h, since
  captions often come hours after an upload. A restart picks up what is owed.
- The summary follows as soon as the transcript is in (`saved.then`, set by the server; next section).
- These videos are only in Rundown, so `mark_left.py` skips everything in saved.json without `listed`. Don't drop
  that: a regrab would mark each of them watched.
- The page is left alone (owner, 2026-12-22: "It can remain at the bottom and our Claude runs can basically gist
  it"): a new one sits low in Best first until its summary gives it a grade.

## Pasted links, end to end

Owner (2026-12-23): handing over a transcript to paste into Claude "is the old funnel"; a link runs all the way through.
- `POST /api/wl/run` (from either page, `static/jobs.js`) **answers at once** (owner, 2026-12-24); never fetch in the
  request again. Behind it `rundown/summarize.py` gets the transcript unless wl/ has it (`ask`: the whole strategy chain,
  one video at a time), `saved.keep` puts the video on the list, and one background thread runs `gist_write.py --apply <id>`
  (its output goes to `wl/gist-write.log`). `GET /api/wl/run?id=a&id=b` says how each is doing: `fetching`, `writing`,
  `done`, `failed` with why, or `none`. One call for all of them, or a few pastes would use up the rate limit.
- `/?url=` runs by itself, except when another website sent the visit (owner, 2026-12-23): `GET /` redirects that to
  `&ask=1` (by `Sec-Fetch-Site`) and the page waits for a click. The page only self-runs at the path `/`, so
  `/static/index.html` can't skip the check.
- A video new to the list goes into saved.json too (same `mark_left.py` reason as above); one from a grab does not.
- What a restart drops, the page asks for again when it is next open; a saved video is also picked up by the 5:30 task.
  Claude being down shows on the row, with "Try again".

## Summaries (`scripts/gist_write.py`)

The funnel (2026-12-23). `--saved` (the catch-up, daily 5:30 "Rundown Gists" task, `ops/windows/install-gist-task.ps1`), `--new N`,
`--redo N` or ids; dry run without `--apply`. **Every writing run also tags** (`tag_videos`, owner 2026-12-24):
videos with no entry in `tags.json` get every tag of `tag-list.json` that fits, by title, channel and subtitle, sonnet, 150
a call, the newest 300 at most, so a paste or share is tagged with its summary and everything else at 5:30. It runs after
the summaries and never writes over an entry (`tests/test_tags.py`), so tags changed by hand stay; delete a video's line
(if it is the last one, the comma above it too: a file that doesn't parse shows no tags and stops tagging) to have it
tagged again. `--tags --apply` tags everything untagged (the library took 71 s). A new tag in the list reaches
only videos tagged after it. **To give the library a tag added later** (done once, 2026-12-25): back up `tags.json`,
judge each video on its summary and what is known of the channel, not on keywords (a short line each first, the full
summary for the likely ones, then channel and title again for the rest), and only append to entries, so the first tag
stays put. Give it an icon in `tag-icons.json`. `topics.json`, `topics-none.json` and `areas.json` are the one-topic scheme this replaced:
nothing reads them.

Per video, all through `claude -p` with no settings, no MCP and an empty folder:

| Step | Model | Prompt (`rundown/prompts/`) |
|---|---|---|
| Write the summary | Opus 4.6 | `summary.md`, `{words}` from the transcript's length |
| Check it against the transcript, fix misheard names | Sonnet | `CHECK` in the script; code swaps the quotes |
| Worth watching, scores, does the title deliver | Opus | `verdict.md` + taste.md + channels.md + cover and three frames |
| Parts worth seeing (skipped when `unnecessary`; none is a fine answer) | Opus | `parts.md` + `watch_why`, cover and frames |
| One paragraph from beyond the video | Opus 4.6, web search | `take.md`, sources listed, may be empty |
| The line under the title (`expect`) | Opus | `subtitle.md`, ten videos per call so no two are alike |
| A headline over that paragraph | Opus, then Sonnet checks it (about 1 in 50 overreached) | `headline.md`, twenty per call; `--heads` writes any that are missing |

- **The briefs and models were chosen by the owner in 14 blind rounds** (log: `wl/prose/style.md`, texts in `wl/prose/r*`).
  Keep them short and don't add a rule per complaint: at over 6,000 words of rules the owner called the result "so poorly
  written". AI judges are no guide to their taste: they preferred that version 35 to 5.
- **The presenter tells it** (`voice: 1`; owner, 2026-12-24, after a side-by-side on five videos,
  `wl/prose/voice1/`): the summary is first person, except that an interview
  (asked and answered, or a host with a guest) is told in the third person (owner, 2026-12-25); the extra paragraph is about the point the video makes, not a
  name it passes. Summaries without `voice` are the older third-person ones.
- **Older ones move into that voice with `scripts/gist_voice.py`** (`--next N` or ids, dry run without `--apply`): Haiku settles
  who speaks and returns small edits (`voice-edit.md`), Opus reads old and new whole and returns fixes (`voice-read.md`), code
  makes the changes, so the writing the owner likes stays. Interviews, and videos where nobody speaks to the viewer, keep
  their words. A line that is the summary writer's own opinion of the video is cut (one at most, about 7 in 100 pages; owner, 2026-12-25). The old page is in
  `wl/summaries-before-voice1/`, every change in `wl/voice-log.jsonl`. To undo one, copy the old page back: `--next` then leaves it alone. $0.045 a video; about 2 in 100 have a
  slip. Tested and no better: a second reader, more effort, Opus for every step (`wl/prose/voice1/`). It sets
  `DISABLE_PROMPT_CACHING`: `claude -p` otherwise pays double for prompts sent once.
- `funnel: 3` in the RATINGS json marks these. `--redo` replaces lower ones and keeps the old file in
  `wl/summaries-before-funnel3/` (July's are in `wl/summaries-old/`). Nothing else overwrites a summary.
- Older transcripts have no times: they are worked out from each word's place (213 videos with known times: 7 s off in
  the middle case, 14 s for 90% of lines, 42 s in the worst tenth), and parts start 5 s early.
- **Grades are relative**: `--grades` ranks all `reader_score`s and sets the letters (S 7%, A 25, B 40, C 20, D 8);
  new ones use the saved cut-offs. The owner's July ratings are not a target: mostly guesses, and they don't remember them.
- Worth watching is judged from pictures too (owner: "suggest when a video is worth watching over just reading"): the
  frames are `i.ytimg.com/vi/<id>/hq1-3.jpg`, not behind the bot check.
- Claude being down costs a video no try; three unusable answers and it waits for a person (`wl/gist-tries.json`).
- Editing a summary in place doesn't refresh its verdict on the board (the cache goes by the folder's time): add and
  remove any file in `wl/summaries/` afterwards.

## Transcripts through a signed-out browser (when wlrun is blocked)

**Never open videos in the owner's signed-in browser to read them** (owner, 2026-12-23): it fills their watch history
and shapes their recommendations. The 216 of 2026-12-22 were read that way, before the rule. `edge-grab.js` refuses a signed-in
page, `ytdlp.py` sends no cookies, and the signed-in Edge opens only the Watch Later list page.

- `python scripts/edge_grab.py run -n 25` opens a hidden Edge of its own with no account, reads the transcript panel (15-35 s
  between videos) and stores each result as `wl/edge/<id>.json`, with description, chapters and the most-replayed curve.
- Any `STOPPED`: leave it for hours. Never solve a captcha, never retry straight away.
- Then `edge_grab.py import`, check each `look:` line (cut short, odd language, unavailable), `--apply`, `backfill_meta.py`,
  `infer_added.py`. After "no clean transcript" the late text can land in the NEXT video (it happened): retry the failed
  ones first, a `same transcript as` refusal then names the wrong one. Delete its `wl/edge/<id>.json` and read it again.
- Phone saves: after a block the next try is the same kind of browser's (`saved.py`, `blocked`), then they take turns.
- A signed-out browser can't read age-restricted videos. Those stay without a summary.

## Taking videos off YouTube's list

YouTube's API can't reach Watch Later, so it happens in the owner's signed-in browser. It opens no video, so nothing lands
in the history. Finishing and grading a video approves it; "Not for me" or no grade needs Remove on the Clear out tab (`wl/leaving.json`; board-ui.md). The extension removes them
when they next open their Watch Later (extension.md "Removals"). `python scripts/leaving.py` shows what waits.
Without the extension, and only with the owner's OK for that run:
1. Open youtube.com/playlist?list=WL in their Edge, paste `scripts/wl-remove.js`, `rundownRemove.run([ids], true)` for a dry
   run, then without `true`. Each click is checked against YouTube's own data: this row, this list, removal.
2. `python scripts/leaving.py done <rundownRemove.removed>`, never `.missing`: a half-loaded page looks the same. Copy the
   list on the same visit, after removing; `mark_left.py` settles the missing ones.
`mark_left.py` skips what we removed; one the owner puts back on YouTube's list needs its entry deleted from `leaving.json`.

## Topic pages (`scripts/topic_page.py`)

One page for a whole topic (`wl/pages/<name>.json`, the Topics tab): each game, book or tool, which of the owner's videos named it
and what each said, split by whether they own it. Board games was the first (2026-12-23); its command is in the script's help.
Which video said what comes from the reading, never from the joining step.

## Gist system (Phase 4)

- Prompt contract: `rundown/prompts/gist.md`. Output sections TITLE → WATCH
  VERDICT → GIST → TAKEAWAYS → CREDIBILITY → VISUALS AUDIT → CLAUDE'S TAKE →
  RATINGS json (watch_parts, claude_interest 1–5, claude_score 0–100, predicted_user
  E/I/U, post_grade, post_mode, watch_need + watch_why, watch_whole, expect, purpose,
  visual_reconstructible, confidence).
- **post supplants pre**: once a gist exists its verdicts replace tiers.csv
  values everywhere (the first guess is in the grade box tooltip).
- `/gist-run` skill: runs `gist_write.py` over many videos, then the grades.

## Calibration principles (do not regress)

- PRE-gist grade = predicted APPEAL (user's own pre-ratings are the
  reference, knowingly clickbait-gameable). Substance authority = POST-gist.
- User's verdict/eval always wins display (a bare guess from before the gist steps
  aside for Claude's grade, board-ui.md "Row"); Claude's stays as its own track —
  never blend the two, the mapping between them IS the product.
- **The July ratings are gone** (owner, 2026-12-23: "I have no idea where \"my\" ratings came from but lets clear that out"). They
  were quick guesses from titles, made in one sitting on 2026-07-27 to calibrate the first version: 231 grades, 111 read/watch picks and the
  scores of four videos never finished. Kept only in `wl/ratings-before-audit-20261223.json` and `wl/evals-before-july-cleared-20261223.json`.
  Don't calibrate against them. `taste.md`, `channels.md` and `anchors.md` still carry corrections drawn from them.
- User evals are suggestions from a self-described fickle human: single
  outliers don't move the model, repeated signals do.
- Everything on the list passed the user's interest bar once: grade asks
  "how interesting", never "whether". Not wanting it is `dropped` ("Not for me"),
  never a low grade; the gist queue passes over those. `taste-mismatch` is rare.

## Worth-Elo engine

- `rundown/recelo.py`: batch Bradley-Terry MAP + Plackett-Luce set
  decomposition, sigma posterior, priors seeded from evals→predictions→bands
  on an 800–1200 ladder (PRIOR_SD 0.6 logit). NEVER score a ranking set's
  stored pairs as independent duels — see `recelo.py`'s docstring for why.
- Endpoints: GET /api/wl/rank-set (consumed-only pool, uncertainty-anchored,
  boundary-bias 0.65, ±1 band fence), POST rank-set-result (C(n,2) rows,
  full-history refit), POST rank-set-undo (drops whole set).
- Placement-first flow: consumed videos need no hand scores — comparisons
  place them; E/L/U taps are optional dimension signal.

## Rec-curve plan (staged)

Stage 0: unification re-pass over legacy gists (claude_score +
predicted_user_score 0–100 for all, gist-only reads). Stage 1: zero-token
script — calibrate predictions vs evals, percentile-normalize, quantile
tiers → wl/rec.csv. Stage 2 optional: strict-rank tournament over the head.
Stage 3: rerun stage 1 on schedule. Elo posterior supersedes forced
quantiles wherever comparison coverage exists.
