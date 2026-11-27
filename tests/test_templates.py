"""Check rendered sources for both supported architectures without applying them."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from template_helpers import ROOT, render_template


class TemplateTests(unittest.TestCase):
    def test_shell_and_python_syntax_on_both_architectures(self):
        fish = shutil.which("fish")
        shellcheck = shutil.which("shellcheck")
        if not fish or not shellcheck:
            self.skipTest("fish and ShellCheck are required")
        for path in sorted(ROOT.rglob("*")):
            relative = path.relative_to(ROOT)
            if not path.is_file() or ".git" in relative.parts or "tests" in relative.parts:
                continue
            name = path.name.removesuffix(".tmpl")
            is_fish = name.endswith(".fish") or name.startswith("dot_fish_")
            is_shell = name.endswith(".sh") or name in ("executable_neomutt", "executable_zoxide")
            is_python = path.name.endswith(".py.tmpl")
            if not (is_fish or is_shell or is_python):
                continue
            for arch in (("arm64", "amd64") if path.suffix == ".tmpl" else ("arm64",)):
                with self.subTest(path=str(relative), arch=arch):
                    text = render_template(relative, arch) if path.suffix == ".tmpl" else path.read_text()
                    if is_python:
                        compile(text, str(relative), "exec")
                        continue
                    commands = ([fish, "--no-config", "--no-execute"],) if is_fish else (
                        ["/bin/bash", "-n"], [shellcheck, "-"],
                    )
                    for command in commands:
                        result = subprocess.run(command, input=text, capture_output=True,
                                                text=True, timeout=15)
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_native_paths_are_consistent_across_rendered_consumers(self):
        consumers = [
            "dot_gitconfig.tmpl", "dot_local/bin/executable_zoxide.tmpl",
            "dot_local/libexec/zoxide-fuzzy.py.tmpl", "dot_local/bin/executable_neomutt.tmpl",
            "private_dot_config/iterm2/install-codex-status.py.tmpl",
            "private_dot_config/iterm2/codex-launch.sh.tmpl",
            "private_dot_config/private_fish/config.fish.tmpl",
            "private_dot_config/private_fish/dot_fish_variables.tmpl",
            "private_dot_config/private_fish/dot_fish_aliases.tmpl",
            "private_dot_codex/AGENTS.md.tmpl", "private_dot_claude/CLAUDE.md.tmpl",
            "run_once_after_05-set-default-shell.sh.tmpl",
        ]
        for arch, expected, absent in (("arm64", "/opt/homebrew", "/opt/local"),
                                       ("amd64", "/opt/local", "/opt/homebrew")):
            for path in consumers:
                with self.subTest(path=path, arch=arch):
                    text = render_template(path, arch)
                    self.assertIn(expected, text)
                    self.assertNotIn(absent, text)

    def test_wrappers_dispatch_to_native_binaries_and_preserve_status(self):
        for arch, prefix in (("arm64", "/opt/homebrew"), ("amd64", "/opt/local")):
            with self.subTest(arch=arch), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                native = home / "native tools/bin"
                native.mkdir(parents=True)
                wrappers = home / ".local/bin"
                wrappers.mkdir(parents=True)
                libexec = home / ".local/libexec"
                libexec.mkdir()
                helper = render_template("dot_local/libexec/zoxide-fuzzy.py.tmpl", arch)
                (libexec / "zoxide-fuzzy.py").write_text(helper.replace(prefix, str(native.parent)))
                for tool in ("zoxide", "neomutt"):
                    binary = native / tool
                    binary.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit "$TEST_NATIVE_STATUS"\n')
                    binary.chmod(0o700)
                    wrapper = wrappers / tool
                    wrapper.write_text(render_template(f"dot_local/bin/executable_{tool}.tmpl", arch)
                                       .replace(prefix, str(native.parent)))
                    wrapper.chmod(0o700)
                    for status in (0, 9):
                        arguments = ["query", "name with spaces"] if tool == "zoxide" else ["-s", "subject with spaces"]
                        result = subprocess.run(
                            [str(wrapper), *arguments], input="", text=True, capture_output=True,
                            env=dict(os.environ, HOME=str(home), TEST_NATIVE_STATUS=str(status)), timeout=15,
                        )
                        self.assertEqual(result.returncode, status, result.stderr)
                        self.assertEqual(result.stdout.splitlines(), arguments)
                    if tool == "zoxide":
                        result = subprocess.run([str(wrapper), "add", "path with spaces"],
                                                input="", text=True, capture_output=True,
                                                env=dict(os.environ, HOME=str(home), TEST_NATIVE_STATUS="0"), timeout=15)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stdout.splitlines(), ["add", "path with spaces"])
