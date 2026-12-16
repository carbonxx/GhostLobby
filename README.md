<img src="assets/icon.png" width="96" alt="GhostLobby logo">

# GhostLobby

**Find empty DMZ lobbies in Call of Duty, from anywhere in the world.**

A free, open-source Windows app that picks which server locations Call of Duty can use. It works with MW4, DMZ, Warzone and any game started from Call of Duty HQ (`cod.exe`). It blocks the locations you don't want with Windows Firewall rules, so the game has to use the ones you allow. Pick a location where it's the middle of the night and the lobbies are nearly empty, which is ideal for looting and XP in DMZ.

## Features

- **97 server locations worldwide.** Built from the networks that host Call of Duty servers: Google Cloud, Microsoft Azure, Amazon AWS, Vultr, i3D.net and Servers.com.
- **Quiet now.** Locations where it's 02:00-07:00 local time are green, and **Quiet now** in the sidebar lists them with the emptiest hours first.
- **Local time** for every location, in 12-hour or 24-hour format (follows Windows, or choose in **Settings**).
- **Fast and checked.** Blocking every location takes 2 to 3 seconds. GhostLobby then checks that Windows has every rule, and tells you if one is missing.
- **Light and dark look** that follows Windows.
- **Server recorder that shows blocked attempts too.** You see every location your game tries, not only the ones that got through. Recordings are saved every 5 seconds as CSV and JSON.
- **Crash safe.** The Windows log setting the recorder changes is restored automatically.
- **Steam, Battle.net, Xbox app and others.** See [Platforms](#platforms).
- **Stays up to date.** The server list refreshes weekly, and the app tells you when a new version is out. Both can be turned off in **Settings**.
- **Safe by design.** See [Is it safe? Can I get banned?](#is-it-safe-can-i-get-banned).

## Download and start

**Easiest:** download the `.exe` from the [Releases](../../releases) page and run it. Windows asks for administrator rights; select **Yes**.
SmartScreen may warn because the app isn't code-signed: select **More info**, then **Run anyway**. To make sure the file is genuine, run `Get-FileHash GhostLobby.exe` in PowerShell and compare the result with `GhostLobby.exe.sha256` on the release page.

**From source:** install [Python 3.10+](https://www.python.org/downloads/windows/), then double-click `GhostLobby.pyw`, or run:

```powershell
python GhostLobby.pyw
```

## Platforms

Choose your platform in **Settings**, then select **Find game**.

| Platform | How the game is found |
|---|---|
| Steam | Automatically, from your Steam libraries (tested) |
| Battle.net | From the Windows list of installed programs and the usual install folders |
| Xbox app (PC Game Pass) | From the `XboxGames` folder or the app package. The Xbox app protects its folder, so GhostLobby offers to turn on **Block for all programs** |
| Other | Select `cod.exe` yourself |

If the game isn't found, use **Choose cod.exe**.

## How to get empty DMZ lobbies

The game only uses locations that are close enough to you, and that differs for every player. So first find out which locations *your* game uses:

1. Select **Unblock all**, then **Apply**.
2. In **Recorder**, select **Start recording**. Do this **before** you start the game: the game checks its data centers right when it starts.
3. Start the game and search for a DMZ match. Select **Stop recording** when you're in a match.
4. Open **All locations** and select **Block all**.
5. Open **From recordings**. It lists the locations your game connected to. Uncheck **one** that is green (quiet hours there now), then select **Apply**.
6. Restart the game and search again.

You only record once. Next time, just do steps 4 to 6. Open one location at a time: with several open, the game picks the busiest one.

If you see **"Unable to connect to a data center"**, that location is too far for your game. Uncheck one more of your locations, select **Apply** and restart the game.

**Tip for solo players:** turn **Squad Fill** off in the game before you search. DMZ has no solo-only lobbies, so a firewall can make lobbies emptier but never guarantees you're alone.

## Manual use

- Click a location to block it (checked = blocked). Click a region to switch all of its locations, or its arrow to fold it.
- **Block all** and **Unblock all** work on the locations you see: everything in **All locations**, or only the search results.
- **Apply** writes the rules. The button shows how many changes are waiting. **Reset** cancels them.
- After **Apply**, wait until the bottom bar says "Applied" before you start the game.
- Don't apply changes during a match. If you block your current server, you disconnect.
- Rules stay active after the app closes. To remove them: **Unblock all**, then **Apply**.

## Is it safe? Can I get banned?

The app is built to stay away from the game:

- It never opens, reads, writes or attaches to the game process. It doesn't even list running processes.
- It doesn't change any game files.
- It only uses standard Windows features: Windows Firewall rules (outbound UDP to selected IP ranges) and the Windows connection log, used by the recorder.

Blocking servers with a firewall is the same as what router "geo-filters" do. Nobody can promise anything about another company's anti-cheat, though: use it at your own risk, and only download it from this repository's Releases page.

## Limits

- The app can only **remove** locations. It can't make the game accept a location that's too far from you.
- A VPN or a third-party firewall can route game traffic around Windows Firewall.
- Only locations with a Vultr or Amazon test server can be ping tested. The others show `-`.
- For i3D.net and Servers.com only the country is known, so their servers are listed under that country's main city.

## Remove completely

- In the app: **Settings** > **Remove all blocks**. Or in an admin PowerShell: `Remove-NetFirewallRule -Group GhostLobby`
- Delete `%LOCALAPPDATA%\GhostLobby` (settings, server list, recordings).

## Data sources

The server list is built from these public sources:

- The providers' own lists: [Google Cloud](https://www.gstatic.com/ipranges/cloud.json), [Azure](https://www.microsoft.com/en-us/download/details.aspx?id=56519), [Amazon AWS](https://ip-ranges.amazonaws.com/ip-ranges.json) and [Vultr](https://geofeed.constant.com/?json).
- Public routing data from [RIPEstat](https://stat.ripe.net/) for i3D.net and Servers.com, which don't publish a list.
- Test ping uses Vultr's speed test servers and Amazon's public service addresses.

The list refreshes weekly. To refresh it now: **Settings** > **Update server list now**.

## Build the .exe

Push a tag like `v1.0.0`. The GitHub Actions workflow builds the `.exe` with PyInstaller and publishes a release with the file's SHA-256 hash.

## License

GPL-3.0, see [LICENSE](LICENSE). Not affiliated with Activision, Infinity Ward or Microsoft. All trademarks belong to their owners.
