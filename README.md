# LapCloud

Turn any old laptop or PC into your own private cloud. Open it from your phone or any browser on your network and get a file manager, a real terminal, a system monitor and a live remote desktop in one clean app.

Developer: Tharindu Liyanage

No Docker. No database. No account on anyone else's server. One Python file and one install script.

## Screenshots

<p align="center">
  <img src="docs/screenshots/files.jpg" width="19%" alt="Files">
  <img src="docs/screenshots/search.jpg" width="19%" alt="Search">
  <img src="docs/screenshots/terminal.jpg" width="19%" alt="Terminal">
  <img src="docs/screenshots/system.jpg" width="19%" alt="System monitor">
  <img src="docs/screenshots/desktop.jpg" width="19%" alt="Remote desktop">
</p>

## Why LapCloud

That dusty laptop in your cupboard is still a fine computer. LapCloud gives it a second life as a small home server that you control from your pocket. Your files stay on your own disk, and nothing leaves your network unless you decide it should.

It was built and tested on an Asus X552L with an Intel Core i3 and 12 GB of RAM, and the whole system sat at about 1 GB of RAM while running it.

## Features

Files
* Browse, upload, download, rename, copy, cut, paste and delete
* Trash with restore and empty
* Download a whole folder as a zip
* Photo and video thumbnails
* Built in image and video viewer
* Built in text editor for quick edits
* Filter the current folder instantly
* Search by file name or search inside files
* Folder size check
* Favourite folders and quick bar
* List and grid views with sorting
* Drag and drop uploads on desktop browsers

Terminal
* Real terminal, not a fake command box
* Multiple tabs that survive a page refresh
* Touch friendly key row with Esc, Tab, Ctrl, Alt and arrows
* Copy and paste buttons, adjustable font size
* Quick command chips for common tasks

System
* Live CPU, RAM and disk rings
* CPU history and network speed graphs
* Uptime, temperature, battery, cores, kernel and local time
* Process list with kill option

Desktop
* Live view of the laptop screen on your phone
* Tap to click, double tap to double click, long press to right click, swipe to scroll
* Drag mode to hold the mouse button while moving
* Send typing and special keys to the laptop
* App launcher and quick browser and URL opening
* Sound streaming from the laptop to your phone

App experience
* Installs like a real app on your phone home screen
* Works over HTTPS with a local certificate that LapCloud makes for you
* Command palette for quick actions
* Colour themes, haptic feedback and reduced motion option
* Pull to refresh and edge swipe to go back
* Shared clipboard between laptop and phone

Security basics
* Login screen with username and password
* HttpOnly session cookie that expires after 30 days
* Limits repeated wrong password attempts
* Config file is readable only by you

## Requirements

* A Linux laptop or PC with systemd (Arch, EndeavourOS, Manjaro, Debian, Ubuntu, Linux Mint, Fedora and similar)
* Python 3.8 or newer
* A home network where your phone and the laptop are on the same WiFi or router
* An X11 session if you want the Desktop tab (Wayland blocks remote screen and input tools)
* Internet access on the laptop during the first start, so the terminal library can download once

The installer takes care of everything else.

## Quick setup

Open a terminal on the laptop and run these three lines.

```bash
git clone https://github.com/YOUR_USERNAME/LapCloud.git
cd LapCloud
./install.sh
```

The installer will:

1. Install Python, OpenSSL and the optional helpers it needs
2. Ask you to choose a username and password
3. Copy the server to your home folder
4. Create a background service so LapCloud starts every time the laptop boots
5. Open the firewall ports if a firewall is active
6. Print the addresses to open on your phone

When it finishes you will see something like this:

```
LapCloud is running
Open on your phone or another PC:
    http://192.168.1.25:8080
    https://192.168.1.25:8443
```

Type that address into your phone browser, log in, and you are inside your laptop.

## Step by step guide for beginners

### Step 1: Get the project onto the laptop

If you downloaded the zip file, extract it, open the extracted folder, right click an empty area and choose Open Terminal Here. If you use git, use the clone command above.

### Step 2: Run the installer

```bash
chmod +x install.sh
./install.sh
```

Type your sudo password when asked. Choose any username and a password with at least 6 characters. Use something strong, because this login protects your whole laptop.

### Step 3: Find the laptop address

The installer prints it at the end. You can also see it any time with:

```bash
hostname -I
```

The first number, for example 192.168.1.25, is your laptop address.

### Step 4: Open it on your phone

Make sure the phone is on the same WiFi. Open the browser and type:

```
http://192.168.1.25:8080
```

Use your own address. Log in with the username and password you chose.

### Step 5: Install it as an app (optional but recommended)

