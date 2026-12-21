# CloudOS

**Your old laptop, running as your own private cloud.**

CloudOS lets you use a Linux laptop from your phone. You can open your files, run a real terminal, check how the machine is doing and control its screen, all from a browser on the same network.

It is one Python file and one install script. No Docker, no database, no online account.

> CloudOS is not a new operating system. It is a web app that runs on top of Linux and gives you one place to control the machine.

<p align="center">
  <img src="docs/screenshots/files.jpg" width="19%" alt="Files">
  <img src="docs/screenshots/search.jpg" width="19%" alt="Search">
  <img src="docs/screenshots/terminal.jpg" width="19%" alt="Terminal">
  <img src="docs/screenshots/system.jpg" width="19%" alt="System monitor">
  <img src="docs/screenshots/desktop.jpg" width="19%" alt="Remote desktop">
</p>

## Contents

- [What you can do](#what-you-can-do)
- [All features](#all-features)
- [How it works](#how-it-works)
- [Install](#install)
- [Settings](#settings)
- [Make it yours](#make-it-yours)
- [Everyday commands](#everyday-commands)
- [If something goes wrong](#if-something-goes-wrong)
- [Please read before using](#please-read-before-using)
- [FAQ](#faq)
- [Contributing](#contributing)

## Why I call it a cloud

Your files stay on your own disk. You reach them from another device through a browser, the same way you would use an online drive, except the computer doing the work is yours.

## What you can do

| Tab | What it does |
| --- | --- |
| **Files** | Upload, download, edit, move and delete. Includes trash, thumbnails and zip download for folders. |
| **Search** | Find files by name, or by the text inside them. |
| **Terminal** | A real shell with multiple tabs and Esc, Ctrl and arrow keys for touch screens. |
| **System** | CPU, RAM, disk, network, temperature, battery and a process list. |
| **Desktop** | See the laptop screen, tap to click, type, open apps and hear its sound. |

You can also share a clipboard between phone and laptop, and add CloudOS to your home screen like an app.

## All features

### Files
- Browse with breadcrumbs, or jump to Shared, Recent, Trash and Root
- Upload any file, pick photos and videos from the gallery, or drag and drop on desktop
- Create new files and folders
- Open, rename, copy, cut, paste, download and delete
- Long press to select many items, then copy, cut, zip or delete them together
- Swipe a row for quick actions
- Move to Trash, get items back with Cut and Paste, delete forever or empty the Trash
- Pin folders to the quick bar
- Calculate folder size, copy the full path, or open the folder in the terminal
- Share a file to another phone app (HTTPS, up to 100 MB)
- Filter the current folder, sort by name, size or date
- Show hidden files, switch between list and grid view
- Pull to refresh, and the folder also refreshes by itself

### Viewer and editor
- Photo and video viewer with next, previous and pinch to zoom
- Thumbnails for photos and videos
- Text and code editor with line and column numbers and adjustable font size
- `Ctrl+S` to save, with a warning before you discard changes

### Search
- Search by file name or inside files
- Search the shared folder or your whole home folder

### Terminal
- Real shell with up to 8 sessions in tabs
- Touch keys: Esc, Tab, Ctrl, Alt and arrows
- Copy, paste and font size controls
- One tap command buttons such as `df -h`, `free -h` and `htop`

### System monitor
- CPU, RAM and disk usage
- CPU history and network speed graphs
- Uptime, temperature, battery, cores and kernel
- Top processes, with an option to kill one
- Shared clipboard between phone and laptop

### Remote desktop
- Live screen with full screen mode
- Tap, double tap, right click, scroll and drag
- Type on the laptop and send special keys
- Launch installed apps, open the browser or a URL
- Hear the laptop's sound and mute the laptop speakers

### App and shortcuts
- Add to the home screen as an app
- Command palette (`Ctrl+K` or `Cmd+K`); start with `>` to run a command
- `/` to filter files, `Esc` to close, arrow keys in the viewer
- Blue, Green, Violet and Amber themes
- Haptic feedback and reduced motion switches

### Login and security
- Username and password login
- Session lasts 30 days, with a logout button
- Five wrong passwords locks that address for 60 seconds
- HTTPS with a certificate made on your own laptop

## How it works

```mermaid
flowchart LR
    P[Phone or PC browser] -->|HTTP 8080 / HTTPS 8443| S[CloudOS server, Python]
    S --> F[Your files]
    S --> T[Shell]
    S --> M[System information]
    S --> D[Screen, input and sound]
```

A systemd service runs `server.py` as your normal user. The same file serves the web page and answers its requests, so there is nothing to build.

## Dependencies

The installer adds what is missing using `pacman`, `apt` or `dnf`.

| Package | Used for | Needed? |
| --- | --- | --- |
| Python 3.8+ | The server | Yes |
| OpenSSL | HTTPS certificate | Installed by the script |
| Pillow | Photo thumbnails | Optional |
| FFmpeg | Video thumbnails and sound | Optional |
| scrot, xdotool | Screen view and remote input | Optional |
| PulseAudio tools | Sound streaming | Optional |

The terminal library (xterm.js) is downloaded from jsDelivr when the server first starts. If an optional package fails to install, the installer prints a `Skipped` line and carries on.

## Tested on

An Asus X552L with an Intel Core i3 and 12 GB of RAM, running EndeavourOS. The whole system used about 1 GB of RAM with CloudOS running.

The installer also has support for Debian, Ubuntu, Mint and Fedora based systems.

## Install

You need Linux with systemd, Python 3.8 or newer, and internet on the first start.

```bash
git clone https://github.com/xnodesdevelopers/CloudOS.git
cd CloudOS
chmod +x install.sh
./install.sh
```

The installer asks for a username and password, sets up a service that starts on boot, and prints your address.

On your phone, connected to the same WiFi, open:

```
http://YOUR_LAPTOP_IP:8080
```

## Install it as a phone app

Phones only allow this over HTTPS, so CloudOS makes its own certificate.

1. Open `http://YOUR_LAPTOP_IP:8080/setup` and download the certificate.
2. Trust it.
   - **Android:** Settings, search "CA certificate", then install the file.
   - **iPhone:** install the profile, then turn it on under General, About, Certificate Trust Settings.
3. Open `https://YOUR_LAPTOP_IP:8443` and choose **Add to Home Screen**.

## Settings

Your settings live in `~/.config/cloudos.json`.

| Key | Default | Meaning |
| --- | --- | --- |
| `user` | chosen at install | Login name |
| `pass` | chosen at install | Login password |
| `secret` | random | Signs the login cookie. Changing it logs everyone out. |
| `port` | `8080` | HTTP port |
| `tls_port` | `8443` | HTTPS port |
| `root` | `~/CloudOS/shared` | Folder that opens first |

After editing, restart the service:

```bash
sudo systemctl restart cloudos
```

If you change a port and use a firewall, run `./install.sh` again so the new port is opened. Forgot your password? Run `./install.sh --reset`.

Note that `root` is only the starting folder. It does not lock users inside it.

## Make it yours

Everything is in `cloudos/server.py`. Edit it, then run `./install.sh` again to apply the change. Your login is kept.

**Quick command buttons.** Search for `class="tchip"` and copy a line:

```html
<span class="tchip" onclick="runCmd('uptime')">uptime</span>
```

**Theme colours.** The app has colour themes in its settings. To change one, search for `body[data-theme=green]` and edit the RGB numbers:

```css
body[data-theme=green]{--ac:48,209,88}
```

**Login lifetime.** `SESSION_TTL` near the top is set to 30 days.

**Folders that search skips.** Add names to `SKIP_DIRS`.

### Built-in limits

- Five wrong passwords from one address locks it for 60 seconds.
- Up to 8 terminal sessions can run at once.
- The built-in text editor opens files up to 2 MB.

## Everyday commands

```bash
sudo systemctl status cloudos     # is it running?
sudo systemctl restart cloudos    # restart
sudo systemctl stop cloudos       # stop
journalctl -u cloudos -n 50 --no-pager   # recent logs
```

To update:

```bash
git pull
./install.sh
```

## Old laptop tips

- To keep it running with the lid closed, set `HandleLidSwitch=ignore` in `/etc/systemd/logind.conf`, then reboot.
- Reserve a fixed IP for the laptop in your router, so the address stays the same.
- Find the address with `ip -br a`.
- Keep it somewhere cool, and watch out for a swollen old battery.

## If something goes wrong

| Problem | Try this |
| --- | --- |
| Page does not open | Check both devices are on the same WiFi, then run `sudo systemctl status cloudos`. |
| Terminal is empty | The laptop needs internet once to download the terminal library. Restart the service. |
| Desktop tab is blank | Use an X11 session, not Wayland, and make sure `scrot` and `xdotool` are installed. |
| App will not install | Open `/pwa-check` on the HTTPS address to see what is missing. |

To see the logs: `journalctl -u cloudos -n 50 --no-pager`

## Please read before using

Anyone who logs in gets your files and a terminal, so treat the password seriously.

- Use CloudOS only on a network you trust. Do not forward its ports to the internet.
- For access from outside, use Tailscale or WireGuard.
- Port 8080 is plain HTTP. Use port 8443 when you can.
- The password is currently saved as plain text in a file only your user can read.

## FAQ

**Can I use it outside my home?**
Yes, through Tailscale or WireGuard. Do not open the ports on your router.

**Does it work on Windows or macOS as the server?**
No. The laptop running CloudOS needs Linux. Your phone or other PC only needs a browser.

**Do I need internet?**
For installing and the first start. After that it works over your local network.

**Can more than one person use it?**
There is one login. Separate user accounts are not supported yet.

## Uninstall

```bash
./uninstall.sh
```

Your shared folder is not deleted.

## Project layout

```
CloudOS/
├── install.sh          installs and starts the service
├── uninstall.sh        removes it
├── cloudos/server.py   server and web app
├── docs/screenshots/   images for this page
├── LICENSE
└── README.md
```

## Roadmap

These are ideas, not finished features.

- [ ] Hashed passwords and two factor login
- [ ] Wayland support for the Desktop tab
- [ ] Multiple users
- [ ] File share links with expiry
- [ ] Light theme

## Contributing

Bug reports, fixes and ideas are welcome.

1. Open an issue first if the change is big.
2. Fork the repository and create a branch.
3. Test on your own machine.
4. Send a pull request saying what you changed and how you tested it.

In bug reports, include your Linux distribution, Python version and the recent logs. Remove any private details first.

## Developer

**Tharindu Liyanage**
First year ICT student, Department of Computing,
Faculty of Applied Sciences, Rajarata University of Sri Lanka (RUSL)

If CloudOS gave your old laptop a second life, a star on GitHub is appreciated.

## License

[MIT](LICENSE)
