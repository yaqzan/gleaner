# Installing Rundown

Written so that a coding agent can follow it from top to bottom, and a person can too. Each step ends with a
check. Don't go on until it passes.

**If you are an agent, first:**

- Work in the folder you cloned. Everything personal belongs in `wl/`, `.env` and `.secrets/`, which are gitignored.
  Don't put the user's details in tracked files.
- `AGENTS.md` is for changing the code. Its "Production" section describes the author's own computer, so don't run
  its commands here.
- **Ask user** marks a step that needs their login, their choice or their money. Do the rest without asking.
- Never open the server to the network (`--host 0.0.0.0`), and never turn on Tailscale Funnel for it.
- In Git Bash, write `./rundown.cmd` instead of `.\rundown.cmd`.

Steps 1 to 3 give a working board. The rest are optional, in any order, except that 5 needs 4 for its Watch Later sync.

## 1. Check what's there

| need | check | if it's missing |
|---|---|---|
| Windows 10 or 11 | | The code is plain Python, but it has only been run on Windows |
| Python 3.10 or newer | `python --version` or `py --version` | https://www.python.org/downloads/ |
| Git | `git --version` | https://git-scm.com/download/win |
| Microsoft Edge | comes with Windows | Only the last fallback for transcripts uses it |
| Claude Code, signed in | `claude -p "Reply with the word ready"` prints `ready` | https://claude.com/claude-code. **Ask user** to sign in |

Without Claude Code you still get the board and transcripts, but no summaries. Summaries use the Claude
subscription it is signed in with: several calls for each video.

## 2. Install and start

```powershell
git clone https://github.com/yaqzan/rundown
cd rundown
powershell -ExecutionPolicy Bypass -File setup.ps1
.\.venv\Scripts\python.exe -m unittest discover tests
.\rundown.cmd --serve
```

The last command keeps running: that is the server. Leave it open, or start it in the background. Setup takes about a
minute and changes nothing outside the folder.

**Check:** the tests say `OK`, and `Invoke-RestMethod http://127.0.0.1:7778/api/health` answers `ok: True` and
`sample_data: True`. http://127.0.0.1:7778/wl shows eight made-up videos.

Port 7778 taken? Add `--port <n>`. The browser extension expects 7778.

## 3. Make it yours

```powershell
.\rundown.cmd init
```

Stop the server and start it again: it picks its data folder when it starts. `init` never overwrites a `wl/` that is
already there.

**Check:** `/api/health` now says `sample_data: False`. Then try one video from start to finish:

```powershell
$body = @{ url = 'https://youtu.be/UF8uR6Z6KLc' } | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:7778/api/wl/run -Method Post -ContentType application/json -Body $body
(Invoke-RestMethod 'http://127.0.0.1:7778/api/wl/run?id=UF8uR6Z6KLc').jobs   # again every 10 s or so
```

`state` goes from `fetching` to `writing` to `done` in a minute or two, and the summary opens from the board. If it says
`failed`, `message` says why, and `wl/gist-write.log` has the details.

**Ask user** to describe their taste, and write it into `wl/taste.md` and `wl/channels.md`. Both start as templates.
Claude reads them for every grade, so they decide how good the grades are. `taste.md` says what they value and what
makes a video skippable. `channels.md` holds a lean for channels they save a lot.

## 4. Optional: import a Watch Later list

YouTube's official API doesn't give out Watch Later, so the list is copied from the page.

1. **Ask user** to open https://www.youtube.com/playlist?list=WL in their own browser, signed in, sorted by date added
   (newest first), and to scroll to the very bottom so that every video loads.
2. They press F12, open the Console and paste all of [`scripts/wl-console.js`](scripts/wl-console.js). It copies every
   link to the clipboard. Chrome and Edge may ask them to type `allow pasting` first.
3. Save the clipboard as `wl.txt` in the repo folder: `Get-Clipboard | Set-Content wl.txt`

**Check:** `(Get-Content wl.txt).Count` is close to the number YouTube shows above the list.

Stop the server, because two programs must not write the list at once. Then:

```powershell
.\rundown.cmd wlrun --file wl.txt --out wl              # every transcript; slow, safe to stop and run again
.\.venv\Scripts\python.exe scripts\backfill_meta.py     # titles, channels and dates that are missing
.\.venv\Scripts\python.exe scripts\infer_added.py       # roughly when each one was saved
```

If YouTube starts refusing (`blocked` in the output), stop for a few hours. Running it again at once makes it worse.

**Check:** start the server again. The board shows every video, not graded yet.

Then the summaries. The first line only lists what it would do:

```powershell
.\.venv\Scripts\python.exe scripts\gist_write.py --new 50
.\.venv\Scripts\python.exe scripts\gist_write.py --new 50 --apply
```

