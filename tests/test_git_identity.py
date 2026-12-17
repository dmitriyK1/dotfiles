"""Commit email chosen by remote: personal GitHub repos use the no-reply address."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_reliability import ROOT

GIT = shutil.which("git")
PERSONAL = "3366893+dmitriyK1@users.noreply.github.com"
WORK = "work@example.invalid"


@unittest.skipUnless(GIT, "git is required")
class GitIdentityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="chezmoi-regression-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / ".config/git").mkdir(parents=True)
        shutil.copyfile(ROOT / "private_dot_config/git/personal-github.gitconfig",
                        self.home / ".config/git/personal-github.gitconfig")
        (self.home / ".gitconfig.local").write_text(f"[user]\n\tname = Test\n\temail = {WORK}\n")
        self.env = dict(
            os.environ, HOME=str(self.home), GIT_CONFIG_GLOBAL=str(ROOT / "modify_dot_gitconfig"),
            GIT_CONFIG_NOSYSTEM="1", GIT_PAGER="cat",
            GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="commit.gpgsign", GIT_CONFIG_VALUE_0="false",
        )
        for name in ["GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL", "EMAIL"]:
            self.env.pop(name, None)

    def git(self, repo, *args):
        result = subprocess.run([GIT, *args], cwd=repo, env=self.env,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def commit_emails(self, remote):
        repo = Path(tempfile.mkdtemp(dir=self.home))
        self.git(repo, "init", "--quiet", "-b", "main")
        if remote:
            self.git(repo, "remote", "add", "origin", remote)
        self.git(repo, "commit", "--quiet", "--allow-empty", "-m", "test")
        return self.git(repo, "log", "-1", "--format=%ae %ce")

    def test_personal_github_remotes_commit_with_noreply_address(self):
        for remote in ["https://github.com/dmitriyK1/dotfiles.git",
                       "git@github.com:dmitriyK1/dotfiles.git",
                       "ssh://git@github.com/dmitriyK1/dotfiles.git",
                       "gh:dmitriyK1/dotfiles"]:
            with self.subTest(remote=remote):
                self.assertEqual(self.commit_emails(remote), f"{PERSONAL} {PERSONAL}")

    def test_other_repositories_keep_the_machine_email(self):
        for remote in ["https://github.com/other/dotfiles.git",
                       "https://github.com/dmitriyK10/dotfiles.git",
                       "git@gitlab.com:dmitriyK1/dotfiles.git",
                       None]:
            with self.subTest(remote=remote):
                self.assertEqual(self.commit_emails(remote), f"{WORK} {WORK}")


if __name__ == "__main__":
    unittest.main()
