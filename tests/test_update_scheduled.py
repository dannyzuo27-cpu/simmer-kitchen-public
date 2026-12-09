import importlib.util
import sys
from pathlib import Path
import sqlite3
import unittest
from datetime import datetime, timezone

TOOLS=Path(__file__).resolve().parents[1]/'pack-1-agent-orchestration/tools'
sys.path.insert(0,str(TOOLS))

class ScheduledUpdateTests(unittest.TestCase):
    def setUp(self):
        path=TOOLS/'update_scheduled.py'
        self.assertTrue(path.exists(),'scheduled wrapper must exist')
        spec=importlib.util.spec_from_file_location('update_scheduled',path)
        self.m=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.m)
        self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close)
        self.db.executescript('''CREATE TABLE household_profile(id INTEGER,timezone TEXT);
        INSERT INTO household_profile VALUES(1,'Asia/Shanghai');
        CREATE TABLE proactive_state(id INTEGER,unanswered INTEGER);INSERT INTO proactive_state VALUES(1,0);
        CREATE TABLE proactive_deliveries(emitted_at TEXT,categories_json TEXT);''')
        self.now=datetime(2026,12,9,3,tzinfo=timezone.utc)

    def test_reserves_shared_slot(self):
        self.assertTrue(self.m.reserve(self.db,self.now))
        self.assertEqual(self.db.execute('SELECT unanswered FROM proactive_state').fetchone()[0],1)
        self.assertFalse(self.m.reserve(self.db,self.now))

    def test_quiet_and_daily_quota_silent(self):
        self.assertFalse(self.m.reserve(self.db,datetime(2026,12,9,16,tzinfo=timezone.utc)))
        self.db.execute('INSERT INTO proactive_deliveries VALUES(?,?)',(self.now.isoformat(),'["expiry"]'))
        self.db.execute('INSERT INTO proactive_deliveries VALUES(?,?)',(self.now.isoformat(),'["cooking"]'));self.db.commit()
        self.assertFalse(self.m.reserve(self.db,self.now))

    def test_unanswered_suppresses_updates(self):
        self.db.execute('UPDATE proactive_state SET unanswered=3');self.db.commit()
        self.assertFalse(self.m.reserve(self.db,self.now))