A phone only allows app installation on secure HTTPS pages, so LapCloud makes its own certificate and you tell your phone to trust it once.

1. On the phone, open `http://192.168.1.25:8080/setup`
2. Download the certificate
3. Install it

For Android: open Settings, search for "CA certificate", choose Install a certificate, then CA certificate, and pick the downloaded file.

For iPhone: open the downloaded profile in Settings and install it, then go to Settings, General, About, Certificate Trust Settings and switch the certificate on.

4. Open `https://192.168.1.25:8443`
5. In the browser menu choose Install app or Add to Home Screen

If the install does not appear, open `/pwa-check` on the HTTPS address and it will tell you exactly what is missing.

### Step 6: Use it

* Files tab to manage everything inside the shared folder
* Search tab to find files by name or by content
* Terminal tab for a full command line
* System tab to watch the health of the laptop
* Desktop tab to see and control the laptop screen

The default shared folder is `~/LapCloud/shared`. You can browse the whole disk from the Root button in the Files tab, so remember what you are allowed to see.

## Settings

The config file is `~/.config/lapcloud.json`.

```json
{
  "user": "admin",
  "pass": "your password",
  "port": 8080,
  "tls_port": 8443,
  "root": "~/LapCloud/shared"
}
```

* `port` is the normal address port
* `tls_port` is the HTTPS port
* `root` is the folder shown first in the Files tab

After you edit it, restart the service:

```bash
sudo systemctl restart lapcloud
```

To change only your username and password, run the installer again with the reset option:

```bash
./install.sh --reset
```

## Everyday commands

```bash
sudo systemctl status lapcloud
sudo systemctl restart lapcloud
sudo systemctl stop lapcloud
sudo systemctl start lapcloud
journalctl -u lapcloud -n 50 --no-pager
```

## Update

```bash
cd LapCloud
git pull
./install.sh
```

Your login and files are kept.

## Uninstall

```bash
./uninstall.sh
```

It removes the service and program files. Your files in `~/LapCloud/shared` are never deleted.

## Tips for using an old laptop as a server

Keep it running with the lid closed. Edit `/etc/systemd/logind.conf`, set `HandleLidSwitch=ignore`, then run `sudo systemctl restart systemd-logind`.

Give the laptop a fixed address. In your router settings, reserve one IP address for the laptop so the link on your phone never changes.

Keep it plugged in and in a cool, open place. Old batteries can swell, so consider running it without the battery if the battery is worn out.

For the Desktop tab, log in to the laptop once and stay logged in. LapCloud needs a running graphical session to capture the screen.

## Troubleshooting

The page does not open on the phone
* Check that the phone and laptop use the same WiFi
* Check the address with `hostname -I`
* Check the service with `sudo systemctl status lapcloud`
* If you use a firewall, allow ports 8080 and 8443

The terminal tab stays empty
* The terminal library downloads on first start. Make sure the laptop has internet, then run `sudo systemctl restart lapcloud`

Desktop tab says it cannot capture the screen
* Install the tools: `sudo pacman -S scrot xdotool` on Arch or `sudo apt install scrot xdotool` on Debian and Ubuntu
* Log in using an X11 session, not Wayland

The app cannot be installed
* Finish the certificate step first, then use the https address on port 8443
* Open `/pwa-check` on the https address for a full report

The address changed after a router restart
* LapCloud updates its certificate by itself within a minute. Reserve a fixed IP in your router to avoid this.

I forgot my password
* Run `./install.sh --reset`

## Security notes

Read this part before you use LapCloud outside your home.

LapCloud gives full access to the laptop through the login page, including a terminal and the file system. Treat the password like a house key.

* Use a long and unique password
* Keep it on your home network
* Do not forward its ports on your router to the internet
* To reach it from outside, use a private network tool such as Tailscale or WireGuard instead
* Never share the files inside `~/.config/lapcloud_tls`
* The password is stored in `~/.config/lapcloud.json` with owner only permissions

## Project structure

```
LapCloud
    install.sh          one command installer
    uninstall.sh        clean removal
    lapcloud
        server.py       the whole server and web app
    docs
        screenshots     images used in this README
    LICENSE
    README.md
```

## Ideas for future versions

These are plans, not finished features.

* Docker image for one command setup
* Wayland support for the Desktop tab
* Hashed passwords and optional two factor login
* Multiple users with separate folders
* Light theme
* Built in file sharing links with expiry
* Photo gallery backup from the phone
* Translations

## Contributing

Bug reports and pull requests are welcome. Open an issue first if you plan a big change, so we can agree on the direction. Keep the code simple and readable.

## License

Released under the MIT License. See the LICENSE file.

## Developer

Tharindu Liyanage

If LapCloud helped you give an old machine a new life, give the project a star on GitHub.
