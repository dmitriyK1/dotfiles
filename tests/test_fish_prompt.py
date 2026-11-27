"""Fish prompt bootstrap checks, with no downloads or live home changes."""

import subprocess
import shlex
from pathlib import Path
import shutil

from test_reliability import FISH, FishTest
from template_helpers import render_template


class FishPromptInstallTests(FishTest):
    def setUp(self):
        super().setUp()
        # The host's fish may have a Homebrew-provided Fisher autoload directory.
        (self.bin / "fish").write_text(
            f'#!/bin/sh\nexec {shlex.quote(FISH)} --init-command '
            "'set -g fish_function_path \"$HOME/.config/fish/functions\" $__fish_data_dir/functions' \"$@\"\n"
        )
        self.calls = self.home / "prompt-calls"
        self.env.update(
            TEST_CALLS=str(self.calls), TEST_INSTALL_STATUS="0",
            TEST_CONFIGURE_STATUS="0", TEST_PLUGIN_PRESENT="1",
            TEST_FISHER_PRESENT="1",
        )
        functions = self.home / ".config/fish/functions"
        functions.mkdir(parents=True)
        (functions / "fisher.fish").write_text("""function fisher
    echo fisher >>$TEST_CALLS
    test $TEST_INSTALL_STATUS -eq 0; or exit $TEST_INSTALL_STATUS
    if test $TEST_PLUGIN_PRESENT = 1; and not contains -- ilancosman/tide@v6 $_fisher_plugins
        set -Ua _fisher_plugins ilancosman/tide@v6
    end
    if test -f ~/.config/fish/fish_plugins; and contains -- jorgebucaran/fisher (cat ~/.config/fish/fish_plugins)
        # Fisher skips conflicting unowned files but can still exit successfully.
        if not contains -- jorgebucaran/fisher $_fisher_plugins; and test -e ~/.config/fish/functions/fisher.fish
            echo 'fisher: Cannot install "jorgebucaran/fisher": conflicting files' >&2
            exit 0
        end
        if test $TEST_FISHER_PRESENT = 1
            functions fisher > ~/.config/fish/functions/fisher.fish
            contains -- jorgebucaran/fisher $_fisher_plugins; or set -Ua _fisher_plugins jorgebucaran/fisher
        end
    end
    # Tide's fish_prompt exits the installer process when sourced.
    exit 0
end
""")
        (functions / "tide.fish").write_text("""function tide
    echo tide >>$TEST_CALLS
    return $TEST_CONFIGURE_STATUS
end
""")
        self.omf = self.home / ".local/share/omf"
        self.omf.mkdir(parents=True)
        self.loader = self.home / ".config/fish/conf.d/omf.fish"
        self.loader.parent.mkdir()
        self.loader.write_text("# Old theme loader\n")
        self.script = self.home / "install-prompt.sh"
        template = render_template("run_onchange_after_20-install-fish-plugins.sh.tmpl", env=self.env)
        template = template.replace("/opt/homebrew", str(self.home))
        self.script.write_text(template)

    def use_macports(self):
        self.script.write_text(render_template(
            "run_onchange_after_20-install-fish-plugins.sh.tmpl", "amd64", self.env,
        ).replace("/opt/local", str(self.home)))
        plugins = self.home / ".config/fish/fish_plugins"
        plugins.write_text(render_template("private_dot_config/private_fish/fish_plugins.tmpl", "amd64"))

    def test_macports_updates_existing_fisher_without_downloading(self):
        self.use_macports()
        curl = self.bin / "curl"
        curl.write_text("#!/bin/sh\nexit 8\n")
        curl.chmod(0o700)
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls.read_text().splitlines(), ["fisher", "tide"])
        managed = subprocess.run([str(self.bin / "fish"), "-c",
                                  'contains -- jorgebucaran/fisher $_fisher_plugins'],
                                 env=self.env, capture_output=True, text=True, timeout=15)
        self.assertEqual(managed.returncode, 0, result.stderr)
        self.assertNotIn("Cannot install", result.stderr)

    def test_failed_macports_migration_restores_existing_fisher(self):
        self.use_macports()
        fisher = self.home / ".config/fish/functions/fisher.fish"
        original = fisher.read_bytes()
        self.env["TEST_INSTALL_STATUS"] = "7"
        result = self.install()
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(fisher.read_bytes(), original)
        self.assertTrue(self.loader.exists())

    def test_macports_reports_unregistered_fisher_despite_successful_update(self):
        self.use_macports()
        fisher = self.home / ".config/fish/functions/fisher.fish"
        original = fisher.read_bytes()
        self.env["TEST_FISHER_PRESENT"] = "0"
        result = self.install()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Fisher was not installed", result.stderr)
        self.assertEqual(fisher.read_bytes(), original)
        self.assertTrue(self.loader.exists())

    def test_failed_migration_preserves_a_replacement_file_and_original_backup(self):
        self.use_macports()
        fisher = self.home / ".config/fish/functions/fisher.fish"
        fisher.write_text(fisher.read_text().replace(
            "    # Tide's", "    printf 'replacement Fisher\\n' > ~/.config/fish/functions/fisher.fish\n    # Tide's",
        ))
        original = fisher.read_bytes()
        self.env["TEST_FISHER_PRESENT"] = "0"
        result = self.install()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(fisher.read_text(), "replacement Fisher\n")
        backup = Path(result.stderr.split("original preserved at ", 1)[1].splitlines()[0])
        self.addCleanup(shutil.rmtree, backup.parent)
        self.assertEqual(backup.read_bytes(), original)
        self.assertTrue(self.loader.exists())

    def test_macports_bootstraps_fisher_without_losing_the_plugin_list(self):
        self.use_macports()
        fisher = self.home / ".config/fish/functions/fisher.fish"
        downloaded = self.home / "downloaded-fisher.fish"
        downloaded.write_text(fisher.read_text().replace("    # Tide's", '''    if not contains -- jorgebucaran/fisher (cat ~/.config/fish/fish_plugins)
        exit 8
    end
    if not contains -- IlanCosman/tide@v6 (cat ~/.config/fish/fish_plugins)
        exit 8
    end
    cp $TEST_DOWNLOADED_FISHER ~/.config/fish/functions/fisher.fish
    # Tide's'''))
        self.env["TEST_DOWNLOADED_FISHER"] = str(downloaded)
        fisher.unlink()
        curl = self.bin / "curl"
        curl.write_text('''#!/bin/sh
cp "$TEST_DOWNLOADED_FISHER" "$4"
''')
        curl.chmod(0o700)
        plugins = self.home / ".config/fish/fish_plugins"
        original = plugins.read_bytes()
        for missing_registered_file in (False, True):
            if missing_registered_file:
                fisher.unlink()
            for _ in range(2):
                result = self.install()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(plugins.read_bytes(), original)
        self.assertTrue(fisher.exists())
        self.assertEqual(self.calls.read_text().splitlines(), ["fisher", "tide"] * 4)

    def test_failed_fisher_download_keeps_old_prompt_and_propagates(self):
        self.use_macports()
        (self.home / ".config/fish/functions/fisher.fish").unlink()
        curl = self.bin / "curl"
        curl.write_text("#!/bin/sh\nprintf 'partial download' > \"$4\"\nexit 6\n")
        curl.chmod(0o700)
        result = self.install()
        self.assertEqual(result.returncode, 6, result.stderr)
        self.assertFalse(self.calls.exists())
        self.assertTrue(self.loader.exists())

    def install(self):
        return subprocess.run(
            ["/bin/bash", str(self.script)], env=self.env, cwd=self.home,
            capture_output=True, text=True, timeout=15,
        )

    def test_configures_after_installer_exits_and_tolerates_repeat_runs(self):
        for _ in range(2):
            result = self.install()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(self.omf.exists())
            self.assertFalse(self.loader.exists())
        self.assertEqual(self.calls.read_text().splitlines(), ["fisher", "tide"] * 2)

    def test_failed_install_keeps_old_loader_and_skips_configuration(self):
        self.env["TEST_INSTALL_STATUS"] = "7"
        result = self.install()
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(self.calls.read_text().splitlines(), ["fisher"])
        self.assertTrue(self.omf.exists())
        self.assertTrue(self.loader.exists())

    def test_missing_plugin_is_reported_even_if_fisher_exits_successfully(self):
        self.env["TEST_PLUGIN_PRESENT"] = "0"
        result = self.install()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(self.calls.read_text().splitlines(), ["fisher"])
        self.assertTrue(self.loader.exists())

    def test_failed_configuration_keeps_old_loader(self):
        self.env["TEST_CONFIGURE_STATUS"] = "9"
        result = self.install()
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertEqual(self.calls.read_text().splitlines(), ["fisher", "tide"])
        self.assertTrue(self.omf.exists())
        self.assertTrue(self.loader.exists())


if __name__ == "__main__":
    import unittest
    unittest.main()
