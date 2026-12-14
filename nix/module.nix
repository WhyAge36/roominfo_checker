self:
{ config, lib, pkgs, ... }:

let
  cfg = config.services.roominfo;
  pkgsSelf = self.packages.${pkgs.stdenv.hostPlatform.system};
  stateDir = "/var/lib/roominfo";
in
{
  options.services.roominfo = {
    enable = lib.mkEnableOption "Sick Room Finder (ETH room occupancy timetable)";

    hostName = lib.mkOption {
      type = lib.types.str;
      default = "roominfo";
      description = "nginx virtual host name to serve the site on.";
    };

    webServer = lib.mkOption {
      type = lib.types.enum [ "nginx" "none" ];
      default = "nginx";
      description = ''
        Web server to configure. With "none", only the scraper runs; serve
        `services.roominfo.siteRoot` and `services.roominfo.dataFile` yourself
        (the page fetches the data from /data/data.json).
      '';
    };

    siteRoot = lib.mkOption {
      type = lib.types.path;
      readOnly = true;
      default = pkgsSelf.site;
      description = "Built static site (read-only).";
    };

    dataFile = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      default = "${stateDir}/data.json";
      description = "Path of the generated data.json (read-only).";
    };

    schedule = lib.mkOption {
      type = lib.types.str;
      default = "*-*-* 06,14:00:00";
      description = "systemd OnCalendar expression for refreshing room data (Europe/Zurich time).";
    };
  };

  config = lib.mkIf cfg.enable {
    users.users.roominfo = {
      isSystemUser = true;
      group = "roominfo";
    };
    users.groups.roominfo = { };

    systemd.services.roominfo-scraper = {
      description = "Fetch ETH room occupancy data";
      wants = [ "network-online.target" ];
      after = [ "network-online.target" ];
      environment = {
        ROOMINFO_OUTPUT = "${stateDir}/data.json";
        ROOMINFO_CACHE = "${stateDir}/room_cache.json"; # room list, refreshed weekly
        ROOMINFO_LOG_FILE = "0"; # log to the journal only
        TZ = "Europe/Zurich"; # week boundaries and timestamps are computed in local time
      };
      serviceConfig = {
        Type = "oneshot";
        User = "roominfo";
        Group = "roominfo";
        StateDirectory = "roominfo";
        StateDirectoryMode = "0755"; # nginx needs to read data.json
        WorkingDirectory = stateDir;
        ExecStart = "${pkgsSelf.scraper}/bin/roominfo-scraper";
        NoNewPrivileges = true;
        PrivateTmp = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        ReadWritePaths = [ stateDir ];
      };
    };

    systemd.timers.roominfo-scraper = {
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = "${cfg.schedule} Europe/Zurich";
        OnBootSec = "2min"; # populate data.json soon after first deploy
        Persistent = true;
        RandomizedDelaySec = "5min";
      };
    };

    services.nginx = lib.mkIf (cfg.webServer == "nginx") {
      enable = true;
      virtualHosts.${cfg.hostName} = {
        root = cfg.siteRoot;
        locations."= /data/data.json" = {
          alias = cfg.dataFile;
          extraConfig = ''
            add_header Cache-Control no-cache;
            gzip on;
            gzip_types application/json;
          '';
        };
        locations."/assets/".extraConfig = "expires 7d;";
      };
    };
  };
}
