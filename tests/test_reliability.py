"""Offline checks: python3 -B -m unittest discover -s tests -v.

Each fish process uses a temporary HOME and mocked update commands, including
the selected package manager's absolute paths and Apple's software updater.
"""

import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from template_helpers import render_template

ROOT = Path(__file__).resolve().parents[1]
FISH = shutil.which("fish")


@unittest.skipUnless(FISH, "fish is required")
class FishTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="chezmoi-regression-")
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        fish_wrapper = self.bin / "fish"
        fish_wrapper.write_text(f'#!/bin/sh\nexec {shlex.quote(FISH)} "$@"\n')
        fish_wrapper.chmod(0o700)
        self.env = dict(os.environ)
        self.env.update(
            HOME=str(self.home),
            XDG_CONFIG_HOME=str(self.home / ".config"),
            XDG_CACHE_HOME=str(self.home / ".cache"),
            XDG_DATA_HOME=str(self.home / ".local/share"),
            XDG_STATE_HOME=str(self.home / ".local/state"),
            PATH=f"{self.bin}:/usr/bin:/bin:/usr/sbin:/sbin",
        )

    def run_fish(self, code, args=()):
        return subprocess.run(
            [FISH, "--no-config", "-c", code, "--", *args], env=self.env,
            text=True, capture_output=True, timeout=15,
        )


