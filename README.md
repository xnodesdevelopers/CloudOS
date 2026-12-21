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

## What you can do

| Tab | What it does |
| --- | --- |
| **Files** | Upload, download, edit, move and delete. Includes trash, thumbnails and zip download for folders. |
| **Search** | Find files by name, or by the text inside them. |
| **Terminal** | A real shell with multiple tabs and Esc, Ctrl and arrow keys for touch screens. |
| **System** | CPU, RAM, disk, network, temperature, battery and a process list. |
| **Desktop** | See the laptop screen, tap to click, type, open apps and hear its sound. |

You can also share a clipboard between phone and laptop, and add CloudOS to your home screen like an app.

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

Edit `~/.config/cloudos.json` to change the ports or the shared folder (`~/CloudOS/shared` by default), then run:

```bash
sudo systemctl restart cloudos
```

Forgot your password? Run `./install.sh --reset`.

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

## Uninstall

```bash
./uninstall.sh
```

Your shared folder is not deleted.

## What is next

These are not built yet: hashed passwords, Wayland support, multiple users and file share links.

## Developer

**Tharindu Liyanage**
First year ICT student, Department of Computing,
Faculty of Applied Sciences, Rajarata University of Sri Lanka (RUSL)

Bug reports and ideas are welcome through GitHub issues.

## License

[MIT](LICENSE)
