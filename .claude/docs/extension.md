# The YouTube button (`extension/`)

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

**Testing.** Load a copy with the port changed to 7779 in `background.js` and `manifest.json`, against a throwaway copy
of the app and `wl/`, in Playwright: `launch_persistent_context(channel="msedge", headless=True)` with `--load-extension`.
The owner has to press reload on the extension's card after a change.
