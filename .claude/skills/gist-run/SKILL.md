---
name: gist-run
description: Run the Watch Later gist queue - schedules its own 5-hour rate-limit wake-up, then iteratively generates Phase-4 gists from wl/gist-queue.json, auto-refilling from the eligible backlog via curate_queue.py whenever it drains, until the whole backlog is exhausted or the session is rate-limited. Use when the user invokes /gist-run or asks to run/continue the gist queue.
---

# gist-run — iterative Phase-4 gisting

Runs the gist queue for the Rundown Watch Later pipeline (cwd = the repo
root; `<repo>` below means its absolute path). All state lives in files, so this is fully
resumable: if the session halts (rate limit, crash), invoking /gist-run
again — or the scheduled "continue" — picks up exactly where it stopped.

## Step 0 — rate-limit wake-up (FIRST, before any gisting)

This session will likely hit the 5-hour usage window mid-run. Before
processing, create a ONE-TIME scheduled task ~5 hours 10 minutes out that
sends the message "continue" to THIS session (schedule skill /
scheduled-tasks MCP). If no scheduler is available, tell the user they must
send "continue" manually after the limit resets, then proceed anyway. Don't
recreate the wake-up on a resumed run if one is already pending (check
existing scheduled tasks first).

## Step 1 — the loop

Repeat until the backlog is truly exhausted:

1. `& .venv\Scripts\python.exe scripts\gist_queue.py next` -> JSON of the
   next pending video, or NONE. On NONE, auto-refill before concluding
   anything is done:
   a. Run `& .venv\Scripts\python.exe scripts\curate_queue.py`. Rewrites
      wl\gist-queue.json with up to the next 50 eligible, not-yet-gisted
      candidates (its own criteria — runtime, mode, grade, diversity caps —
      unchanged, no need to inspect them here).
   b. Read its "queued: N" output. If N > 0, print one line noting the
      refill size, then go back to `next` and keep looping.
   c. If N == 0, the entire eligible backlog is exhausted (not just this
      batch) — go to Step 2.
   An empty queue is a normal mid-run event, not a stopping condition —
   only a zero-candidate refill ends the run.
2. `& .venv\Scripts\python.exe scripts\gist_input.py <video_id>` -> prints
   the input bundle path (wl\gistq\input-<rank>-<id>.txt). If it errors (no
   transcript), run `gist_queue.py skip <id> "no transcript"` and loop.
3. Spawn ONE subagent (Task/Agent tool, model sonnet) with exactly this
   prompt, substituting the paths:

   > You are producing a Phase-4 gist + post-verdict for ONE Watch Later
   > video. Step 1: make ALL FOUR Read calls in ONE message (parallel):
   > <repo>\rundown\prompts\gist.md (your complete output
   > instructions - follow them EXACTLY, every section in order, including
   > the expect, watch_why and watch_parts keys in RATINGS),
   > <repo>\wl\taste.md, <repo>\wl\channels.md,
   > and <the input bundle path> (metadata header + full transcript).
   > Step 2: Write the complete gist markdown to
   > <repo>\wl\summaries\<rank4>-<video_id>.md
   > (rank4 = the 4-digit rank from the input filename).
   > Step 3: final message = ONLY the RATINGS json object on one line.

4. On success (agent returned valid json + the summary file exists):
   `gist_queue.py done <id>`. It prints the parts to watch; on `NOT SHOWN` tell the
   same agent what was wrong and let it fix the file once. On agent failure: retry once; twice-failed ->
   `gist_queue.py skip <id> "<short reason>"`.
5. Every 5 completions, print one progress line (done/pending counts from
   `gist_queue.py stats`). Keep narration minimal — the gists are the
   product.

Run subagents ONE AT A TIME (sequential, not parallel) — steadier on the
usage window, keeps queue state simple.

## Step 2 — wrap up

Reached only once curate_queue.py reports 0 refillable candidates — the
entire eligible backlog is gisted. Print final stats (`gist_queue.py
stats`), note any skipped ids with reasons, and remind the user: gists are
live on the board immediately (/wl - Reading tab, sparkle
chip); evaluating a few in the gist panel keeps tuning the engine. Cancel
any still-pending wake-up task — the backlog is genuinely exhausted.

## Rules

- Never modify wl/tiers.csv, wl/ratings.json, wl/evals.json, or index CSVs.
- Never touch the production server on port 7778; summaries appear on the
  board automatically (mtime-cached reads).
- The queue file may gain user-forced entries (added_by "user", inserted at
  the front) while you run — always take `next` fresh from the script,
  never cache the list.
- If the user interrupts with new instructions mid-run, finish the current
  video, apply their instructions, continue.
