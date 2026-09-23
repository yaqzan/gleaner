# Keeping Gleaner up on Windows

Optional. If you only run Gleaner while you're using it, skip this folder.

| Piece | What it does |
| --- | --- |
| **app** | The web app on `127.0.0.1:7778` (`gleaner.cmd --serve`). |
| **tunnel** | Optional Cloudflare tunnel, configured in `ops\cloudflared-config.yml` (copy it from `ops\cloudflared-config.example.yml`). |
| **watchdog** | `watchdog.ps1`, every 5 min + at logon: checks the app's `/api/health` and the tunnel process, and restarts whichever is down. |

Register the watchdog once:

```powershell
powershell -ExecutionPolicy Bypass -File ops\windows\install-tasks.ps1
```

With no arguments the watchdog starts the app itself (with the repo's `.venv` Python) and
starts the tunnel if `ops\cloudflared-config.yml` exists. If you already run a service manager,
point the watchdog at it and it calls `<script> start -Service <name>` instead:

```powershell
powershell -ExecutionPolicy Bypass -File ops\windows\install-tasks.ps1 -Controller C:\path\to\your-controller.ps1
```

Every parameter (`-Port`, `-Tunnel`, `-Controller`, `-AppService`, `-TunnelService`, `-Python`)
can also live in `.env` as `GLEANER_WATCHDOG_PORT`, `GLEANER_WATCHDOG_TUNNEL` and so on, which
keeps machine-specific values out of the task itself.

Logs go to `ops\windows\logs\` (gitignored). `uninstall-tasks.ps1` removes the task.
