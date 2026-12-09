{
  description = "Juniper Ansible automation devShell";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      system = "x86_64-linux"; # or "aarch64-darwin"
      pkgs = nixpkgs.legacyPackages.${system};
      pyEnv = pkgs.python3.withPackages (ps: with ps; [
        junos-eznc
        jxmlease
        ncclient
        paramiko
        jinja2
        pyyaml
      ]);
    in
    {
      devShells.${system}.default = pkgs.mkShell {
        buildInputs = with pkgs; [
          ansible
          ansible-lint
          pyEnv
        ];

        shellHook = ''
          export ANSIBLE_HOST_KEY_CHECKING=False
          export ANSIBLE_RETRY_FILES_ENABLED=False
          export ANSIBLE_COLLECTIONS_PATH="$PWD/collections:$HOME/.ansible/collections"

          if [ ! -d "$PWD/collections/ansible_collections/junipernetworks/junos" ]; then
            ansible-galaxy collection install junipernetworks.junos -p "$PWD/collections"
          fi
        '';
      };
    };
}
