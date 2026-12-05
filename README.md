# Himel Settings

Desktop settings app for **Caelestia + Hyprland**.

Built by **Himel** · [himelrana.com](https://himelrana.com) · contact@himelrana.com

**License:** GNU GPL-3.0 (see [`LICENSE`](LICENSE))

## Requirements

- Arch Linux (or similar) with Hyprland + Caelestia
- Python 3.11+
- `python-gobject`, `gtk4`, `libadwaita`

```bash
sudo pacman -S --needed python python-gobject gtk4 libadwaita
```

## Install

From a release archive or this repo:

```bash
./scripts/install.sh
```

That installs to `~/.local` (`himel-settings` on PATH + a desktop entry).

## Run

```bash
himel-settings
```

Or from the repo:

```bash
./himel-settings
# or
python3 -m himel_settings
```

Shortcut: **Super+Shift+,**

## Release build

```bash
./scripts/build-release.sh
```

Creates `dist/himel-settings-<version>.tar.gz`, `.zip`, and `.sha256`.
## Apply

Change values, then click **Apply**. That writes:

- `~/.config/hypr/hyprland.lua`
- `~/.config/hypr/startup.lua` (from **Startup**)
- `~/.config/himel-settings/startup.json`
- `~/.config/caelestia/shell.json`
- `~/.config/caelestia/shell-tokens.json`

Then reloads Hyprland and restarts the Caelestia shell.

## Startup apps

Open **Settings → Startup** (`Super+Shift+,`) to:

- Toggle apps that launch with Hyprland
- Add custom commands
- **Start Now** / Start / Stop individual apps

Saved startup list is generated into `~/.config/hypr/startup.lua`.

## System

Open **Settings → System** for hardware and OS details (CPU, RAM, disk, GPU, uptime, Hyprland session). Use **Refresh** or **Copy Summary**.

## Cron jobs

Open **Settings → Cron Jobs** to manage your user crontab:

- List / enable / disable / remove jobs
- Add jobs with schedule presets (every 5 minutes, daily, weekdays, …)
- Requires `cronie` (`sudo pacman -S cronie && sudo systemctl enable --now cronie`)
