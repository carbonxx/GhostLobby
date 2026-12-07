# CSP-Plus

A small Windows app that picks the server locations Call of Duty can use (MW4, DMZ, Warzone, and any game started from Call of Duty HQ / `cod.exe`). It blocks the locations you don't want with Windows Firewall rules, so the game has to use the ones you allow.

It's a rewrite in Python of the idea behind [CoD Server Picker](https://github.com/1ukah/cod-server-picker) (GPL-3.0), with these changes:

| | CoD Server Picker | CSP-Plus |
|---|---|---|
| Google Cloud coverage | 18 Google regions. Taiwan, Tel Aviv, Oregon, Google Seoul and others are missing, so "Block all" leaks | **Every Google Cloud region** from Google's official IP list (56 locations) |
| Recorder | Only shows connections that got through | Shows **blocked attempts too** (event 5157), so you see every location the game *tries* |
| Recorder reliability | Only `cod.exe`, saved when you stop | Reads every new event on each poll (1 s), counts any program in the game folder, saves to disk every 5 s |
| Crash safety | Manual "Reset audit policy" | Keeps an audit policy backup on disk and restores it on the next start |
| Empty lobbies | - | Shows **local time** at each location and a **"Quiet now"** column (02:00-08:00 local). The **Allow only quiet now** button blocks the rest |
| Build | Go + C compiler | None. Runs with plain Python |

## Requirements

- Windows 10 or 11
- [Python 3.10+](https://www.python.org/downloads/windows/) (tkinter is included in the standard installer)
- Administrator rights (needed for firewall rules and the connection log)

## Start

Double-click `csp_plus.pyw`, or run:

```powershell
python csp_plus.pyw
```

Windows asks for administrator rights. If you say no, the app opens in view-only mode.

## Use

1. The game path is found automatically for Steam. For other launchers, use **Select cod.exe**.
2. Optional: **Test ping**. Google Cloud servers don't answer ping, so they show `-`.
3. Click locations to block them. `[x]` means blocked. Click a region to toggle all of its locations.
   - **Allow only quiet now** allows only the locations where it's currently night.
4. Click **Apply** (`Apply *` means you have changes that aren't applied yet). Then restart the game.
5. To undo everything: **Unblock all**, then **Apply**.

The rules stay active after the app closes. They block only outbound **UDP** from `cod.exe` to the selected IP ranges. Login, the store and downloads are not affected.

### Record servers

1. Start the game.
2. Open **Record servers**, then click **Start recording**.
3. Search for a match.
4. Click **Stop recording**. The results are saved as CSV and JSON in `%LOCALAPPDATA%\CSP-Plus\recordings`.

`BLOCKED` rows show a location the game tried but your rules stopped. If every attempt is blocked, the game shows "Unable to connect to a data center": allow one of the locations it tried.

## Limits (read this)

- The app can only **remove** locations. The game decides which data centers to test based on where you connect from, and it ignores locations that are too far away. Blocking everything near you can lead to "Unable to connect to a data center" instead of a far-away lobby. Use the recorder to see which locations your game actually tries.
- A VPN or a third-party firewall can route game traffic around Windows Firewall.

## Remove

- In the app: **Unblock all**, then **Apply**.
- Or in an admin PowerShell: `Remove-NetFirewallRule -Group CSP-Plus`
- Settings and recordings are in `%LOCALAPPDATA%\CSP-Plus`.

## Data sources

- Base locations: `regions.json` of [CoD Server Picker](https://github.com/1ukah/cod-server-picker) (GPL-3.0), downloaded when you click **Update server list**.
- Google Cloud ranges: <https://www.gstatic.com/ipranges/cloud.json>

## License

GPL-3.0. See [LICENSE](LICENSE). This project isn't affiliated with Activision.
