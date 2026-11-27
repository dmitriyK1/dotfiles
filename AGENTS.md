# Repository instructions

This is a chezmoi source repository for macOS dotfiles using fish, Homebrew at
`/opt/homebrew` on Apple Silicon, and MacPorts at `/opt/local` on Intel. It is
used on both personal and enterprise managed Macs.

## Source layout and chezmoi

- Edit files in this repository. Apply changes to the live home directory or
  system only when the user requests it; `chezmoi apply` and `chezmoi update`
  also run scripts that install packages and change system settings.
- Preserve chezmoi naming conventions: `dot_` becomes `.`, `private_` controls
  permissions, `executable_` marks executable files, and `.tmpl` files are Go
  templates.
- Keep repository-only files in `.chezmoiignore`, including this file, tests,
  `Brewfile`, and `Macportsfile`. Package lists are read from the source directory.
- Use `.chezmoitemplates/package-prefix` for architecture-specific native paths.
  Keep shared packages in `Brewfile` and available Intel equivalents in
  `Macportsfile`; document gaps in `RESTORE.md`. Laptop-specific Homebrew extras
  go in the unmanaged `~/.config/homebrew/Brewfile.local`; the package installer reads
  both and hashes both for change detection. Preserve this local file.
- Native installers for laptop-specific tools go in the optional unmanaged
  `~/.config/homebrew/install.local.sh`, run after both Brewfiles. Its contents
  are also hashed for change detection; keep it non-interactive and repeatable.
- Intel setup requires MacPorts to be installed manually. The full updater
  authenticates with `sudo -v` before using `sudo -n` for MacPorts operations.
  Authenticate before a direct `chezmoi apply`. Keep npm globals in `~/.local`
  on Intel and leave MacPorts-owned npm updates to `port upgrade`.
- Gate optional-tool instructions on tool availability. After installing a new
  tool, rerun `chezmoi apply` to refresh instructions rendered before installation.
- Preserve `before`/`after` script phases and numeric ordering within them.
  Bootstrap scripts must tolerate repeat runs and partial installations.
- `run_onchange` scripts rerun when their rendered contents change. Preserve
  the embedded hashes of `Brewfile` and fish plugin lists in the templates.
- `.chezmoi.toml.tmpl` generates chezmoi's config during initialization; after
  changing it, tell the user to rerun `chezmoi init` to regenerate the config.

## Shell behavior and reliability

- Keep fish code in fish syntax. Scripts using `/bin/bash` must work with
  macOS's bundled Bash 3.2; use macOS-compatible command options.
- Quote paths and arguments, including paths with spaces. Preserve existing
  user configuration when bootstrapping applications.
- In `run_onchange_after_40-macos-defaults.sh`, preference writes are
  best-effort: report individual failures, attempt the remaining writes, and
  exit successfully. Enterprise restrictions must not block chezmoi here.
- Installation failures must remain visible and return a nonzero status so
  chezmoi can retry. Do not extend preference error handling to installers.
- `dot_local/bin/executable_update.fish.tmpl` attempts all update steps, reports
  each result, and returns failure if a required step fails. Preserve this
  behavior and check pipeline statuses when parsing command output.
- Keep credentials, tokens, and machine-specific secrets out of tracked files.

## Verification

- Choose checks that match the change. Use `bash -n` for plain Bash scripts
  and `fish --no-config --no-execute` for fish files. Render `.tmpl` files
  before checking their shell syntax.
- For behavior changes, use relevant tests under `tests/`. The full offline
  suite is `python3 -B -m unittest discover -s tests -v`; fish tests require
  fish, and some tests also require Git or ripgrep. Template checks require
  chezmoi and ShellCheck. Report skipped checks.
- Use temporary homes and command stubs for verification that would otherwise
  install packages, restart services, or change preferences. Existing tests
  follow this pattern.
- Check `git diff --check` and review the diff. Documentation-only changes do
  not require the full test suite.
