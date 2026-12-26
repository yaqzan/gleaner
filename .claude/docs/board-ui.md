# /wl board conventions (rundown/static/wl.html)

Single-file vanilla JS, dark only. **Two views over one list** (owner's pick, 2026-12-22): the
**home feed**, a full-width wall of cards with nothing beside it, and the **watch page** that a click
opens. `body.reading` is the switch; one row markup serves both and CSS decides the shape.

**Design for the owner's three screens** (desktop, laptop, phone: sizes in their global `docs/displays.md`). The desktop
is very wide, so a column narrower than what it sits under or in must be centred, never left to hug the left edge
(owner, 2026-12-23): the gist under the player, Done's drag list with its tools row.

- **Feed:** thumbnail with the reading time and length on it, grade box where YouTube puts the channel picture. Nothing is
  open until you click. Below 620px the pictures run edge to edge.
- **Watch page (1600px and up, the desktop):** the player with the gist under it on the left, the same list is "Up next" on
  the right and keeps the open video in sight. Below 900px it covers the screen.
- **Watch page, 900-1599px (the laptop)** (owner, 2026-12-25: the player was "tiny"; "primarily the video", "don't narrow
  any of those panes"; "title and subtitle in view without scrolling"; then, on a centred video over edge-to-edge
  columns, "jarring", "more seamless"): a theater layout. The player sits centred on a black stage the width of the
  page, with the parts bar on it as the video's timeline: thin, the player's width, to scale, times on hover (owner,
  picking mock-up "A": the bar was "not really represented along the same video line"). Under the stage the title,
  sub-title and gist (left) and Up next (right, same widths as before) start
  together. The player is as tall as leaves the title and sub-title on the first screen (`--under`, measured from
  `#readHead`, which `placeHead` moves them into). Back is an icon on the stage, and "n of m" is not shown. `.reader` and
  `.readscroll` are `display: contents` there so the iframe never moves in the DOM. The page scrolls; Up next pins to the top
  and scrolls by itself, so anything that moves "the list" or "the reader" uses `listEl()` / the window when
  `STACKED_MQ` matches. The CSS query and `STACKED_MQ` change together.
- **Leaving:** Back button, Escape, browser Back or a phone swipe, all to the same scroll position (`feedY`).
  Any tab, Compare or a new search leaves it too. It costs one history entry (`history.state.watch`)
  however many videos you go through, so one Back is always the list; a reload stays on the video.
  `goingBack` covers the gap before our own `history.back()` lands: don't remove it, a quick
  close-then-open (or Enter on a pasted link) would shut the video just opened.
- **The real YouTube player** (owner, 2026-12-22) sits on top of the gist. It never starts by itself. It is
  sized by width only, always 16:9: a height cap put black bars in it (owner complained). On the desktop the video is as big as fits
  under the header with its title still in view (`--around` = everything else on screen). Up next takes what is
  left, 400-560px, and its pictures grow with it (owner on an empty gap there: "such a waste of space"). It lives
  outside `#readText`: redrawing an iframe restarts it, and saving a score redraws the text. Leaving the page
  empties it, which is what stops the sound. YouTube refuses to play without a referrer: keep the
  iframe's `referrerpolicy`. While the player has the keyboard, Escape goes to YouTube, not to us.
- **Our picture until it plays** (owner, 2026-12-25: the embed's own was "so blurry"): `posterEl` lays YouTube's
  1280x720 thumbnail (smaller ones if a video has none) and a play button over the iframe with `pointer-events: none`, so
  the click is still a real one inside YouTube's frame (no autoplay rules to fight). It goes on the first "playing" report,
  or 1.5 s after focus moves into the frame. Don't turn it into a button that sends `playVideo`: phones block that.
- **Parts worth watching** (owner, 2026-12-22): when a gist names them (`watch_parts`), a bar
  under the player shows the whole video with those parts lit (no summary line under it: owner, 2026-12-25, "unnecessary";
  the part's reason shows once it plays), and the same ranges in the gist text are buttons. A click
  plays the part and pauses at its end (`followPart`, from the player's own time reports). Playing a part doesn't count as
  watching; playing on past it does. The server drops parts outside the video, overlapping or over half of it
  (`rundown/gistparts.py`), and a range in the text without a part stays plain text. The card only lights both numbers.
  **Nothing to see, nothing to play** (owner, 2026-12-24: "we should only include what is actually worth seeing"): a
  video whose `watch_need` is `unnecessary` shows no bar, no rows and no stills, whatever its file lists.
  **All of it** (owner, 2026-12-24, on a comedy skit: "you have to see all of it"): `watch_whole` videos keep the summary
  and stills but show no bar and no rows, say "Watch it · All of it" and count as watch in the mode filters. A note or
  reason written for another verdict is dropped (`server.py`).
- Done's Enjoy / Learn / Use axes show a **single-column list**, not cards: dragging needs one column.

## Look

- YouTube-like: Roboto, pills and rounded cards. Archivo condensed is only the wordmark.
- All colours are tokens in `:root`, so a tint is one block. **Warm** (default) or **YouTube grey**
  (`data-tint=grey`), switched by the flame in the header (filled = warm), kept in `rundown-tint` and applied by a script in
  the head before the first paint. The paste page (`index.html`) follows the same setting with the
  same token values: change both files together. No light mode (owner: "bright mode sucks").
- Red means S and the paste page's main button. Don't
  spend it elsewhere. Red text uses `--red-text`; `--red` is too dark to read on these grounds.
- Thumbnails are dimmed (`brightness(.88)`, done ones `.55`). `hqdefault` everywhere because it always exists.
- The icon stays (owner), and its shrinking lines are the "read" glyph on the queue button.
- Plain words, sentence case, no emoji. "Done", not "consumed"; "Use", not "Utility". Data keys keep
  their old names (`consumed`, `interest`, `utility`, `watched`).

## Header, tabs, tools

- **The header scrolls with the page** (owner, 2026-12-25: "keep it there, but just don't make it always on top"), on
  every screen. Nothing pins below it: sticky things pin to the top edge, the desktop reader and (above the phone)
  the toast follow what is still showing of it (`--above`), and the phone keeps a strip behind the clock.
- **The logo is home** (owner, 2026-12-24: "like youtube homepage"), here and on the paste page: `/wl?home`, the
  whole feed from the top, whatever tab or video you were on. A plain reload or the home-screen icon keeps the tab, not
  Read or Watch. **The feed has no tab of its own** (owner, 2026-12-26: "the All tab at the top should just be removed ...
  the Rundown icon beside it is going to represent that"): on it, no tab is underlined.
- **Compact header** (owner, 2026-12-24, on two rows of boxy pills and a phone strip cut off at both ends: "that looks
  awful ... use best practices for ux and also be space optimal"). Tabs are words with a bar under the open one, no
  boxes; a topic page's sections use the same `.tab`. **One row from 1100px** (logo, tabs, search; narrower, the search box
  became a stub). On a phone (below 620px) the logo loses its wordmark and the tabs sit together at the left, each count
  small and raised beside its word (a floating badge covered it). Nothing moved to the bottom.
- Tabs: Done (`consumed`; its number is how many wait for "Remove" or "Keep there"), Topics (once videos have
  topics), plus Backfill only while it has videos. Compare is a mode of Done, opened by a button in Done's tools row
  ("Compare (n)": how many still need placing); the Done tab leaves it.
- One box for search and links. A YouTube link in it finds that video on any tab or filter, and offers
  "Summarize it" (queued on the spot), or "Get its transcript" (`/?url=&only=transcript`) once it has a summary.
- **A pasted link goes at once** (owner, 2026-12-23: "there's nothing else to do with that paste"), here and on the
  paste page, after checking it is a YouTube link (`youtubeIdIn`, one copy in each page). On the board a pasted
  listed video with a summary opens, anything else is queued; Enter opens any listed video.
- **Queueing never makes you wait** (owner, 2026-12-24: "optimistic load like it was queued instantly and I can proceed
  while the background sets it up"). `static/jobs.js` (both pages, served as `/jobs.js` so it is never stale) puts a row
  under the header at the paste, before the server is asked, and frees the box. The row goes Queued, Getting the
  transcript, Writing the summary, then "Read it", or why not with "Try again". Nothing opens or moves by itself, and the
  board reloads its list only at "Read it". Rows live in this browser (`rundown-jobs`); one the server doesn't know (page
  left too early, server restarted) is asked for again. Hidden while a video is open (it would push the player down):
  the toast says it is queued there.
- `/wl#v=<id>` opens that video: the paste page's "Read it", and at once for a link that already has its summary
  (`location.replace` from a `?url=` visit, so Back doesn't bounce).
- Tools row: Read, Watch, count, sort, Shuffle (For you only), Filter. New controls go in Filter, not the header (the flame is there because the owner asked).
- **Read and Watch are toggles there, not tabs** (owner, 2026-12-26: they "look like filters of the same page. So why
  don't we just migrate those down to the area with the sorts"). **Each toggles on its own** (owner, 2026-12-26), and
  both are off when the page loads, which is no filter. They ask for the verdict on the video's page (`verdictOf`):
  Read alone is "Read it", Watch alone "Watch it", both "Read it, then watch" (not either). Videos with no verdict yet,
  and finished ones, show only with both off. Shown on the feed and a topic's videos, never on Done; they don't narrow
  Up next on the shelves or a page of names. A header tab or the logo lets go of them.
- **In a narrow list** (container under 560px: phone, Up next) the row stays on one line: the sort shrinks, Shuffle is
  its icon, and the count is shown only for a search, a filter or a sync problem, on a line of its own.
- **Search looks inside too.** Titles and channels match as you type; words in summaries and transcripts come
  from `/api/wl/search` a moment later (3 letters and up, 500 at most), under the title matches: the exact phrase in a
  summary, its words there, then transcripts, best first within each (by closeness alone, D videos led). With
  the line that matched on the card. A word also finds longer ones that start with it. Any sort but Best first applies to all of them alike. A failed call says so next to the count.
- Filter opens with **Quick picks**: under 15 min (the video), practical (`purpose`, so only with a gist).
- Default sort is **For you** (owner, 2026-12-23: "the same ordered list becomes pretty stale"). `drawOrder`: score plus
  luck (Gumbel noise, `LOOSE` points a step), one draw a day for every device, turning at 5 AM; drawn over the whole list and kept, so
  Back, filters and finishing a video move nothing (after a reload, a finished one lets the rest close up). Each day a card is in sight 1.5 s in this feed and not opened
  costs it `SINK` points **from the next draw on** (`wl/shown.json`, `rundown/shown.py`); opening clears it, 30 days halve it. One card
  in 12 is a labelled **wildcard** (a B, or an A or C from a channel with one video here), never in the first three. No
  channel twice within 12. **Shuffle** draws again now, counting today. Tuned on 20-30 simulated days: about 8 S, 3 A, 1 B
  in the top 12, under 1 of them the same as the day before.
  It **leans** toward channels and tags (a video's tags averaged) that get opened, finished and graded well more often than the rest (`shown.lean`, from
  `wl/events.jsonl`, `LEAN` points at most), from the next day on. Nothing until there is enough to go on.
  **Recent saves come up a little more** (owner, 2026-12-23: "favor recency slightly on top of claude's ratings"): `FRESH`
  points by save month, halving each year. Only here, not in Best first.
- **Best first**: done videos sink, then grade, then the user's own grades, then `post.score`, the
  `reader_score` the grade was cut from. It used to be the July guess from the title (`tiers.csv`), which put the
  right videos in S in the wrong order. Unread ones come last in a grade, by that guess. In Done,
  one axis at a time (Worth / Enjoy / Learn / Use / Claude) replaces the sort menu.

- After the video count, one quiet sentence only while the last read of Watch Later failed or none has come for 3 days (`GET /api/wl/sync`,
  asked at each load; extension.md "Watch Later sync"). Nothing shows when it works.

## Done, and clearing Watch Later

**Clear out is part of Done** (owner, 2026-12-26: "show the ones we finished and a visual indicator for which we haven't
reviewed yet which is essentially what clear out is").
- A video finished without the owner's grade or Enjoy / Learn / Use scores reads "Not reviewed" behind a dot, first in
  its channel line, on Done only. Scored but ungraded has no dot and still waits for Remove / Keep there; the Done tab's
  number counts those waiting, not the dots.
- One marked "Not for me", or finished without a grade, and still on YouTube's Watch Later (`leaving: staged`), stays
  there until the owner says so: "Remove" / "Keep there" on its card, or "Remove all n" above the list (**only the cards
  drawn**, "Remove these n" while more are further down, so a search narrows it too). **Finished and graded needs no Remove** (owner, 2026-12-25: "if I rate it, then just queue it
  for removal"; then asked for the ungraded ones back): those are `confirmed` at once. A confirmed card says "Coming off
  Watch Later" with "Don't remove"; that and un-marking take one back. How removal happens: watch-later.md "Taking videos
  off YouTube's list".
- **"Not for me" ones are never mixed in with the finished videos** (owner picked "B" from screenshots, 2026-12-26):
  above the list, "47 videos you let go are still on it too. Remove all 47 / Show them". That button takes all of them,
  drawn or not (narrowed by search and filters). "Show them" swaps the list for just those (Keep there, Don't remove),
  "Back to finished" swaps back, as do a new search and a filter; no Show on Enjoy / Learn / Use. The Done tab's number includes them.
- The buttons are hidden in Up next (watch page).

## Topics (`SIDE_TABS`)

A page of its own that hides the list (a topic opened on its videos is the exception); opening a video from it shows the reader as usual, with the page's videos as Up next.

- **Old videos, one topic at a time** (saved over two years ago): a button at the head of the page; it asks one plain
  question about one tag. A video is asked about under its first tag only, so letting one go never takes what was kept
  under another. The first version, with ticks and a list, confused the owner. Topics with the fewest S and A come first.
  Letting go is "Not for me", so those still on Watch Later turn up on Done to be removed.
- **Topics are tags** (owner, 2026-12-24: "because there's so much overlap ... why dont we use tags instead?"). A fixed
  list of 54, picked from the library and approved by the owner (`wl/tag-list.json`, shelf -> tag -> what it covers;
  change it only on their word); each video carries every tag that fits, main one first (`wl/tags.json`, made by
  title: watch-later.md "Summaries"). The page still says "topic". Cards on the list's shelves, the fullest first; a video
  counts under each of its tags and once in the total; a tag on no shelf goes under "Other topics", videos with none under
  "Not sorted yet". A card's picture is an unfinished video it is the main tag of where there is one, never one another
  card already shows. "Find a topic" matches tag and shelf names. **Organising only: no transcript is read** (owner: "arent
  we just organizing the content").
  **A video's tags show on its watch page only, an icon each** at the end of the channel line, the name in a tooltip on
  hover or tap (owner, 2026-12-25: "I only meant on the video page itself", "they were supposed to be subtle, and not
  take up space", "icons only is great and have a tooltip for each"; word stamps were turned down). No tags on cards, in
  Up next or in lists. Icons come from `wl/tag-icons.json`; a tag without one gets a plain label icon. Only where the
  channel line is already nearly full (phone, long channel name) does it wrap.
  **A topic opens as the feed itself**, narrowed, under a bar ("All topics", the name): same cards, search, filter, sort
  and Up next. It reads **Best first** ("For you" isn't offered there) and what is in sight is not counted as passed over.
  Browser Back or a swipe returns to the shelves at the same place, as do the bar's button and the Topics tab; a reload
  stays in the topic (`history.state.topic`). Leaving by a tab, or a search from the shelves or a page of names, takes
  that history entry along (`leaveTopic`), or Back and a reload land in a topic you had left. A search typed inside a
  topic stays when you leave it, as between tabs (owner, 2026-12-25: "leave it").
- **Two links to copy, in the verdict** (owner, 2026-12-26, moving the public link off the channel line): each sits by
  the words it is about. `https://<RUNDOWN_PUBLIC_HOST>/watch?v=<id>` (only with a public name set) by the reading,
  `https://youtu.be/<id>` (not on a gone video) by "No need to watch"; on a "Watch it" video the
  YouTube one is up by "Watch it" and ours below; "Read 3 min, watch 6 min" holds both, one after each half. The public page is the one strangers can
  read (`rundown/public.py`, its own small HTML: a look change here doesn't reach it). Neither shows without a summary.
- **A topic with a page of names** (`scripts/topic_page.py`, matched by the page's file name, `board-games` for "Board
  games") opens on it, with "Videos" beside it; a page with no topic of that name gets its own card. Such a page runs to
  hundreds of names (owner, 2026-12-24, on the one
  long list with every quote and video title printed: "a complete mess"). So: **one section at a time**, picked by tabs
  with their counts that stay on screen (`sectionName` reads the short word off the rows; the full title heads the list);
  a row is the name, how many videos (one video: its channel) and the line, nothing else; **what each video said is only in
  the pane** beside the list (900px and up, the first row until one is tapped) or under the tapped row (narrower; a second
  tap shuts it), each with its picture, and a tap on it opens the video. The find box searches every section by name, line
  and what was said, names first; from the page or the shelves the header's search leaves the tab. Up next is all the
  page's videos.

## Row

Thumbnail with reading time and length on it, grade box, title + channel · age · flags. The draggable list adds the position number.

**Grade box**: colour and weight are the tier (S red, A filled, B outlined, C and D grey outline).
The edge says who gave it; never mix the two up:
- **dashed** = a guess before reading. A small square on the corner = the user's own guess. It is a
  button that opens the guess picker.
- **solid** = Claude's grade after reading.
- **ringed** = the user's own verdict: `stage: post`, or a guess they later gave Enjoy/Learn/Use scores
  (a note or `watch_need` alone doesn't count). Always wins.

**A bare guess is not a verdict.** Once a gist exists, a guess the user made earlier steps aside for
Claude's grade in the box, the sort AND the grade filter, until they grade it for real. They used to
disagree (box showed Claude's, sort used the guess). The guess stays on file; see Server surface.

**On the picture** (owner, 2026-12-22, in place of "Read 3, not 22"): minutes to read the gist (`read_min`) and the
length of the video. **The lit one is the one to do.** Both lit = read it, and it is worth watching too
(`watch_need: adds`). The length is lit for watch-type (`watch_need` essential or mode watch, a first guess included).
No reading time = no gist yet. No play icon and no line under the title (owner). The words are in the tooltip and
for screen readers.

**The tick on the picture** (owner, 2026-12-23): "I've already watched this", without opening it. Always there on a touch
screen, on hover with a mouse; Undo for 8 seconds. Not in draggable lists or Up next. It says
nothing about wanting more, so "For you" doesn't learn from it.

Flags in the meta line: `visual-heavy` only for the bottom ~15% wpm of this list (computed per load,
not a fixed cutoff); `gone` (private/deleted: no player, no thumbnail because YouTube serves a
grey image for dead ids, left out of Watch, kept in Read); `likely watched` (`left: removed`, dropped
if the user puts it back).

## Reader (the watch page's left side)

Player, title, sub-title (`expect`), channel and age, **the verdict** (owner picked "4A" from mockups, 2026-12-24, over two tiles and two grey
paragraphs: "slop paragraph word salad wall"): a round icon (shrinking lines = read, play = watch; **two, overlapped,
when watching adds something**), "Read it, 4 min" / "Read 4 min, watch 16 min" / "Watch it, 34 min", then short
dotted phrases ("No need to watch", "Worth watching too", "Summary isn’t enough"; "Title delivers" / "Title only partly delivers" / "Title doesn’t deliver")
whose detail (`watch_why` then `verdict_note`; `title_says` or `title_answer`, the summary's one-line answer to the title) is **only a tooltip** (hover, focus, tap). No prose under it.
The title phrase was once left off videos that deliver; the owner missed the line and picked this over printing it (2026-12-26). Keep the icons' own class names (`wayicon`): with plain `.dot` something in the owner's browser positioned the
circle on top of the words (2026-12-24; a clean browser drew it right). Proximity matters to them: minutes set off to a side were refused. Then the gist, three meters (Claude's guess for you until you score), and last **Your review**. Pace, exact date and
Claude's own score are only in the tooltip of the channel line.

**The gist is set like a magazine** (owner's pick of three mockups, 2026-12-23; it was "kind of a word wall"): no box, Source
Serif 4, a larger opening paragraph, the paragraph from beyond the video ("One more thing" in the files) on its own ground with three dots and
its own headline (`**One more thing: <headline>**`; owner: "I dont think it should be called one more thing", then "I like
its own headline"; one not written yet shows only the dots), parts to watch as rows at the end
(left out when the video is gone or `unnecessary`). `setStory` arranges what `renderMarkdown` made; apart from the two headings it changes no word;
`shortParagraphs` cuts a paragraph over 85 words in two at a sentence end (checked on all 2,319).
**Stills** (not on `unnecessary` or gone videos): YouTube keeps a frame at about 1/4, 1/2 and 3/4 of every video (`maxres1-3.jpg`, else `hq1-3.jpg`; a missing size
comes back as a tiny grey picture, not an error). "Play from" plays on without a stop, so 30 seconds of it counts as watched (a video under two
minutes ends first and doesn't).

**Nothing is pinned to the bottom** (owner, 2026-12-22: the bar "takes up so much space for utility that isnt
needed"). No YouTube button either: the player has its own link.

- Selecting never needs a second click: any row opens the reader, gist or not. Videos without a gist
  show the pitch, a queue button and a transcript sample, and the review is only "Your guess".
- **Your review**: grade, Enjoy / Learn / Use, was the gist enough, how you finished it ("Read the gist" and
  "Watched it", **two toggles**, either or both; owner: no "Both" button), note, then **one button** (owner,
  2026-12-24): "Finish", or once it is logged done, a disabled "✓ Finished" "and thats it", with no undo link. Changing
  anything in the form lights "Finish" again (it has a draft). "Not for me, hide it" sits beside it until it is done.
- The extension has a short copy of this form (extension.md): a change to what it stores touches both.
- **Nothing is sent while the form is filled in** (owner, 2026-12-24: saving every tap made "the site incredibly slow";
  "the form itself is good enough"). Taps and the note are held on the page (`hold`, `drafts`) and go up together at
  Finish, or in the background when the video, the page or the app is left (`sendDraft`), so an unfinished form isn't lost.
  Don't bring back a save per tap. Pressing the active one clears it.
- Only the touched fields go, with `consumed_via`. Only those, because a dragged 3.5 matches no button and
  sending the whole form would wipe it. With `consumed_via`, because without it the video lands in Backfill (a done video with none stored,
  from the card tick, shows no toggle pressed and can land there when scored).
- The grade goes to `rate` and the rest to `eval`, side by side: a page being closed doesn't live to send a second one.
  The server takes them in either order. Uploads go one after the other (`inTurn`), each taking its draft when its turn
  comes: taken at the tap, an old answer that had failed came back over a newer one.
- A grade sends the pressed `consumed_via` too: what shows as picked is what is stored.
- A guess picked on a card, the card tick and a drag still save at once (the guess and the drag through the draft too).
- `consumed_via` (`gisted`, `watched`, `both` for the two toggles together, or null) starts as `watched` if it was
  played here in this browser, else `gisted`; a done video shows only what is stored; "How did you finish
  it?" changes it, and counts as a change once there is a score or it is done. Playing after scoring still turns "Watched it" on,
  unless the toggles were touched by hand.
- **Finish** sends the form with `watched` + `consumed_via`, says "Finished" at the press (a failure lights it again) and stays on the video. It never opens the next one. **Only Finish marks it done** (owner, 2026-12-24, replacing "a grade or score marks it done"): a grade or a
  score is saved on leaving but leaves the video unfinished, here and on the server. The tick on a card still does too.
- **Not for me** (owner, 2026-12-22) hides an unfinished video everywhere and goes back to the feed, with Undo for 8
  seconds (or until another toast). It is `dropped: true` in ratings.json: not watched, not a grade, so it never reaches
  Compare. The "not for me" filter shows them, each with "Bring it back"; searching its link finds one too.
- A form, card guess or drag that fails to save keeps what was chosen, says so and goes up again at the next Finish or when
  any video is left; the tick, "Not for me" and the queue roll back. If they've moved on or gone back, it names the video at the top of the list. The Done lock is per video.
- The second half of a double click is ignored, in the reader (it would undo the first) and in the list (it
  would land on Up next).
- From 4 done videos, Done shows "Compare now" (anchors that video). The toast (shared with Undo) sits under the header.
- A failed gist load is not cached.
- Re-renders after one video changes use `renderBoard({keep:true})`: holds scroll and depth.

## Drag to reorder (Done, under Enjoy / Learn / Use)

Thumbnails need `pointer-events: none`: otherwise the browser drags the picture and cancels the reorder.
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
submit lock released only after the next set lands. It prevents a double submit that recorded every
round twice (comment at `compareSubmitLock`); never reintroduce it. Set priority: unplaced, then high sigma, then a 12% spot check.

## Server surface (rundown/server.py)

`/api/wl/`: search (`rundown/search.py`: SQLite full text in `wl/search.db`, a cache that rebuilds in seconds; same
rule as the list, a file edited in place needs one added), list (mtime-cached merge of all wl/ files incl. parsed gist RATINGS as `post{}` + wpm +
rec_elo), rate, eval, queue, gist, excerpt, shown, leaving, clear, page, rank-set, rank-set-result, rank-set-undo. Auth =
own devices only (`_own_device`), or `X-API-Key` when a key is set, on the whole prefix. Gist parsing: LAST json fence wins; malformed file = no `post`,
never a 500.

- A save checks its video against `_wl_index`, not `_wl_payload`: the save before it made the payload stale, and
  rebuilding the whole list for every save was most of the wait. The list itself reads folders with `os.scandir`
  (`iterdir` + `is_file` cost half a second), and `ratings.json`/`evals.json` under their locks: on Windows a file
  being read can't be replaced.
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
  NEVER piped). A page that needs a new server field or route goes in after the restart: build it in a copy
  (2026-12-24: wl.html saved here asked for `/jobs.js` before the server had it, and the live board broke for minutes).
- Verify on a temp instance, port 7779; kill it by PID; never touch
  7778 or its process tree. Check the port is free first: another session's instance there answers with its own old
  code. Then take any other free port.
- **No browser-pane verification in agents** (owner directive 2026-07-29 —
  the pane wedges under automation): verify mechanically — `node --check`
  the extracted script block, python import check, unit tests, API probes, and
  for behaviour the page in jsdom against a scratch copy on 7779 with the sample
  as a writable `wl/`. Visual QA is the owner's job.
- Production wl/ data files are live user data: never reset/bulk-modify;
  test writes on one old-era video, restored byte-exact; treat concurrent
  growth (summaries/, ratings.json) as normal during verification.
