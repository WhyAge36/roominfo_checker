{
  description = "Sick Room Finder: ETH room occupancy timetable (self-hosted)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" "x86_64-darwin" "aarch64-darwin" ];
      forAll = f: nixpkgs.lib.genAttrs systems (s: f nixpkgs.legacyPackages.${s});
    in
    {
      packages = forAll (pkgs: rec {
        # Static Jekyll site (layout + sass). data.json is served separately at runtime.
        site = pkgs.stdenvNoCC.mkDerivation {
          pname = "roominfo-site";
          version = "2.0";
          src = ./docs;
          nativeBuildInputs = [ pkgs.jekyll ];
          buildPhase = ''
            export HOME=$TMPDIR LC_ALL=C.UTF-8 LANG=C.UTF-8
            jekyll build --source . --destination $out --disable-disk-cache
          '';
          dontInstall = true;
        };

        scraper = pkgs.writeShellApplication {
          name = "roominfo-scraper";
          runtimeInputs = [ (pkgs.python3.withPackages (p: [ p.requests ])) ];
          text = ''exec python ${./checker_script/main.py} "$@"'';
        };

        default = site;
      });

      nixosModules.default = import ./nix/module.nix self;
    };
}
