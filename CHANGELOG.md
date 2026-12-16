# Changelog

All notable changes to GhostLobby. Each `## [version]` section is also the text of that GitHub release.

## [1.5.0]

### New look

- A cleaner window with a sidebar: **All locations**, **Quiet now**, **From recordings**, Recorder, Settings and Help.
- New neutral light and dark colors. Text is sharp on displays set to 125% and more.
- Search for a city, country or region.
- Game and platform moved to **Settings**. **Quiet now** replaces the Quiet times tab.

### More servers covered

- Added Amazon AWS, i3D.net and Servers.com, which also host Call of Duty servers. There are now 97 locations.
- **Test ping** works for about 50 locations, up from 32.
- If a provider can't be reached during an update, its servers stay in your list.

### Faster

- **Apply** is about 10 times faster: blocking every location takes 2 to 3 seconds.

### Fixed

- Closing GhostLobby while **Apply** was still working left some locations open, usually Europe, Africa, Asia and Oceania. The window now stays open until every block is written, then closes by itself.
- **Apply** now checks that every firewall rule was written. If one fails, it tells you instead of saying "Applied".
- GhostLobby warns you when Windows Firewall is turned off, because blocks do nothing then.
- If your PC shuts down during **Apply**, GhostLobby warns you at the next start and selects your choices again.
- Game folders with non-English letters in their path now work.

**After updating:** check your locations and click **Apply** once, so your blocks use the new server list.

## [1.4.0]

### Changed

- The server list is now built only from the official IP lists of Google Cloud, Microsoft Azure and Vultr, with GhostLobby's own location table. It no longer downloads a base list from another project.
- IPv6 ranges are included for every location.
- Test ping uses Vultr's official speed test servers.

### Added

- Provider regions that are newer than your GhostLobby version go into **Other > New provider regions**, so **Block all** still blocks them.

## [1.3.2]

### Changed

- Quiet hours are now 02:00-07:00 local time (were 02:00-08:00), so a location no longer shows as quiet when its morning starts.
- "night" is now called "quiet" in the list, with the hours shown in the list heading.

## [1.3.1]

### Changed

- Simpler toolbar: **Block all**, **Unblock all**, **Test ping**, **Reset** and **Apply**.
- Removed **Play now**, **Try next** and **Night only**. Locations where it's night are already shown in green, and the **Quiet times** tab shows when each of your locations is quiet.
- The how-to explains how to pick one quiet location yourself.
- **Clear recordings** in **Settings**, to remove test runs. The **Quiet times** section is now called "Locations from your recordings".

## [1.3.0]

### Added

- **Play now**: allows only your single quietest location (closest to 04:00 local time) and applies it in one click.
- **Try next**: allows your next-quietest location, for when the game says "Unable to connect to a data center".
- **Quiet times** tab: a 24-hour timeline, in your own time, of when each of your locations is quiet.
- The how-to opens each time GhostLobby starts, with a **Don't show again** button. Turn it back on in **Settings**.
- **Time format** in **Settings**: same as Windows (default), 24-hour or 12-hour. Clocks update exactly on the minute.
- The recorder labels Steam relay pings and web connections, so they no longer show as "unknown".

### Changed

- **Play now** replaces **Empty lobby**. It uses every recording, not only the last one.
- Help now says to start recording before the game, and suggests turning Squad Fill off for solo lobbies.

## [1.2.2]

### Fixed

- The taskbar button now shows the GhostLobby logo instead of a feather.

## [1.2.1]

### Added

- New GhostLobby logo: a ghost holding a controller.
- The logo is the icon of `GhostLobby.exe`, of the window and of the taskbar button.

## [1.2.0]

### Changed

- Cleaner look that follows your Windows setting for light or dark mode, including a dark title bar.
- Real check boxes in the location list. A region shows a half-filled box when only some of its locations are blocked.
- Colored status: blocked locations in red, locations where it's night in green, unapplied changes highlighted.
- **Apply** is now the blue button and shows how many changes are waiting, for example **Apply (3)**.
- Grouped toolbar buttons and a status bar with the number of blocked locations and the date of the server list.
- Help and Settings windows use the same look.

## [1.1.0]

### Added

- Platform choice: Steam, Battle.net, Xbox app (PC Game Pass) and Other. **Find game** looks in the right place for each.
- **Settings** window:
  - Update the server list automatically every week, or now.
  - Check for new GhostLobby versions at start.
  - **Remove all blocks**, **Reset Windows log setting** and **Open recordings folder**.
  - About: version, license and links.

## [1.0.1]

### Changed

- Standard Windows 11 text sizes.
- A short how-to opens on first launch only. Open it again any time with **Help**.
- The recorder checks for new servers every 2 seconds.
- A message tells you when a task is still running, instead of doing nothing.

## [1.0.0]

### Added

- Block and allow Call of Duty server locations with Windows Firewall rules for `cod.exe`.
- 86 server locations worldwide, built from the official IP lists of Google Cloud, Microsoft Azure and Vultr.
- Local time and **Quiet now** (02:00-08:00 local) for every location.
- **Empty lobby**: allows only the locations your game used where it's night now. **Night only**: allows every location where it's night.
- Server recorder that also shows blocked attempts. Saves CSV and JSON every 5 seconds.
- Restores the Windows log setting automatically if the app closes during a recording.
- Ping test for all locations.