**Ask user** how many they want before a big run: a few hundred videos take a real share of a week's Claude usage.
Exit code 3 means the limit was reached. Nothing is lost, so run the same command again later. New summaries appear on
the board without a restart.

A quick first guess for the videos that have no summary yet is a separate job, done by subagents. The steps are in
[`.claude/docs/watch-later.md`](.claude/docs/watch-later.md).

Two other ways to get the list: Google Takeout (video ids from the Watch Later CSV into `wl.txt`, when Google includes
it), or `.\rundown.cmd wl --out wl.txt` with an exported cookies file named by `RUNDOWN_COOKIES` in `.env`. Such a file is
as good as a password, and YouTube makes it stop working before long.

## 5. Optional: the browser extension

A Rundown button on YouTube, and new Watch Later videos added by themselves. **Ask user** to load it, since browsers
don't let programs do that: [`extension/README.md`](extension/README.md).

**Check:** a YouTube video shows a **Rundown** button beside Subscribe.

## 6. Optional: other devices, with Tailscale

[Tailscale](https://tailscale.com) connects your own devices privately. With it running on this computer and the phone:

```powershell
tailscale serve --bg --https=8443 http://127.0.0.1:7778
```

**Check:** `https://<machine>.<tailnet>.ts.net:8443/wl` opens on the phone (`tailscale status` shows the name). Use
`serve`, never `funnel`: Funnel is public.

For a name you can remember, [`ops/tailscale/docker-compose.yml`](ops/tailscale/docker-compose.yml) puts it at
`http://rundown` with a small Tailscale node and Caddy in Docker. The steps are at the top of that file.

**On an iPhone**, **ask user** to:

1. Open the address in Safari, then Share, then Add to Home Screen.
2. Make a Shortcut with Show in Share Sheet turned on: **URL Encode** the Shortcut Input, then **Get Contents of URL**
   with `https://<your rundown address>/api/wl/save?url=[URL Encoded]`, then **Show Notification** with the result.

Sharing a video from YouTube then puts it on the list and leaves them in YouTube. The transcript follows within a
minute or so, and the summary a minute or two after that.

## 7. Optional: share summaries publicly

Anyone with a link can read one video's summary. They can't see the list, your grades, your notes or transcripts, and
they can't add or change anything. It needs a domain on Cloudflare and `cloudflared`. **Ask user** first: this puts pages
on the open internet, and anyone who tries a video's id there learns whether it has a summary.

1. `cloudflared tunnel login`, then `cloudflared tunnel create rundown`
2. Copy `ops/cloudflared-config.example.yml` to `ops/cloudflared-config.yml` and fill in the tunnel id, the path to its
   credentials file, and the name you want, such as `rundown.example.com`.
3. Put the same name in `.env`: `RUNDOWN_PUBLIC_HOST=rundown.example.com`. Restart the server.
4. Check the lock **before** it is reachable. The first must say 404 and the second 200:

   ```powershell
   curl.exe -s -o NUL -w "%{http_code}" -H "Host: rundown.example.com" http://127.0.0.1:7778/api/wl/list
   curl.exe -s -o NUL -w "%{http_code}" -H "Host: rundown.example.com" http://127.0.0.1:7778/
   ```
5. `cloudflared tunnel --config ops/cloudflared-config.yml route dns <tunnel-id> rundown.example.com`, then
   `cloudflared tunnel --config ops/cloudflared-config.yml run rundown`

**Check:** `https://rundown.example.com/watch?v=<id>` shows a summary for a video that has one, and
`https://rundown.example.com/wl` says "Nothing here". Any YouTube address works this way: replace all of
`www.youtube.com` with your name.

To reach the whole board over the internet without Tailscale, leave `RUNDOWN_PUBLIC_HOST` unset and set a long random
`RUNDOWN_API_KEY` instead. Open `/#key=<your key>` once on each device. The extension doesn't work with a key.

## 8. Optional: keep it running

[`ops/windows/README.md`](ops/windows/README.md) registers a task that starts Rundown at logon and restarts it, and the
tunnel, when they go down. `ops\windows\install-gist-task.ps1` adds a daily run that summarizes any saved link that was
missed.

## Updating

```powershell
git pull
powershell -ExecutionPolicy Bypass -File setup.ps1
```

Restart the server. If anything in `extension/` changed, press reload on its card in `edge://extensions`, then reload any
open YouTube tab.

## Removing it

`ops\windows\uninstall-tasks.ps1` if you registered the watchdog, and
`ops\windows\uninstall-tasks.ps1 -TaskName 'Rundown Gists'` for the daily run. Remove the extension from the browser. Then
delete the folder. **Ask user** first: `wl/` inside it holds their list, summaries and ratings, and there is no other copy.
