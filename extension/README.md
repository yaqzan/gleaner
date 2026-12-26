# The Rundown browser extension

For Edge and Chrome. It works with the Rundown server on your own computer, so
[install that first](../INSTALL.md).

![The Rundown button beside Subscribe on a YouTube video](../docs/extension-button.webp)

**A button on every video.** Press Rundown beside Subscribe. The video joins your list, Claude writes its summary, and
it appears above the comments about a minute later. The times in it play that part of the video. Under it is a short
review form: a grade, how much you enjoyed it, and whether the summary was enough. Each new summary uses your
Claude subscription, the same as a pasted link.

**Your Watch Later, kept current.** While a YouTube page is open, it reads your Watch Later list about every half hour
and sends the new ones to Rundown, which summarizes them. It opens no video, so nothing lands in your watch
history.

**Removing what you're done with.** Open your Watch Later on YouTube and the extension takes off what you've finished and graded,
one every couple of seconds. Reload the page to see them gone. A video marked "Not for me", or finished without a grade, waits on the board's Clear
out tab until you press Remove. "Don't remove" there keeps a finished one on the list.

## Install

1. Open `edge://extensions` (or `chrome://extensions`) and turn on **Developer mode**.
2. Click **Load unpacked** and pick this `extension` folder.
3. Reload any YouTube tab that was already open.

The button shows up on the next video you open. For the Watch Later part, your list has to be
[imported once](../INSTALL.md#4-optional-import-a-watch-later-list), and sorted on YouTube by date added, newest first.

After you pull a new version of Rundown, press reload on the extension's card, then reload your YouTube tabs.

## What it can see

- It runs on `www.youtube.com` and nowhere else.
- It talks to YouTube and to your own Rundown, at `http://127.0.0.1:7778` or on your Tailscale network. There is no other
  server and no tracking.
- It reads your Watch Later with the sign-in your browser already has. No password or cookie is stored or sent to
  Rundown.

## When something's wrong

| you see | try |
|---|---|
| No button | Reload the tab. Still none: check that the extension is on, then press reload on its card |
| "Can't reach Rundown. Is it running?" | Start the server. Does http://127.0.0.1:7778/wl open? |
| It says the board is showing the sample list | Run `.\rundown.cmd init` and restart the server |
| New Watch Later videos don't arrive | The board says why, beside the number of videos |
| The server is on another computer | It looks for `http://rundown` on your Tailscale network ([how](../INSTALL.md#6-optional-other-devices-with-tailscale)). For another name, change `TAILNET` in `background.js` |

It doesn't work with `RUNDOWN_API_KEY` set or on a port other than 7778.

There is no build step. How it works inside, and how to test a change:
[`.claude/docs/extension.md`](../.claude/docs/extension.md).