class UpdateTests(FishTest):
    def setUp(self):
        super().setUp()
        self.calls = self.home / "calls"
        self.env.update(
            TEST_CALLS=str(self.calls), TEST_FAIL_COMMAND="",
            TEST_NPM_STATUS="0", TEST_NPM_OUTPUT="", TEST_CUT_STATUS="0",
            TMPDIR=str(self.home),
        )
        # Some macOS versions ignore TMPDIR with -t; keep step logs inside the test home.
        mktemp = self.bin / "mktemp"
        mktemp.write_text('''#!/bin/sh
if [ "$1" = -t ]; then
    set -- "$TMPDIR/$2"
fi
exec /usr/bin/mktemp "$@"
''')
        mktemp.chmod(0o700)
        self.stub = self.bin / "stub"
        self.stub.write_text("""#!/bin/sh
tool=$1
shift
printf '%s\n' "$tool $*" >> "$TEST_CALLS"
if [ "$tool $*" = "$TEST_FAIL_COMMAND" ]; then exit 9; fi
if [ "$tool" = npm ] && [ "$1" = outdated ]; then
    printf '%s' "$TEST_NPM_OUTPUT"
    exit "$TEST_NPM_STATUS"
fi
if [ "$tool" = cut ]; then
    if [ "$TEST_CUT_STATUS" != 0 ]; then exit "$TEST_CUT_STATUS"; fi
    exec /usr/bin/cut "$@"
fi
exit 0
""")
        self.stub.chmod(0o700)

    def run_update(self, optional=False, args=(), arch="arm64", port_present=True):
        names = [
            "brew", "chezmoi", "atuin", "nvim", "fisher",
            "fish_update_completions", "cut",
        ]
        if optional:
            names += ["uv", "rustup"]
        prelude = "".join(
            f"function {name}; command {shlex.quote(str(self.stub))} {name} $argv; end\n"
            for name in names
        )
        for function, tool in [("__test_softwareupdate", "softwareupdate")]:
            prelude += (
                f"function {function}; command {shlex.quote(str(self.stub))} "
                f"{tool} $argv; end\n"
            )
        npm = self.bin / "npm"
        npm.write_text(f'#!/bin/sh\nexec {shlex.quote(str(self.stub))} npm "$@"\n')
        npm.chmod(0o700)
        sudo = self.bin / "sudo"
        sudo.write_text('''#!/bin/sh
if [ "$1" = -v ]; then
    printf 'sudo -v\n' >> "$TEST_CALLS"
    exit "${TEST_SUDO_STATUS:-0}"
fi
[ "$1" = -n ] || exit 7
if [ "${TEST_SUDO_STATUS:-0}" != 0 ]; then exit "$TEST_SUDO_STATUS"; fi
shift
exec "$@"
''')
        sudo.chmod(0o700)
        if arch == "amd64":
            if port_present:
                port = self.bin / "port"
                port.write_text(f'#!/bin/sh\nexec {shlex.quote(str(self.stub))} port "$@"\n')
                port.chmod(0o700)
        script = render_template("dot_local/bin/executable_update.fish.tmpl", arch, self.env)
        script = script.replace("/opt/homebrew", str(self.home)).replace("/opt/local", str(self.home))
        script = script.replace("/usr/sbin/softwareupdate", "__test_softwareupdate")
        return self.run_fish(prelude + script, args=args)

    def test_macports_updates_and_npm_prefix_without_homebrew(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        local_update.write_text('echo "brew upgraded=$__update_brew_upgraded"\n')
        self.set_outdated()
        self.stub.write_text(self.stub.read_text().replace(
            'tool=$1', 'printf "prefix=%s\\n" "${NPM_CONFIG_PREFIX-}" >> "$TEST_CALLS"\ntool=$1',
        ))
        result = self.run_update(arch="amd64")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls.read_text()
        self.assertEqual(calls.count("sudo -v\n"), 1)
        self.assertLess(calls.index("sudo -v\n"), calls.index("port -N selfupdate"))
        self.assertIn("sudo authentication: OK", result.stdout)
        self.assertIn("port -N selfupdate\nport -N upgrade outdated", calls.replace("prefix=\n", ""))
        self.assertNotIn("brew ", calls)
        self.assertNotIn("npm install -g npm@latest", calls)
        self.assertIn(f"prefix={self.home}/.local\nnpm outdated", calls)
        self.assertIn(f"prefix={self.home}/.local\nnpm install -g pkg@2.0.0 @scope/pkg@3.0.0", calls)
        self.assertIn("brew upgraded=0", result.stdout)
        self.assertIn("npm self-update: SKIPPED (managed by MacPorts)", result.stdout)

    def test_macports_failures_preserve_summary_and_later_updates(self):
        for failure in ("port -N selfupdate", "port -N upgrade outdated"):
            with self.subTest(failure=failure):
                self.env["TEST_FAIL_COMMAND"] = failure
                result = self.run_update(arch="amd64")
                self.assertEqual(result.returncode, 1, result.stderr)
                label = "port selfupdate" if "selfupdate" in failure else "port upgrade outdated"
                self.assertIn(f"{label}: FAILED (exit 9)", result.stdout)
                self.assertIn("Apple updates: OK", result.stdout)

    def test_macports_missing_or_sudo_denied_does_not_run_homebrew(self):
        for denied in (False, True):
            with self.subTest(denied=denied):
                self.calls.unlink(missing_ok=True)
                self.env["TEST_SUDO_STATUS"] = "1" if denied else "0"
                result = self.run_update(arch="amd64", port_present=denied)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("port selfupdate: FAILED", result.stdout)
                self.assertIn("port upgrade outdated: FAILED", result.stdout)
                if denied:
                    self.assertIn("sudo authentication: FAILED (exit 1)", result.stdout)
                self.assertIn("Apple updates: OK", result.stdout)
                self.assertNotIn("brew ", self.calls.read_text())

    def test_macports_local_only_needs_no_sudo_or_package_manager(self):
        result = self.run_update(arch="amd64", args=("--local",), port_present=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.calls.exists())
        self.assertIn("local updates: SKIPPED (not configured)", result.stdout)

    def set_outdated(self):
        self.env["TEST_NPM_STATUS"] = "1"
        self.env["TEST_NPM_OUTPUT"] = (
            "/prefix/pkg:pkg@2.0.0:pkg@1.0.0:pkg@2.0.0:global\n"
            "/prefix/@scope/pkg:@scope/pkg@3.0.0:@scope/pkg@2.0.0:"
            "@scope/pkg@3.0.0:global\n"
        )

    def test_full_run_log_captures_output_and_preserves_failure(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        logs = []
        for status in [0, 9]:
            with self.subTest(status=status):
                local_update.write_text(
                    'echo "local stdout"\n'
                    'echo "local stderr" >&2\n'
                    f'return {status}\n'
                )
                result = self.run_update(args=("--local",))
                self.assertEqual(result.returncode, int(status != 0), result.stderr)
                log = Path(result.stdout.splitlines()[0].removeprefix("Full update log: "))
                self.assertEqual(log.parent, self.home / "Library/Logs/update")
                self.assertEqual(log.suffix, ".log")
                self.assertEqual(log.stat().st_mode & 0o777, 0o600)
                self.assertEqual(log.read_text(), result.stdout)
                self.assertIn("local stdout", log.read_text())
                self.assertIn("local stderr", log.read_text())
                self.assertIn(">>> update summary", log.read_text())
                clean_log = Path(result.stdout.splitlines()[1].removeprefix("Readable update log: "))
                self.assertEqual(clean_log.name, log.stem + ".clean.log")
                self.assertEqual(clean_log.stat().st_mode & 0o777, 0o600)
                self.assertIn("local stderr", clean_log.read_text())
                self.assertIn(">>> update summary", clean_log.read_text())
                logs.append(log)
        self.assertNotEqual(*logs)

    def test_readable_log_removes_terminal_controls_and_progress(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        local_update.write_text(
            'printf "\\e[31mkeep stdout\\e[0m\\n"\n'
            'printf "\\e]0;window title\\a"\n'
            'printf "\\r 1 / 2 : one.1\\r\\n\\r 2 / 2 : two.1\\r\\n"\n'
            'printf "[plugin] fetch | remote: Counting objects: 50%% (1/2)\\r\\n"\n'
            'printf "remote: Compressing objects: 50%% (1/2)\\r\\n"\n'
            'printf "Receiving objects: 50%% (1/2)\\rReceiving objects: 100%% (2/2), done.\\n"\n'
            'printf "[plugin] fetch | Resolving deltas: 50%% (1/2)\\n"\n'
            'printf "[plugin] checkout | Updating files: 50%% (1/2)\\n"\n'
            'echo "[plugin] checkout | Updating files: 100% (2/2), done."\n'
            'echo "warning: Receiving objects: 50% (1/2)"\n'
            'echo "[p.nvim]    fetch | Running task fetch"\n'
            'echo "[p.nvim]    fetch | Finished task fetch in 586ms"\n'
            'echo "[p.nvim] checkout | Previous HEAD position was 000000 keep previous"\n'
            'echo "[q.nvim] checkout | HEAD is now at fff000 unchanged checkout"\n'
            'echo "[p.nvim] checkout | HEAD is now at abc123 keep checkout"\n'
            'echo "[p.nvim] checkout | HEAD is now at abc123 repeated checkout"\n'
            'echo "Installing owner/plugin"\n'
            'echo "           /home/functions/plugin_file.fish"\n'
            'echo "    /keep/path with words"\n'
            'printf "\\n\\n\\nkeep section\\n\\n\\n"\n'
            'echo "keep warning" >&2\n'
            'printf "\\e[2J\\e[Hdone\\n"\n'
        )
        result = self.run_update(args=("--local",))
        self.assertEqual(result.returncode, 0, result.stderr)
        raw = Path(result.stdout.splitlines()[0].removeprefix("Full update log: "))
        clean = Path(result.stdout.splitlines()[1].removeprefix("Readable update log: "))
        self.assertIn(b"\x1b[31m", raw.read_bytes())
        self.assertIn(b"\r 1 / 2 : one.1", raw.read_bytes())
        self.assertIn("[plugin] fetch | remote: Counting objects: 50% (1/2)", raw.read_text())
        cleaned = clean.read_text()
        self.assertNotIn("\n\n\n", cleaned)
        for removed in ["\x1b", "\r", "one.1", "two.1", "window title",
                        "Counting objects:", "Compressing objects:", "Resolving deltas:",
                        "Updating files: 50%", "\nReceiving objects: 50%",
                        "Running task", "Finished task", "unchanged checkout",
                        "repeated checkout", "plugin_file.fish"]:
            self.assertNotIn(removed, cleaned)
        for kept in ["keep stdout", "keep section", "keep warning", "done", ">>> update summary",
                     "[p.nvim] checkout | Previous HEAD position was 000000 keep previous",
                     "[p.nvim] checkout | HEAD is now at abc123 keep checkout",
                     "Installing owner/plugin", "    /keep/path with words",
                     "Receiving objects: 100% (2/2), done.",
                     "[plugin] checkout | Updating files: 100% (2/2), done.",
                     "warning: Receiving objects: 50% (1/2)"]:
            self.assertIn(kept, cleaned)

    def test_readable_log_failure_preserves_raw_log_and_reports_failure(self):
        self.env["PERL5OPT"] = "--invalid-option"
        result = self.run_update(args=("--local",))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Writing readable update log failed", result.stderr)
        raw = Path(result.stdout.splitlines()[0].removeprefix("Full update log: "))
        self.assertIn(">>> update summary", raw.read_text())

    def test_step_timestamps_and_elapsed_times_include_failures(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        local_update.write_text(
            'function slow_failure; sleep 1; return 9; end\n'
            'update_step "slow failure" slow_failure\n'
            'update_step later true\n'
        )
        result = self.run_update(args=("--local",))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stdout, r"\[\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\] slow failure")
        self.assertRegex(result.stdout, r"slow failure: FAILED \(exit 9\) \([1-9]\d* s\)")
        self.assertRegex(result.stdout, r"later: OK \(\d+ s\)")

    def test_step_output_without_trailing_newline_keeps_next_header_separate(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        local_update.write_text(
            "update_step nonl printf 'no newline'\n"
            'update_step next true\n'
        )
        result = self.run_update(args=("--local",))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"no newline\n\[\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\] next\n")

    def test_local_hook_knows_whether_shared_brew_upgrade_succeeded(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        local_update.write_text('echo "shared brew upgraded=$__update_brew_upgraded"\n')
        for args, failed_command, expected in [
            ((), "", 1),
            (("--local",), "", 0),
            ((), "brew upgrade --greedy-auto-updates --yes", 0),
        ]:
            with self.subTest(args=args, failed_command=failed_command):
                self.env["TEST_FAIL_COMMAND"] = failed_command
                result = self.run_update(args=args)
                self.assertEqual(result.returncode, int(bool(failed_command)), result.stderr)
                self.assertIn(f"shared brew upgraded={expected}", result.stdout)

    def test_local_hook_knows_whether_shared_uv_upgrade_succeeded(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        local_update.write_text('echo "shared uv upgraded=$__update_uv_upgraded"\n')
        for optional, args, failed_command, expected in [
            (True, (), "", 1),
            (False, (), "", 0),
            (True, ("--local",), "", 0),
            (True, (), "uv tool upgrade --all", 0),
        ]:
            with self.subTest(optional=optional, args=args, failed_command=failed_command):
                self.env["TEST_FAIL_COMMAND"] = failed_command
                result = self.run_update(optional=optional, args=args)
                self.assertEqual(result.returncode, int(bool(failed_command)), result.stderr)
                self.assertIn(f"shared uv upgraded={expected}", result.stdout)

    def test_full_run_log_creation_failure_runs_no_updates(self):
        mktemp = self.bin / "mktemp"
        mktemp.write_text('#!/bin/sh\necho "log creation failed" >&2\nexit 1\n')
        mktemp.chmod(0o700)
        result = self.run_update()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("log creation failed", result.stderr)
        self.assertFalse(self.calls.exists())

    def test_full_run_log_write_failure_is_reported(self):
        tee = self.bin / "tee"
        tee.write_text('#!/bin/sh\n/usr/bin/tee "$@"\nexit 7\n')
        tee.chmod(0o700)
        result = self.run_update(args=("--local",))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Writing full update log failed (exit 7)", result.stderr)
        self.assertIn(">>> update summary", result.stdout)

    def test_success_and_optional_skips(self):
        result = self.run_update()
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = result.stdout.split(">>> update summary", 1)[1]
        self.assertEqual(summary.count(": OK"), 13)
        self.assertIn("uv: SKIPPED (not installed)", summary)
        self.assertIn("rustup: SKIPPED (not installed)", summary)
        self.assertIn("all global npm packages are up to date", result.stdout)
        calls = self.calls.read_text()
        self.assertLess(calls.index("npm install -g npm@latest"), calls.index("npm outdated"))
        self.assertNotIn("npm install", calls.replace("npm install -g npm@latest\n", ""))

    def test_local_updates_are_sourced_and_reported(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        for status in [0, 9]:
            with self.subTest(status=status):
                local_update.write_text(
                    'echo "local hook ran"\n'
                    f'return {status}\n'
                )
                result = self.run_update()
                self.assertEqual(result.returncode, int(status != 0), result.stderr)
                self.assertIn("local hook ran", result.stdout)
                outcome = "OK" if status == 0 else "FAILED (exit 9)"
                summary = result.stdout.split(">>> update summary", 1)[1]
                self.assertIn(f"local updates: {outcome}", summary)

    def test_each_step_failure_is_reported_and_later_steps_run(self):
        steps = {
            "brew update": "brew update",
            "brew upgrade --greedy-auto-updates --yes": "brew upgrade",
            "brew cleanup": "brew cleanup",
            "brew tap --repair": "brew tap --repair",
            "chezmoi update": "chezmoi update",
            "atuin sync": "atuin sync",
            "nvim --headless +Lazy! sync +lua pcall(require, 'mason'); require('nvim-treesitter').update():wait(300000) +UpdateRemotePlugins +qa": "neovim plugins",
            "nvim --headless +lua require('mason_upgrade') +qa": "mason packages",
            "fisher update": "fisher update",
            "fish_update_completions ": "fish completions",
            "npm install -g npm@latest": "npm self-update",
            "softwareupdate --all --install --force": "Apple updates",
        }
        for command, label in steps.items():
            with self.subTest(command=command):
                self.calls.unlink(missing_ok=True)
                self.env["TEST_FAIL_COMMAND"] = command
                result = self.run_update()
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"{label}: FAILED (exit 9)", result.stdout)
                self.assertIn("softwareupdate --all --install --force", self.calls.read_text())

    def test_local_only_skips_shared_updates(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        local_update.write_text('update_step "local tool" echo "local hook ran"\n')
        result = self.run_update(optional=True, args=("--local",))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.calls.exists(), "shared update commands must not run")
        self.assertIn("local hook ran", result.stdout)
        self.assertIn("local tool: OK", result.stdout)
        self.assertIn("local updates: OK", result.stdout)

    def test_local_only_reports_missing_script(self):
        result = self.run_update(args=("--local",))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.calls.exists())
        self.assertIn("local updates: SKIPPED (not configured)", result.stdout)

    def test_local_only_retains_failure_log_and_runs_later_steps(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        local_update.write_text(
            'function fail_local; echo "local tool failed" >&2; return 9; end\n'
            'update_step "local tool" fail_local\n'
            'update_step later echo "later update ran"\n'
        )
        result = self.run_update(args=("--local",))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(self.calls.exists())
        self.assertIn("later: OK", result.stdout)
        summary = result.stdout.split(">>> update summary", 1)[1]
        failure = next(line for line in summary.splitlines() if "local tool: FAILED" in line)
        log = Path(failure.split(" — log: ", 1)[1])
        self.assertEqual(log.read_text(), "local tool failed\n")

    def test_invalid_arguments_run_no_updates(self):
        for args in [("--unknown",), ("unexpected",)]:
            with self.subTest(args=args):
                result = self.run_update(args=args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertFalse(self.calls.exists())
                self.assertTrue(result.stderr)

    def test_failed_local_step_keeps_diagnostics_after_terminal_redraw(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        local_update.write_text(
            'function fail_codex\n'
            '    echo "Codex download failed" >&2\n'
            '    return 9\n'
            'end\n'
            'update_step Codex fail_codex\n'
            'printf "\\e[2J\\e[H"\n'
            'update_step later echo "later update ran"\n'
        )
        result = self.run_update()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("later update ran", result.stdout)
        summary = result.stdout.split(">>> update summary", 1)[1]
        failure = next(line for line in summary.splitlines() if "Codex: FAILED" in line)
        log = Path(failure.split(" — log: ", 1)[1])
        self.assertEqual(log.read_text(), "Codex download failed\n")
        self.assertEqual(list(self.home.glob("update.*")), [log])

    def test_log_creation_failure_is_reported_and_later_steps_run(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        local_update.write_text(
            'function mktemp; return 1; end\n'
            'update_step Codex echo "must not run without logging"\n'
            'functions -e mktemp\n'
            'update_step later echo "later update ran"\n'
        )
        result = self.run_update()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Codex: FAILED (could not create log)", result.stdout)
        self.assertNotIn("must not run without logging", result.stdout)
        self.assertIn("later: OK", result.stdout)

    def test_log_write_failure_is_reported_and_later_steps_run(self):
        local_update = self.home / ".config/fish/update.local.fish"
        local_update.parent.mkdir(parents=True)
        local_update.write_text(
            'function tee; command cat >/dev/null; return 7; end\n'
            'update_step Codex echo "update succeeded"\n'
            'functions -e tee\n'
            'update_step later echo "later update ran"\n'
        )
        result = self.run_update()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Codex: FAILED (exit 7)", result.stdout)
        self.assertIn("later: OK", result.stdout)

    def test_outdated_packages_are_installed_with_scoped_names(self):
        self.set_outdated()
        result = self.run_update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("npm install -g pkg@2.0.0 @scope/pkg@3.0.0", self.calls.read_text())
        self.assertIn("global npm packages: OK", result.stdout)
        self.assertNotIn("all global npm packages are up to date", result.stdout)

    def test_npm_failure_is_not_reported_as_up_to_date(self):
        for status in ["1", "2", "127"]:
            with self.subTest(status=status):
                self.calls.unlink(missing_ok=True)
                self.env["TEST_NPM_STATUS"] = status
                result = self.run_update()
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"global npm packages: FAILED (exit {status})", result.stdout)
                self.assertNotIn("all global npm packages are up to date", result.stdout)
                self.assertNotIn("npm install", self.calls.read_text().replace("npm install -g npm@latest\n", ""))
                self.assertIn("Apple updates: OK", result.stdout)

    def test_cut_failure_is_reported(self):
        self.set_outdated()
        self.env["TEST_CUT_STATUS"] = "3"
        result = self.run_update()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("global npm packages: FAILED (exit 3)", result.stdout)
        self.assertNotIn("npm install", self.calls.read_text().replace("npm install -g npm@latest\n", ""))

    def test_npm_install_failure_is_reported(self):
        self.set_outdated()
        self.env["TEST_FAIL_COMMAND"] = "npm install -g pkg@2.0.0 @scope/pkg@3.0.0"
        result = self.run_update()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("global npm packages: FAILED (exit 9)", result.stdout)
        self.assertIn("Apple updates: OK", result.stdout)

    def test_optional_tools_success_and_failures(self):
        result = self.run_update(optional=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("uv self update", self.calls.read_text())
        for label in ["uv tool upgrade", "rustup update"]:
            self.assertIn(f"{label}: OK", result.stdout)
        for command, label in [
            ("uv tool upgrade --all", "uv tool upgrade"),
            ("rustup update", "rustup update"),
        ]:
            with self.subTest(command=command):
                self.env["TEST_FAIL_COMMAND"] = command
                result = self.run_update(optional=True)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"{label}: FAILED (exit 9)", result.stdout)
                self.assertIn("Apple updates: OK", result.stdout)


class AliasCacheTests(FishTest):
    def setUp(self):
        super().setUp()
        self.alias_dir = self.home / ".config/fish"
        self.alias_dir.mkdir(parents=True)
        self.main = self.alias_dir / ".fish_aliases"
        self.local = self.alias_dir / ".fish_aliases.local"
        self.cache = self.home / ".cache/fish/aliases.fish"
        self.main.write_text("""abbr -a shared base-command
alias basealias 'printf base-alias'
if test -f ~/.config/fish/.fish_aliases.local
    source ~/.config/fish/.fish_aliases.local
end
""")
        # Exercise production code without starting unrelated integrations.
        config = render_template("private_dot_config/private_fish/config.fish.tmpl", env=self.env)
        self.block = config[
            config.index("    # defining aliases"):
            config.index("    [ -f $HOME/.config/fish/config.local.fish ]")
        ]
        self.inspect = """
printf '\nBASE_ALIAS='
basealias
printf '\nSHARED_ABBR='
abbr --query shared
printf '%s\n' $status
printf 'LOCAL_ABBR='
abbr --query localabbr
printf '%s\n' $status
if functions -q shared
    printf 'SHARED_FUNCTION='
    shared
    echo
end
"""

    def load(self):
        result = self.run_fish(self.block + self.inspect)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def write_local(self):
        self.local.write_text("alias shared 'printf local-alias'\nabbr -a localabbr local-command\n")

    def test_first_load_and_cache_reuse(self):
        result = self.load()
        self.assertEqual(result.stderr, "")
        self.assertIn("BASE_ALIAS=base-alias", result.stdout)
        self.assertIn("SHARED_ABBR=0", result.stdout)
        self.assertTrue(self.cache.read_text().startswith("# aliases-v1 local=missing\n"))
        before = (self.cache.read_bytes(), self.cache.stat().st_mtime_ns)
        self.load()
        self.assertEqual(before, (self.cache.read_bytes(), self.cache.stat().st_mtime_ns))

    def test_local_creation_and_alias_over_abbreviation(self):
        self.load()
        self.write_local()
        # Presence must invalidate the cache even with an old local timestamp.
        older = self.cache.stat().st_mtime_ns - 2_000_000_000
        os.utime(self.local, ns=(older, older))
        result = self.load()
        self.assertEqual(result.stderr, "")
        self.assertIn("SHARED_ABBR=1", result.stdout)
        self.assertIn("SHARED_FUNCTION=local-alias", result.stdout)
        self.assertIn("LOCAL_ABBR=0", result.stdout)
        self.assertTrue(self.cache.read_text().startswith("# aliases-v1 local=present\n"))

    def test_local_deletion_removes_cached_overrides(self):
        self.write_local()
        self.load()
        self.local.unlink()
        result = self.load()
        self.assertEqual(result.stderr, "")
        self.assertIn("SHARED_ABBR=0", result.stdout)
        self.assertIn("LOCAL_ABBR=1", result.stdout)
        self.assertNotIn("SHARED_FUNCTION=", result.stdout)
        self.assertNotIn("local-alias", self.cache.read_text())

    def test_changes_to_either_file_rebuild_cache(self):
        self.write_local()
        self.load()
        for file, old, new, expected in [
            (self.main, "base-alias", "new-base", "BASE_ALIAS=new-base"),
            (self.local, "local-alias", "new-local", "SHARED_FUNCTION=new-local"),
        ]:
            with self.subTest(file=file.name):
                newer = self.cache.stat().st_mtime_ns + 2_000_000_000
                file.write_text(file.read_text().replace(old, new))
                os.utime(file, ns=(newer, newer))
                self.assertIn(expected, self.load().stdout)

    def test_old_cache_without_header_is_migrated(self):
        self.cache.parent.mkdir(parents=True)
        self.cache.write_text("abbr -a stale old-command\n")
        result = self.load()
        self.assertEqual(result.stderr, "")
        self.assertNotIn("stale", self.cache.read_text())
        self.assertTrue(self.cache.read_text().startswith("# aliases-v1 local=missing\n"))

    def test_generation_failure_keeps_old_file_and_loads_source(self):
        self.load()
        previous = self.cache.read_bytes()
        newer = self.cache.stat().st_mtime_ns + 2_000_000_000
        self.main.write_text("alias basealias 'printf fallback-alias'\nreturn 7\n")
        os.utime(self.main, ns=(newer, newer))
        result = self.load()
        self.assertIn("could not rebuild aliases cache", result.stderr)
        self.assertIn("BASE_ALIAS=fallback-alias", result.stdout)
        self.assertEqual(self.cache.read_bytes(), previous)
        self.assertEqual(list(self.cache.parent.glob("aliases.fish.*")), [])

    def test_concurrent_shells_publish_complete_cache(self):
        # Force both generators to overlap rather than relying on scheduling.
        started = self.home / "generators"
        self.env.update(TEST_GENERATORS=str(started), TEST_REAL_FISH=FISH)
        wrapper = self.bin / "fish"
        wrapper.write_text("""#!/bin/sh
printf 'started\n' >> "$TEST_GENERATORS"
attempt=0
while [ "$(wc -l < "$TEST_GENERATORS")" -lt 2 ]; do
    attempt=$((attempt + 1))
    if [ "$attempt" -gt 200 ]; then exit 8; fi
    sleep 0.01
done
exec "$TEST_REAL_FISH" "$@"
""")
        wrapper.chmod(0o700)
        processes = []
        try:
            for _ in range(2):
                processes.append(subprocess.Popen(
                    [FISH, "--no-config", "-c", self.block + self.inspect],
                    env=self.env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                ))
            for process in processes:
                stdout, stderr = process.communicate(timeout=15)
                self.assertEqual(process.returncode, 0, stderr)
                self.assertEqual(stderr, "")
                self.assertIn("BASE_ALIAS=base-alias", stdout)
        finally:
            for process in processes:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
        self.assertEqual(list(self.cache.parent.glob("aliases.fish.*")), [])
        checked = subprocess.run(
            [FISH, "--no-config", "--no-execute", str(self.cache)],
            env=self.env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(checked.returncode, 0, checked.stderr)


if __name__ == "__main__":
    unittest.main()
