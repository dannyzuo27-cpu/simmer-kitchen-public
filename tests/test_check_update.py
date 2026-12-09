import contextlib
import importlib.util
import io
import json
import os
import sqlite3
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'pack-1-agent-orchestration/tools/check_update.py'

class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.exists(), 'update tool must exist')
        spec = importlib.util.spec_from_file_location('check_update', SCRIPT)
        self.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.m)
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve(); self.ws = self.root/'workspace'; self.ws.mkdir()
        self.home = self.root/'home'; self.home.mkdir()
        self.m.WORKSPACE = self.ws; self.m.HOME = self.home
        self.m.PROFILE = self.root/'absent-profile'
        (self.ws/'.simmer-version').write_text('a'*40)
        for name in self.m.PACKS:
            (self.ws/name).mkdir(); (self.ws/name/'old.txt').write_text('old')
        with sqlite3.connect(self.home/'kitchen.db') as db:
            db.execute('CREATE TABLE family (name TEXT)'); db.execute("INSERT INTO family VALUES ('household')")
        self.db_bytes = (self.home/'kitchen.db').read_bytes()
        self.latest = {'sha':'b'*40,'commit':{'message':'New kitchen\nmore','committer':{'date':'2026-12-09T00:00:00Z'}}}

    def check(self):
        out=io.StringIO()
        with patch.object(self.m,'fetch_json',return_value=self.latest), contextlib.redirect_stdout(out):
            self.assertEqual(self.m.main(['--check']),0)
        return out.getvalue()

    def test_copied_runtime_tool_finds_workspace(self):
        profile=self.root/'profile'; checkout=profile/'workspace/simmer'; checkout.mkdir(parents=True)
        self.assertEqual(self.m.default_workspace(profile/'tools/check_update.py',profile),checkout)
        self.assertEqual(self.m.default_workspace(self.ws/'pack-1-agent-orchestration/tools/check_update.py',profile),self.ws)

    def test_same_version_silent(self):
        self.latest['sha']='a'*40
        self.assertEqual(self.check(),'')

    def test_new_version_deduplicated(self):
        self.assertEqual(json.loads(self.check())['latest_sha'],'b'*40)
        self.assertEqual(self.check(),'')
        self.assertEqual(json.loads((self.home/'update_state.json').read_text())['last_notified_sha'],'b'*40)

    def test_quota_gate_defers_notification(self):
        with patch.object(self.m,'fetch_json',return_value=self.latest):
            self.assertIsNone(self.m.check(lambda: False))
        self.assertFalse((self.home/'update_state.json').exists())
        self.assertTrue(self.check())

    def test_partial_sync_rolls_back_all_targets(self):
        original=self.m.sync
        def fail_after_first(source,target):
            if target.name == self.m.PACKS[1]:raise OSError('copy failed')
            return original(source,target)
        with patch.object(self.m,'sync',side_effect=fail_after_first):
            code,result=self.apply()
        self.assertEqual(code,1);self.assertTrue(result['rolled_back'])
        for pack in self.m.PACKS:
            self.assertEqual((self.ws/pack/'old.txt').read_text(),'old')
            self.assertFalse((self.ws/pack/'new.txt').exists())
        self.assertEqual((self.home/'kitchen.db').read_bytes(),self.db_bytes)

    def test_sqlite_backup_has_household(self):
        code,result=self.apply()
        self.assertEqual(code,0)
        with sqlite3.connect(Path(result['backup_dir'])/'kitchen.db') as db:
            self.assertEqual(db.execute('SELECT name FROM family').fetchone()[0],'household')

    def test_reference_unchanged(self):
        reference=self.ws/self.m.PACKS[1]/'ui_master_reference.html'
        reference.write_text('immutable')
        code,result=self.apply()
        self.assertEqual(code,0)
        self.assertEqual(reference.read_text(),'immutable')

    def test_symlink_archive_rejected(self):
        path=self.root/'bad.tar.gz'
        with tarfile.open(path,'w:gz') as tar:
            item=tarfile.TarInfo('release/link');item.type=tarfile.SYMTYPE;item.linkname='/etc/passwd';tar.addfile(item)
        with self.assertRaises(ValueError):self.m.unpack(path,self.root/'out')

    def test_network_failure_silent(self):
        out=io.StringIO()
        with patch.object(self.m,'fetch_json',side_effect=OSError()),contextlib.redirect_stdout(out):
            self.assertEqual(self.m.main(['--check']),0)
        self.assertEqual(out.getvalue(),'')

    def test_requires_confirmation(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):self.m.main(['--apply'])
        self.assertEqual((self.ws/'.simmer-version').read_text(),'a'*40)

    def archive(self, malicious=None):
        path=self.root/'release.tar.gz'
        with tarfile.open(path,'w:gz') as t:
            for name in list(self.m.PACKS)+['kitchen.db','dish-images','.env']:
                data=b'new'; info=tarfile.TarInfo('release/'+name+'/new.txt'); info.size=len(data); t.addfile(info,io.BytesIO(data))
            if malicious:
                info=tarfile.TarInfo(malicious); info.size=1;t.addfile(info,io.BytesIO(b'x'))
        return path.read_bytes()

    def apply(self, health=True, malicious=None):
        archive=self.archive(malicious)
        out=io.StringIO()
        with patch.object(self.m,'fetch_json',return_value=self.latest),patch.object(self.m,'fetch',return_value=archive),patch.object(self.m,'restart',side_effect=None if health else RuntimeError('health failed')),contextlib.redirect_stdout(out):
            code=self.m.main(['--apply','--confirm-user-approved'])
        return code,json.loads(out.getvalue())

    def test_apply_preserves_household(self):
        code,result=self.apply()
        self.assertEqual(code,0);self.assertTrue(result['ok'])
        self.assertEqual((self.home/'kitchen.db').read_bytes(),self.db_bytes)
        self.assertFalse((self.ws/'.env').exists())
        self.assertEqual((self.ws/'.simmer-version').read_text(),'b'*40+'\n')
        self.assertTrue((self.ws/self.m.PACKS[0]/'new.txt').exists())

    def test_health_failure_rolls_back(self):
        code,result=self.apply(False)
        self.assertEqual(code,1);self.assertTrue(result['rolled_back'])
        self.assertEqual((self.ws/'.simmer-version').read_text(),'a'*40)
        self.assertEqual((self.ws/self.m.PACKS[0]/'old.txt').read_text(),'old')
        self.assertFalse((self.ws/self.m.PACKS[0]/'new.txt').exists())

    def test_traversal_rejected_before_sync(self):
        code,result=self.apply(malicious='release/../escaped')
        self.assertEqual(code,1);self.assertFalse(result['ok'])
        self.assertTrue((self.ws/self.m.PACKS[0]/'old.txt').exists())

    def test_private_network_rejected(self):
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',443))]):
            with self.assertRaises(ValueError):self.m.validate_url('https://api.github.com/repos/x/y')
        with self.assertRaises(ValueError):self.m.validate_url('https://localhost/test')

if __name__=='__main__':unittest.main()
