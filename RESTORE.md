# Restore local configuration on a new Mac

Chezmoi restores the shared dotfiles. Keep the optional local files below in a
private backup outside this repository. Review them for the new Mac before
restoring, or recreate them from their purpose below.

## Package managers

Native Intel (`amd64`) chezmoi uses MacPorts at `/opt/local`; Apple Silicon
(`arm64`) uses Homebrew at `/opt/homebrew`. Selection follows architecture,
even if the other manager is installed. Existing packages are not removed.

On Intel, install Apple's Command Line Tools and the official
[MacPorts package for your macOS version](https://www.macports.org/install.php)
first (choose Sequoia for macOS 15). Open a new terminal with `/opt/local/bin`
and `/opt/local/sbin` on PATH, then install the bootstrap tools:

```sh
sudo port -N install chezmoi git
```

The first apply installs the ports in `Macportsfile`. Port names were checked
against the [official index](https://ports.macports.org/) in November 2026.
Some ports may compile from source; an installation failure remains an error
and can be retried with another apply. Authenticate with `sudo -v` immediately
before a direct `chezmoi apply`. Full MacPorts `update.fish` runs `sudo -v`
itself and prompts when needed; `--local` does not request authentication.
Subsequent MacPorts steps use `sudo -n` and fail without prompting if
authorization is unavailable or expires. Update steps still attempt the
remaining work and report failures in the summary.

MacPorts owns Node and npm. Global npm tools use `~/.local` on Intel, without
sudo; `nig` and `nug` use that same prefix and the MacPorts Node even with nvm
active. pnpm is installed by the existing npm installer because its MacPorts
port currently depends on a conflicting Node version. Fisher is bootstrapped
from its official source and included in the Intel fish plugin list. AWS CLI
v2 uses the `py314-awscli2` port and its unversioned `aws` command is selected
during package setup. Pillow uses `/opt/local/bin/python3.14`.

### Intel package gaps

- Not installed automatically: `aider`, `git-recent`, `m-cli`, `tere`, and the
  official Ookla `speedtest` CLI. `speedtest-cli` is a different implementation
  and is not substituted. Install desired extras separately and put any local
  update steps in `~/.config/fish/update.local.fish`.
- `macmon` is Apple Silicon specific and is omitted on Intel.
- Install a Nerd Font and desired GUI apps manually: Ghostty, iTerm2,
  iTermBrowserPlugin, Karabiner-Elements, and Matcha. Kitty is available as a port.
- The Homebrew-specific `Brewfile.local` and `install.local.sh` are preserved
  but are not executed on Intel. Review their contents when migrating. No
  Homebrew installation, package, or directory is deleted by this setup.

## Files to recover

- `~/.config/homebrew/Brewfile.local`: packages needed only on this Mac. Review
  personal apps and tools before restoring the list to an enterprise managed Mac.
- `~/.config/homebrew/install.local.sh`: native installers for local tools. Keep
  this Bash script non-interactive and safe to repeat. It runs after the shared
  and local Brewfiles.
- `~/.gitconfig.local`: Git identity, signing key reference, and local overrides.
  Check `user.name`, `user.email`, and `user.signingkey`; configure access to the
  corresponding signing key separately.
- `~/.config/fish/`: restore any `config.local.fish`, `.fish_aliases.local`, and
  `.fish_variables.local` overrides. Update paths, hostnames, and variables for
  the new machine.
- `~/.config/fish/update.local.fish`: local update steps. Review tool availability
  and paths before running updates.
- `~/.gitignore_global`: ignore rules for this machine. Restore or adjust them
  independently of the shared dotfiles.

## Restore order

1. On Intel, complete the MacPorts prerequisites above. Initialize chezmoi with
   this repository without `--apply`.
2. Restore or recreate the relevant files above before the first apply, so the
   package installer can find the local Brewfile and native installer.
3. Review `chezmoi diff`, then run `chezmoi apply` (on Intel, run `sudo -v` first).
   Apply also runs package installers, login-shell setup, and macOS preference
   scripts; reviewing the
   file diff does not preview those scripts' effects.
4. If the first apply installed optional tools, open a new fish session and run
   `chezmoi apply` again to refresh instructions gated on tool availability.
5. Sign in to tools again as needed. Check Git identity, signing-key access, and
   local command paths before using the restored setup.
