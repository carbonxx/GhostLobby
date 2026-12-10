<img src="assets/icon.png" width="96" alt="GhostLobby logo">

# GhostLobby

**Find empty DMZ lobbies in Call of Duty, from anywhere in the world.**

A free, open-source Windows app that picks which server locations Call of Duty can use. It works with MW4, DMZ, Warzone and any game started from Call of Duty HQ (`cod.exe`). It blocks the locations you don't want with Windows Firewall rules, so the game has to use the ones you allow. Pick a location where it's the middle of the night and the lobbies are nearly empty, which is ideal for looting and XP in DMZ.

## Features

- **86 server locations worldwide.** It covers every region of the three cloud providers CoD uses (Google Cloud, Microsoft Azure, Vultr), built from their official IP lists. Older pickers were built from North American recordings, so for players elsewhere **Block all** leaked.
- **Play now button.** One click allows only your single quietest location (closest to 04:00 local time) and applies it. Allowing one location at a time gives emptier lobbies than allowing several.
- **Try next button.** Got "Unable to connect to a data center"? It allows your next-quietest location in one click.
- **Quiet times tab.** A 24-hour timeline, in your own time, of when each of your locations is quiet.
- **Local time and "Quiet now"** (02:00-08:00 local) for every location, in 12-hour or 24-hour format (follows Windows, or choose in **Settings**).
- **Server recorder that shows blocked attempts too.** You see every location your game tries, not only the ones that got through. Recordings are saved every 5 seconds as CSV and JSON.
- **Crash safe.** The Windows log setting the recorder changes is restored automatically.
- **Steam, Battle.net, Xbox app and others.** See [Platforms](#platforms).
- **Stays up to date.** The server list refreshes weekly, and the app tells you when a new version is out. Both can be turned off in **Settings**.
- **Safe by design.** See [Is it safe? Can I get banned?](#is-it-safe-can-i-get-banned).

## Download and start

**Easiest:** download the `.exe` from the [Releases](../../releases) page and run it. Windows asks for administrator rights; select **Yes**.
SmartScreen may warn because the app isn't code-signed: select **More info**, then **Run anyway**. Check the download against `SHA256SUMS.txt`.

**From source:** install [Python 3.10+](https://www.python.org/downloads/windows/), then double-click `GhostLobby.pyw`, or run:

```powershell
python GhostLobby.pyw
```

## Platforms

Choose your platform at the top of the window, then select **Find game**.

| Platform | How the game is found |
|---|---|
| Steam | Automatically, from your Steam libraries (tested) |
| Battle.net | From the Windows list of installed programs and the usual install folders |
| Xbox app (PC Game Pass) | From the `XboxGames` folder or the app package. The Xbox app protects its folder, so GhostLobby offers to turn on **Block for all programs** |
| Other | Select `cod.exe` yourself |

If the game isn't found, use **Select cod.exe**.

## How to get empty DMZ lobbies

The game only uses locations that are close enough to you, and that differs for every player. So first find out which locations *your* game uses:

1. Select **Unblock all**, then **Apply**.
2. On the **Record servers** tab, select **Start recording**. Do this **before** you start the game: the game checks its data centers right when it starts.
3. Start the game and search for a DMZ match. Select **Stop recording** when you're in a match.
4. On the **Locations** tab, select **Play now**. It allows only your quietest location and applies it.
5. Restart the game and search again.

You only record once. Next time, just select **Play now** and restart the game. The **Quiet times** tab shows when each of your locations is quiet.

If you see **"Unable to connect to a data center"**, select **Try next** to allow one more of your locations, then restart the game.

**Tip for solo players:** turn **Squad Fill** off in the game before you search. DMZ has no solo-only lobbies, so a firewall can make lobbies emptier but never guarantees you're alone.

## Manual use

- Click a location to block it (`[x]` = blocked). Click a region to toggle all of its locations.
- **Night only:** allows every location where it's night. It may include locations too far away for your game.
- **Apply** writes the rules (`Apply *` means there are unapplied changes). **Reset** cancels unapplied changes.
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
- Google Cloud servers don't answer ping, so they show `-` in the ping test.

## Remove completely

- In the app: **Settings** > **Remove all blocks**. Or in an admin PowerShell: `Remove-NetFirewallRule -Group GhostLobby`
- Delete `%LOCALAPPDATA%\GhostLobby` (settings, server list, recordings).

## Credits and data sources

GhostLobby is inspired by [CoD Server Picker](https://github.com/1ukah/cod-server-picker) by 1ukah (GPL-3.0). Thank you for the idea and the original location list.


- Base locations: `regions.json` from [CoD Server Picker](https://github.com/1ukah/cod-server-picker) (GPL-3.0).
- [Google Cloud IP ranges](https://www.gstatic.com/ipranges/cloud.json), [Azure IP ranges and service tags](https://www.microsoft.com/en-us/download/details.aspx?id=56519), [Vultr geofeed](https://geofeed.constant.com/?json).

The list refreshes weekly. To refresh it now: **Settings** > **Update server list now**.

## Build the .exe

Push a tag like `v1.0.0`. The GitHub Actions workflow builds the `.exe` with PyInstaller and publishes a release with checksums.

## License

GPL-3.0, see [LICENSE](LICENSE). Not affiliated with Activision, Infinity Ward or Microsoft. All trademarks belong to their owners.
