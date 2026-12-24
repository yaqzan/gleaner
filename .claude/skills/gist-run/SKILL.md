---
name: gist-run
description: Write the missing Watch Later summaries, or redo old ones, with scripts/gist_write.py. Use when the user invokes /gist-run or asks to write, run, continue or redo summaries.
---

# gist-run

`scripts/gist_write.py` does the work: it writes, checks, judges and names every summary itself,
through `claude -p`. Don't write summaries with subagents. Pasted and shared links are done on arrival (the daily
"Rundown Gists" task catches misses); this is for everything else.

1. See what it would do (a dry run): `.venv/Scripts/python.exe scripts/gist_write.py --new 9999`,
   or `--redo 9999` for summaries made before the current steps, or the ids the owner names.
   About 300 videos an hour, and about 1.6% of the weekly limit per 100. Say both before a big run.
2. Run it in the background with `--apply`, its output appended to a log in `wl/`.
3. Exit code 3 means the usage limit was hit or Claude is down. Nothing is lost: run the same command
   again after the reset. Exit code 1 means some videos failed: read the `FAILED` lines.
4. After a run of 100 or more: `--grades --apply`, which grades every summary against the others. Then
   add and remove a file in `wl/summaries/` so the board rereads them.
5. Look through the `NOT FIXED` lines in the log: corrections the script couldn't place.

Never edit `wl/ratings.json`, `wl/evals.json`, `wl/tiers.csv` or the index files here. The steps and the
briefs are described in `.claude/docs/watch-later.md`, "Summaries".
