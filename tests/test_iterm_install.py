import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from template_helpers import template_module

installer = template_module('installer', 'private_dot_config/iterm2/install-codex-status.py.tmpl')


class MigrationTests(unittest.TestCase):
    def test_intel_profile_uses_macports_fish(self):
        intel = template_module('intel_installer', 'private_dot_config/iterm2/install-codex-status.py.tmpl', 'amd64')
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            scripts = home / '.config/iterm2'
            scripts.mkdir(parents=True)
            for name in ('codex-status.py', 'codex-launch.sh'):
                (scripts / name).write_text('placeholder')
            plan = intel.build_plan(home)
            profile_path = home / 'Library/Application Support/iTerm2/DynamicProfiles/codex-profiles.json'
            command = json.loads(plan[profile_path])['Profiles'][0]['Command']
            self.assertTrue(command.startswith('/opt/local/bin/fish -lic '), command)

    def fixture(self, home):
        for folder in ['.config/iterm2', '.codex', '.agents/plugins',
                       'Library/Application Support/iTerm2/DynamicProfiles', '.config/codex-iterm2-status']:
            (home / folder).mkdir(parents=True)
        for name in ['codex-status.py', 'codex-launch.sh']:
            (home / '.config/iterm2' / name).write_text('placeholder')
        config = '[tui]\nstatus_line_use_colors = true\n\n[plugins."other@personal"]\nenabled = true\n\n[plugins."iterm2-status@personal"]\nenabled = true\n\n[hooks.state."iterm2-status@personal:hooks/hooks.json:stop:0:0"]\ntrusted_hash = "old"\n\n[hooks.state."other:stop:0:0"]\ntrusted_hash = "keep"\n'
        (home / '.codex/config.toml').write_text(config)
        self.other_hook = {'hooks': [{'type': 'command', 'command': 'other-hook'}]}
        (home / '.codex/hooks.json').write_text(json.dumps({'description': 'keep', 'hooks': {'Stop': [self.other_hook]}}))
        (home / '.agents/plugins/marketplace.json').write_text(json.dumps({'name': 'personal', 'plugins': [
            {'name': 'iterm2-status'}, {'name': 'other'}]}))
        self.profiles = home / 'Library/Application Support/iTerm2/DynamicProfiles/codex-profiles.json'
        self.other_profile = {'Guid': 'other', 'Command': 'keep', 'Tags': ['other']}
        self.profiles.write_text(json.dumps({'Profiles': [
            {'Guid': 'CODEX-ITERM2-DEFAULT-0001', 'Name': 'Codex', 'Command': 'old',
             'Tags': ['iterm2-status', 'ai'], 'Font': 'keep-font'}, self.other_profile]}))
        (home / '.config/codex-iterm2-status/settings.json').write_text('{"old":"keep in backup"}')

    def test_migration_preserves_unrelated_settings_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.fixture(home)
            calls = []
            def runner(args, **kwargs):
                calls.append(args)
                if 'list' in args:
                    return subprocess.CompletedProcess(args, 0, json.dumps({'installed': [{'pluginId': installer.SELECTOR}]}))
                # Simulate Codex modifying its own config during uninstall.
                config = home / '.codex/config.toml'
                config.write_text(config.read_text() + '\n[extra]\nvalue = 7\n')
                return subprocess.CompletedProcess(args, 0)
            with patch.object(installer.shutil, 'which', return_value='/fake/codex'), \
                 patch('sys.stdout', io.StringIO()):
                installer.install(home, run=runner)
            text = (home / '.codex/config.toml').read_text()
            self.assertNotIn('iterm2-status', text)
            self.assertIn('other@personal', text)
            self.assertIn('trusted_hash = "keep"', text)
            self.assertIn('value = 7', text)
            hooks = json.loads((home / '.codex/hooks.json').read_text())
            self.assertEqual(hooks['description'], 'keep')
            self.assertIn(self.other_hook, hooks['hooks']['Stop'])
            self.assertEqual(len(hooks['hooks']), 12)
            self.assertEqual(json.loads((home / '.agents/plugins/marketplace.json').read_text())['plugins'], [{'name': 'other'}])
            profiles = json.loads(self.profiles.read_text())['Profiles']
            self.assertEqual(profiles[1], self.other_profile)
            self.assertEqual(profiles[0]['Font'], 'keep-font')
            self.assertNotIn('iterm2-status', profiles[0]['Command'])
            self.assertIn('codex-launch.sh', profiles[0]['Command'])
            self.assertFalse((home / '.config/codex-iterm2-status').exists())
            self.assertTrue(list((home / '.config/iterm2/backups').glob('*/old-runtime/settings.json')))
            plan = installer.build_plan(home)
            for path, value in plan.items():
                self.assertEqual(path.read_text(), value)
            self.assertEqual(calls[-1][1:4], ['plugin', 'remove', installer.SELECTOR])

    def test_dry_run_does_not_change_files_or_call_codex(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.fixture(home)
            before = {str(p): p.read_bytes() for p in home.rglob('*') if p.is_file()}
            with patch('sys.stdout', io.StringIO()):
                installer.install(home, dry_run=True, run=lambda *a, **kw: self.fail('CLI called'))
            after = {str(p): p.read_bytes() for p in home.rglob('*') if p.is_file()}
            self.assertEqual(before, after)

    def test_invalid_existing_hooks_abort_before_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.fixture(home)
            (home / '.codex/hooks.json').write_text('invalid')
            with self.assertRaises(ValueError):
                installer.install(home)
            self.assertIn('iterm2-status', (home / '.codex/config.toml').read_text())


    def test_fresh_home_registers_both_agents_without_old_marketplace(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / '.config/iterm2').mkdir(parents=True)
            for name in ('codex-status.py', 'codex-launch.sh'):
                (home / '.config/iterm2' / name).write_text('placeholder')
            with patch.object(installer.shutil, 'which', return_value='/fake/codex'), patch('sys.stdout', io.StringIO()):
                installer.install(home, run=lambda *a, **kw: self.fail('No old plugin CLI call expected'))
            hooks = json.loads((home / '.codex/hooks.json').read_text())
            self.assertEqual(len(hooks['hooks']), 12)
            claude = json.loads((home / '.claude/settings.json').read_text())
            self.assertEqual(len(claude['hooks']), 10)
            profiles = json.loads((home / 'Library/Application Support/iTerm2/DynamicProfiles/codex-profiles.json').read_text())
            self.assertEqual(profiles['Profiles'][0]['Name'], 'Codex')
            self.assertIn('codex-launch.sh', profiles['Profiles'][0]['Command'])
            for path, text in installer.build_plan(home).items():
                self.assertEqual(path.read_text(), text)

    def test_without_codex_registers_only_claude_hooks(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / '.config/iterm2').mkdir(parents=True)
            for name in ('codex-status.py', 'codex-launch.sh'):
                (home / '.config/iterm2' / name).write_text('placeholder')
            (home / '.claude').mkdir()
            (home / '.claude/settings.json').write_text(json.dumps({'hooks': {'Stop': [
                {'hooks': [{'type': 'command', 'command': str(home / '.config/iterm2/cc-status')}]}]}}))
            with patch.object(installer.shutil, 'which', return_value=None), patch('sys.stdout', io.StringIO()):
                installer.install(home, run=lambda *a, **kw: self.fail('Codex CLI called'))
            claude = json.loads((home / '.claude/settings.json').read_text())
            self.assertEqual(len(claude['hooks']), 10)
            self.assertEqual([h['command'] for g in claude['hooks']['Stop'] for h in g['hooks']],
                             [shlex.join([str(home / '.config/iterm2/cc-status-green.py'),
                                          str(home / '.config/iterm2/cc-status')])])
            self.assertFalse((home / '.codex').exists())
            self.assertFalse((home / 'Library').exists())
            self.assertTrue(list((home / '.config/iterm2/backups').glob('*/manifest.json')))

    def test_claude_registration_preserves_model_and_other_hooks(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.fixture(home)
            (home / '.claude').mkdir()
            other = {'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'memory-hook'}]}
            (home / '.claude/settings.json').write_text(json.dumps({'model': 'keep', 'hooks': {'PreToolUse': [other]}}))
            data = json.loads(installer.build_plan(home)[home / '.claude/settings.json'])
            self.assertEqual(data['model'], 'keep')
            self.assertIn(other, data['hooks']['PreToolUse'])
            self.assertEqual(len(data['hooks']['PreToolUse']), 2)

    def test_claude_hook_migrates_old_commands_and_passes_iterm_health_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.fixture(home)
            (home / '.claude').mkdir()
            bare = {'type': 'command', 'command': str(home / '.config/iterm2/cc-status')}
            wrapper = str(home / '.config/iterm2/cc-status-green.py')
            old = [{'type': 'command', 'command': wrapper},
                   {'type': 'command', 'command': str(home / '.config/iterm2/claude/cc-status')}]
            shared = {'hooks': [bare, {'type': 'command', 'command': 'memory-hook'}]}
            settings = home / '.claude/settings.json'
            settings.write_text(json.dumps({'hooks': {'Stop': [{'hooks': [bare] + old}], 'PreToolUse': [shared]}}))
            native = home / '.config/iterm2/cc-status'
            native.write_text('')
            native.chmod(0o700)
            data = json.loads(installer.build_plan(home)[settings])
            for event, groups in data['hooks'].items():
                commands = [h['command'] for g in groups for h in g['hooks']]
                self.assertNotIn(bare['command'], commands, event)
                for handler in old:
                    self.assertNotIn(handler['command'], commands, event)
                ours = [c for c in commands if 'cc-status' in c]
                self.assertEqual(ours, [shlex.join([wrapper, str(native)])], event)
                # iTerm 3.7.7 counts the hook as its own only if a word naming
                # cc-status lies in its dot dir, and needs that word executable.
                words = [w for w in shlex.split(ours[0]) if w.endswith('/cc-status')]
                self.assertEqual(words, [str(native)])
                self.assertTrue(os.access(words[0], os.X_OK))
            self.assertEqual(len(data['hooks']['Stop']), 1)
            self.assertIn({'type': 'command', 'command': 'memory-hook'}, data['hooks']['PreToolUse'][0]['hooks'])
            settings.write_text(json.dumps(data))
            self.assertEqual(json.loads(installer.build_plan(home)[settings]), data)

    def test_claude_command_forwards_payload_and_quoted_native_path(self):
        with tempfile.TemporaryDirectory(prefix='claude home ') as tmp:
            home = Path(tmp)
            self.fixture(home)
            wrapper = home / '.config/iterm2/cc-status-green.py'
            wrapper.write_text('#!/usr/bin/python3\nimport json,sys\nprint(json.dumps([sys.argv[1:], sys.stdin.read()]))\n')
            wrapper.chmod(0o700)
            data = json.loads(installer.build_plan(home)[home / '.claude/settings.json'])
            [command] = [h['command'] for g in data['hooks']['Stop'] for h in g['hooks']]
            payload = '{"hook_event_name":"Stop"}'
            # Claude Code runs hook commands with /bin/sh -c.
            result = subprocess.run(['/bin/sh', '-c', command], input=payload,
                                    capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout),
                             [[str(home / '.config/iterm2/cc-status')], payload])


if __name__ == '__main__':
    unittest.main(verbosity=2)
