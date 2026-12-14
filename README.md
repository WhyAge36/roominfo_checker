# Sick Room Finder (self-hosted)

Room occupancy checker and visual timetable for centrally administered lecture halls and seminar rooms at ETH Zurich.

Sick Room Finder was created by Oliver Šaravanja ([original project](https://github.com/ollie-sara/roominfo_checker)). The public site was retired in 2026 at ETH Zurich's request. This fork restores the last working version for **private, self-hosted use only**. Please do not expose it publicly.

## How it works

- **Scraper** (`checker_script/main.py`) fetches room schedules from the ETH room info API and writes 15-minute availability blocks (Mon-Fri, 08:00-20:00, this week and next) to a JSON file.
- **Frontend** (`docs/`) is a static Jekyll site that reads `data/data.json`. Browsers never talk to ETH; they only read the file cached on your server.

### Request budget

- The list of eligible rooms is cached (`ROOMINFO_CACHE`, default 7 days), so a normal run makes one request per room (about 180) instead of about 540.
- Each room's two weeks are fetched in one request.
- Requests are sequential with a delay (`ROOMINFO_REQUEST_DELAY`, default 0.5 s).
- If a room fails, its data from the previous run is kept (same week only).

## NixOS

```nix
# flake inputs
roominfo.url = "github:WhyAge36/roominfo_checker";

# modules
roominfo.nixosModules.default
{
  services.roominfo = {
    enable = true;
    hostName = "rooms.lan";
    # schedule = "*-*-* 06,14:00:00";  # default, Europe/Zurich
  };
}
```

To use another web server (e.g. Caddy), set `webServer = "none"` and serve `config.services.roominfo.siteRoot`, with `/data/data.json` mapped to `config.services.roominfo.dataFile`.

This sets up a systemd timer (`roominfo-scraper`) that writes to `/var/lib/roominfo`, and an nginx virtual host serving the site. No firewall ports are opened, so keep it on your LAN or VPN.

## Local run

```bash
pip install requests
python checker_script/main.py            # writes docs/data/data.json
nix build .#site                         # or: cd docs && jekyll serve
```

## License

[MIT](LICENSE), copyright Oliver Šaravanja.
