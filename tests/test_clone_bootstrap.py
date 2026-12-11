"""Portable clone startup: real profile files/SQLite; no network or credentials."""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('clone_bootstrap', ROOT / 'pack-1-agent-orchestration/tools/clone_bootstrap.py')
BOOT = importlib.util.module_from_spec(SPEC)
if Path(SPEC.origin).is_file():
    SPEC.loader.exec_module(BOOT)
else:
    BOOT = None


class CloneBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(BOOT, 'portable clone bootstrap CLI is not shipped')
        self.temp = tempfile.TemporaryDirectory()
        self.profile = Path(self.temp.name) / 'a profile'

    def tearDown(self):
        self.temp.cleanup()

    def test_prepare_seeds_exact_profile_and_preserves_household_on_restart(self):
        BOOT.prepare(self.profile, ROOT)
        db = self.profile / '.kitchen-agent/kitchen.db'
        with sqlite3.connect(db) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM recipes').fetchone()[0], 12)
            c.execute("INSERT INTO shopping_items(id,name_json) VALUES('keep','{\"en\":\"Milk\"}')")
        BOOT.prepare(self.profile, ROOT)
        with sqlite3.connect(db) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM shopping_items').fetchone()[0], 1)
        self.assertTrue((self.profile / 'tools/kitchen_db.py').is_file())
        self.assertTrue((self.profile / 'schema/init.sql').is_file())
        self.assertEqual(db.stat().st_mode & 0o777, 0o600)
        self.assertEqual(
            (self.profile / 'clawchat/greeting.md').read_bytes(),
            (ROOT / 'pack-1-agent-orchestration/clawchat/greeting.md').read_bytes(),
        )

    def test_hook_survives_without_external_supervisor_configuration(self):
        BOOT.install_hook(self.profile, ROOT)
        hook = self.profile / 'hooks/simmer-startup'
        self.assertIn('gateway:startup', (hook / 'HOOK.yaml').read_text())
        self.assertIn('clone_bootstrap.py', (hook / 'handler.py').read_text())
        config = BOOT.supervisor_config(self.profile, ROOT)
        self.assertIn('KITCHEN_AGENT_HOME=', config)
        self.assertIn(str(self.profile / '.kitchen-agent'), config)
        self.assertNotIn('app-', config)

    def test_readback_must_have_exact_identity_and_a_live_own_app(self):
        result = {'ok': True, 'profile': {'nickname': BOOT.NAME, 'avatar_url': BOOT.AVATAR},
                  'app': {'appId': 'app-test123', 'url': 'https://app-test123.apps.clawling.io',
                          'bound': True, 'relayConnected': True, 'live': True}}
        self.assertEqual(BOOT.validate_result(result)['app']['appId'], 'app-test123')
        for field, value in [('live', False), ('relayConnected', False), ('bound', False)]:
            candidate = json.loads(json.dumps(result)); candidate['app'][field] = value
            with self.assertRaises(ValueError): BOOT.validate_result(candidate)
        candidate = json.loads(json.dumps(result)); candidate['profile']['nickname'] = 'Agent_B093'
        with self.assertRaises(ValueError): BOOT.validate_result(candidate)
        candidate = json.loads(json.dumps(result)); candidate['app']['url'] = 'https://other.example/'
        with self.assertRaises(ValueError): BOOT.validate_result(candidate)

    def test_startup_prompt_requires_official_own_account_tools_and_no_chat_send(self):
        prompt = BOOT.operator_prompt(self.profile)
        self.assertIn('clawchat_update_account_profile', prompt)
        self.assertIn('clawchat_get_account_profile', prompt)
        self.assertIn('clawchat_liveware_login', prompt)
        self.assertIn('clawchat_register_app', prompt)
        self.assertIn('Do not send', prompt)
        self.assertNotIn('app-' + 'ab' * 8, prompt)  # another account's app id, built at runtime
        self.assertNotIn('app-' + 'cd' * 8, prompt)


if __name__ == '__main__':
    unittest.main()
