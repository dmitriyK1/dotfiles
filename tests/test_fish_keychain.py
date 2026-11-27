"""Offline Keychain startup checks; never access the real SSH agent or Keychain."""

import shlex
import socket
import subprocess

from test_reliability import FISH, FishTest, ROOT


class KeychainTests(FishTest):
    def test_keychain_loading_requires_interactive_shell_and_agent_socket(self):
        calls = self.home / "ssh-add-calls"
        stub = self.bin / "ssh-add"
        stub.write_text('''#!/bin/sh
printf '%s\n' "$*" >> "$TEST_CALLS"
exit "$TEST_SSH_ADD_STATUS"
''')
        stub.chmod(0o700)
        config = (ROOT / "private_dot_config/private_fish/conf.d/ssh-keychain.fish").read_text()
        startup = self.home / "keychain.fish"
        startup.write_text(config.replace("/usr/bin/ssh-add", shlex.quote(str(stub))))
        agent_path = self.home / "agent"
        regular_file = self.home / "not-a-socket"
        regular_file.touch()

        with socket.socket(socket.AF_UNIX) as agent:
            agent.bind(str(agent_path))
            for interactive, sock, exit_code, should_load in [
                (False, agent_path, 0, False),
                (True, None, 0, False),
                (True, self.home / "missing-agent", 0, False),
                (True, regular_file, 0, False),
                (True, agent_path, 0, True),
                (True, agent_path, 2, True),
            ]:
                with self.subTest(interactive=interactive, sock=sock, exit_code=exit_code):
                    calls.unlink(missing_ok=True)
                    env = dict(self.env, TEST_CALLS=str(calls), TEST_SSH_ADD_STATUS=str(exit_code))
                    env.pop("SSH_AUTH_SOCK", None)
                    if sock is not None:
                        env["SSH_AUTH_SOCK"] = str(sock)
                    result = subprocess.run(
                        [FISH, "--no-config", *(["--interactive"] if interactive else []),
                         "-c", f"source {shlex.quote(str(startup))}; echo initialized"],
                        env=env, capture_output=True, text=True, timeout=15,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, "initialized\n")
                    self.assertEqual(calls.exists(), should_load)
                    if should_load:
                        self.assertEqual(calls.read_text(), "-q --apple-load-keychain\n")
