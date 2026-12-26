# The YouTube extension (`extension/`): the button, the Watch Later sync and removals

Owner, 2026-12-25: "on a YouTube video I can click a button and this just generates the whole pipeline
and maybe display it underneath right above the comments." An unpacked Manifest V3 extension, no build step.

- **Same pipeline as a pasted link**: `POST /api/wl/run`, then `GET /api/wl/run` every 5 s, then
  `GET /api/wl/video` (one video as the board has it, plus its summary file). Nothing is asked before the click.
- **Only `background.js` talks to the server.** Its requests carry `Sec-Fetch-Site: none` because of
  `host_permissions`, so `_own_device` lets them in as it is. A fetch from `content.js` counts as YouTube's and gets
  a 403: don't loosen the lock for it. (YouTube's own scripts could still press its buttons and read the panel; accepted.)
- **Where the server is**: 127.0.0.1:7778, else `http://rundown`, which must land on an https `.ts.net` address. No settings.
- **`content.js` builds elements, never HTML strings**: summaries are model output about strangers' videos, on a signed-in page.
- `place()` runs twice a second because YouTube changes video without a page load and redraws its rows. Its anchors
  are `#top-row #owner` (button) and `#below ytd-comments#comments` (panel): look there first when YouTube changes its page.
- The board's rules on parts hold here too (board-ui.md "Parts worth watching"): only parts the server passed are
  buttons, and none show for `unnecessary` or `watch_whole`. The summary reader is a small copy of wl.html's: a
  change to the summary format touches both.
- **Your review** (owner, 2026-12-25: "more concise, no text input or anything"): Grade, Enjoy, Learn, Use, Summary
  (`watch_need`), How (`consumed_via`), Finish. No note, averages or explanations: don't add them. It stores what the
  board's form stores and follows its rules (board-ui.md "Your review"): nothing sent per tap; all of it at Finish, or on Hide,
  another video or leaving the tab; only touched fields; only Finish marks it done.
  A failed save says so in the form, or on the button once the form is gone, and goes up again at the next press or
  leaving. No timer: an old draft sent by itself wrote over a newer review from the board. How starts as "Read it": YouTube plays by itself, so playing says nothing here.
- A time button waits for an ad to end: the ad plays in the same `<video>`.

## Watch Later sync (`sync.js`, `rundown/wlsync.py`)

Owner (2026-12-25): a way to stay connected that isn't an exported cookie ("is fragile cookie really the best
approach"), then "Build the sync".
- A content script reads `/playlist?list=WL` same-origin, so the browser's own login does it: no cookie file, no new
  permission. It opens no video. It only runs while a YouTube tab is open; adds made on the phone come in then.
- Server-paced: `POST /api/wl/sync/due` says yes to one tab per 30 min. YouTube refusing (429/403) or a list that
  isn't this library's keeps it away 6 h, doubling to 48 h.
- It sends everything read so far; the server asks for another page (100) until it sees **10 held videos in a row**,
  and takes only the unknown ones above that run (a list too short for one must be at least half held; then all
  its unknown ones). Known limit: 10+ old videos saved again at once, above newer ones, hide the newer ones. Don't go back to "stop at the first known one" (an old video saved
  again sits on top) or "add every unknown id" (a test walked a 2,400-video list and queued all of it).
- Added oldest first, so a restart half way leaves no gap. They are saved.json entries with `listed` (when first
  read), which Clear out treats like grabbed ones. So does mark_left, unless the list it is given was copied before
  then: without that, an old `wl.txt` marks every synced video watched. The sync never removes anything.
- Needs the first grab (INSTALL.md, step 4) and YouTube's list sorted by date added, newest first.
- Continuation pages are signed with `SAPISIDHASH` from `document.cookie`. Only tested signed out; it runs only when
  more than about 90 videos are new at once.
- A failure shows on the board beside the video count, from `wl/sync.json`; so does 3 days without a good read
  (extension off or not reloaded).

## Removals (`sync.js` `clear()`)

Owner (2026-12-25): asked whether the extension ever removed watched videos, then "Build and test it".
- Only on arriving at `/playlist?list=WL` (the address is checked each second: YouTube changes page without loading).
- `GET /api/wl/leaving/next` lists the `confirmed` ids, asked again after each removal. For each, YouTube's `browse/edit_playlist` with
  `ACTION_REMOVE_VIDEO_BY_VIDEO_ID`, so no row has to be on screen. `POST /api/wl/leaving/done` only after
  `STATUS_SUCCEEDED`. Anything else leaves that one waiting and goes on; two in a row stops the run. Only a refusal
  is sent to the sync's error line. Refusals and the wrong-account quiet hold removals for hours.
- The open page keeps showing removed rows until reloaded.
- Known limits: it does not check which YouTube account is signed in beyond the wrong-account quiet; a video finished
  and graded before it was put on the list is removed on the next visit.

**Testing.** Load a copy with the port changed to 7779 in `background.js` and `manifest.json`, against a throwaway copy
of the app and `wl/`, in Playwright: `launch_persistent_context(channel="msedge", headless=True)` with `--load-extension`.
The owner has to press reload on the extension's card after a change, then reload any open YouTube tab.
For removals, answer `youtube.com` from `context.route` (a fake list page and `edit_playlist`): nothing real is
touched. A fake list the library doesn't hold trips the wrong-account quiet, so set `next` in `sync.json` far ahead.
For the sync, also patch `LIST` in `sync.js` to a public playlist (a channel's uploads, `UU...`), stub the transcript
fetch in the copy, and compare what was added with yt-dlp's listing of the same playlist.
