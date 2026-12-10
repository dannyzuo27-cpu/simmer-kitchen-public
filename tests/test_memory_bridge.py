"""Kitchen snapshot, fridge-door notes and the shared household trail."""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'pack-1-agent-orchestration' / 'tools'
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location('simmer_bridge', TOOLS / 'kitchen_db.py')
db = importlib.util.module_from_spec(spec)
spec.loader.exec_module(db)


class MemoryBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        # Both the in-process connection and spawned CLIs must stay inside this directory.
        self.home = patch.dict(os.environ, {'KITCHEN_AGENT_HOME': self.tmp.name})
        self.home.start()
        self.env = {**os.environ, 'KITCHEN_AGENT_HOME': self.tmp.name}
        self.c = db.connect()
        self.today = db.household_now(self.c).date()

    def tearDown(self):
        self.c.close()
        self.home.stop()
        self.tmp.cleanup()

    def cli(self, *args):
        """Run the real CLI against this test's isolated database."""
        result = subprocess.run(['python3', str(TOOLS / 'kitchen_db.py'), *args], env=self.env,
                                capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return result.returncode, json.loads(result.stdout)

    def events(self):
        return [(row['source'], row['kind'], row['text']) for row in self.c.execute('SELECT * FROM kitchen_events ORDER BY id')]

    def test_every_turn_shared_memory_rule_and_short_skill_index(self):
        soul = (ROOT / 'pack-1-agent-orchestration/SOUL.md').read_text()
        self.assertIn('**Shared kitchen memory**:', soul)
        rule = soul.split('**Shared kitchen memory**:', 1)[1].split('\n', 1)[0]
        command = 'python3 tools/cron_daily_check.py --record-reply && python3 tools/kitchen_db.py snapshot'
        self.assertIn(command, rule)
        self.assertLessEqual(len(rule.split()), 200)
        self.assertIn('only through `python3 tools/kitchen_db.py`', rule)
        self.assertIn('Never access `kitchen.db` directly', rule)
        self.assertIn('sqlite3, SQL, or database code', rule)
        skill = (ROOT / 'pack-1-agent-orchestration/skills/kitchen-steward/SKILL.md').read_text()
        frontmatter = dict(line.split(': ', 1) for line in skill.split('---', 2)[1].strip().splitlines())
        self.assertEqual(frontmatter['name'], 'kitchen-steward')
        hint = frontmatter['description'].split('. ', 1)[0] + '.'
        self.assertLessEqual(len(hint), 50)
        self.assertEqual(hint, 'Always answer from tools/kitchen_db.py snapshot.')

    def test_reply_recovery_then_snapshot_runs_in_isolated_home(self):
        result = subprocess.run(
            'python3 tools/cron_daily_check.py --record-reply && python3 tools/kitchen_db.py snapshot',
            shell=True, cwd=TOOLS.parent, env=self.env, capture_output=True, text=True,
            stdin=subprocess.DEVNULL, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertIs(payload['ok'], True)
        self.assertTrue({'recent_changes', 'notes', 'fridge', 'today_plan'} <= payload['data'].keys())

    def test_canonical_memory_contract_and_thirty_event_retention(self):
        for i in range(35):
            db.dispatch(self.c, 'shop', 'add', {'name_json': {'zh': '菜%d' % i}})
        self.assertEqual(self.c.execute('SELECT count(*) FROM kitchen_events').fetchone()[0], 30)
        row = self.c.execute('SELECT action,summary FROM kitchen_events ORDER BY id DESC LIMIT 1').fetchone()
        self.assertEqual(tuple(row), ('shop_add', '买菜清单 +菜34 ×1'))
        note = db.dispatch(self.c, 'note', 'add', {'content': '清淡点', 'scope': 'temp', 'expires_at': self.today.isoformat()})
        self.assertEqual(note['expires_at'], self.today.isoformat())
        self.assertEqual(note['scope'], 'temp')
        data = db.snapshot(self.c)
        self.assertTrue(data['profile']['auto_dish_image'])
        self.assertEqual(len(data['shopping_pending']), 35)
        self.assertEqual([n['content'] for n in data['active_notes']], ['清淡点'])
        self.assertEqual(len(data['recent_liveware_events']), 10)
        self.assertEqual(data['recent_liveware_events'][0]['action'], 'note_add')
        pinned = db.dispatch(self.c, 'note', 'add', {'content': '长期清淡', 'scope': 'long'})
        self.assertIsNone(pinned['expires_at'])
        self.assertEqual(pinned['scope'], 'long')
        self.c.execute("UPDATE kitchen_notes SET expires_on='2000-01-01' WHERE id=?", (note['id'],))
        self.c.commit()
        self.assertEqual([n['content'] for n in db.snapshot(self.c)['active_notes']], ['长期清淡'])

    def test_old_memory_tables_migrate_idempotently_without_losing_notes(self):
        note = db.dispatch(self.c, 'note', 'add', {'content': '保留旧便签'})
        for table, names in [('kitchen_notes', ['scope','expires_at']), ('kitchen_events', ['action','summary'])]:
            for name in names:self.c.execute('ALTER TABLE '+table+' DROP COLUMN '+name)
        self.c.commit()
        self.c.close()
        self.c = db.connect()
        self.assertEqual(db.snapshot(self.c)['active_notes'][0]['id'], note['id'])
        self.assertEqual(db.snapshot(self.c)['recent_liveware_events'][0]['summary'], '贴便签「保留旧便签」')
        self.c.close()
        self.c = db.connect()
        self.assertEqual(db.dispatch(self.c,'note','list',{})[0]['scope'], 'temp')

    def test_shared_tables_and_vocabulary_cover_every_kind_in_both_languages(self):
        tables = {row[0] for row in self.c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({'kitchen_events', 'kitchen_notes'} <= tables)
        placeholders = lambda text: set(re.findall(r'\{(\w+)\}', text))
        pairs = lambda rule: [(rule['zh'], rule['en'])] if 'zh' in rule else [(rule[flag]['zh'], rule[flag]['en']) for flag in ('true', 'false')]
        for group in ('events', 'changes'):
            for key, rule in db.EVENT_TEXT[group].items():
                for zh, en in pairs(rule):
                    self.assertTrue(zh.strip() and en.strip(), key)
                    self.assertEqual(placeholders(zh), placeholders(en), key)
        for zone in ('fridge', 'freezer', 'pantry', 'low'):
            self.assertTrue(all(db.EVENT_TEXT['zones'][zone][lang].strip() for lang in ('zh', 'en')))

    def test_trail_records_agent_writes_in_the_household_language(self):
        db.dispatch(self.c, 'recipe', 'add', {'id': 'r1', 'title_json': {'zh': '番茄炒蛋', 'en': 'Tomato & Eggs'}})
        avocado = db.dispatch(self.c, 'fridge', 'add', {'name_json': {'zh': '牛油果', 'en': 'Avocado'}, 'qty_json': {'metric': '1盒', 'imperial': '1 box'}})
        db.dispatch(self.c, 'fridge', 'update', {'id': avocado['id'], 'level': 0})
        db.dispatch(self.c, 'fridge', 'batch-add', [{'name_json': {'zh': '鸡蛋'}}, {'name_json': {'zh': '牛奶'}}])
        db.dispatch(self.c, 'shop', 'add', {'name_json': {'zh': '可乐'}, 'qty_count': 2})
        dad = db.dispatch(self.c, 'diner', 'add', {'name_json': {'zh': '爸爸'}})
        db.dispatch(self.c, 'diner', 'update', {'id': dad['id'], 'active': 0})
        plan = db.dispatch(self.c, 'meal', 'plan', {'recipe_id': 'r1', 'note': '今晚主菜'})
        db.dispatch(self.c, 'meal', 'delete', {'id': plan['id']})
        db.dispatch(self.c, 'cook-finish', None, {'recipe_id': 'r1'})
        db.dispatch(self.c, 'fridge', 'delete', {'id': avocado['id']})
        db.dispatch(self.c, 'recipe', 'delete', {'id': 'r1'})
        self.assertEqual(self.events(), [
            ('agent', 'recipe_add', '新增菜谱 番茄炒蛋'),
            ('agent', 'fridge_add', '冷藏加入 牛油果 ×1盒'),
            ('agent', 'fridge_update', '牛油果 余量 0/4'),
            ('agent', 'fridge_batch_add', '批量入库 2 样：鸡蛋、牛奶'),
            ('agent', 'shop_add', '买菜清单 +可乐 ×2'),
            ('agent', 'diner_add', '添加家人 爸爸'),
            ('agent', 'diner_update', '家人 爸爸 今晚不回家吃'),
            ('agent', 'plan_add', '今晚出单 +番茄炒蛋'),
            ('agent', 'plan_remove', '今晚出单移出 番茄炒蛋'),
            ('agent', 'cook_finish', '出单完成：番茄炒蛋'),
            ('agent', 'fridge_delete', '冰箱移除 牛油果'),
            ('agent', 'recipe_delete', '删除菜谱 番茄炒蛋')])

    def test_failed_writes_roll_back_their_trail_and_private_steps_stay_out(self):
        craving = db.dispatch(self.c, 'craving', 'add', {'clawchat_user_id': 'u1', 'craving_text': '想吃火锅', 'target_date': self.today.isoformat()})
        db.dispatch(self.c, 'craving', 'update', {'id': craving['id'], 'fulfilled': 1})
        db.dispatch(self.c, 'profile', 'update', {'onboarded': 1})
        db.dispatch(self.c, 'fridge', 'list', {})
        db.dispatch(self.c, 'recipe', 'update', {'id': db.dispatch(self.c, 'recipe', 'add', {'id': 'r1', 'title_json': {'zh': '番茄炒蛋'}})['id'], 'is_saved': 0})
        self.assertEqual(self.events(), [('agent', 'recipe_add', '新增菜谱 番茄炒蛋')])
        with self.assertRaises(ValueError):
            db.dispatch(self.c, 'fridge', 'batch-add', [{'name_json': {'zh': '青椒'}}, {'name_json': {'zh': '土豆'}, 'level': 9}])
        self.assertEqual((self.events(), db.dispatch(self.c, 'fridge', 'list', {})), ([('agent', 'recipe_add', '新增菜谱 番茄炒蛋')], []))
        with self.assertRaises(ValueError): db.dispatch(self.c, 'note', 'add', {'content': 'x', 'days': 0})
        with self.assertRaises(ValueError): db.dispatch(self.c, 'shop', 'restock', {'items': [{'shop_id': 'missing'}]})
        self.assertEqual(len(self.events()), 1)

    def test_trail_keeps_the_newest_thirty_and_honours_the_caller(self):
        for index in range(25):
            db.dispatch(self.c, 'shop', 'add', {'name_json': {'zh': '菜%d' % index}})
        self.assertEqual(self.c.execute('SELECT count(*) FROM kitchen_events').fetchone()[0], 25)
        self.assertEqual((self.events()[0][2], self.events()[-1][2]), ('买菜清单 +菜0 ×1', '买菜清单 +菜24 ×1'))
        with patch.dict(os.environ, {'KITCHEN_EVENT_SOURCE': 'board'}):
            db.dispatch(self.c, 'fridge', 'add', {'name_json': {'zh': '牛油果'}})
            board_note = db.dispatch(self.c, 'note', 'add', {'content': '看板上写的'})
        with patch.dict(os.environ, {'KITCHEN_EVENT_SOURCE': 'agent'}):
            db.dispatch(self.c, 'shop', 'add', {'name_json': {'zh': '可乐'}})
        self.assertEqual(self.events()[-3:], [('board', 'fridge_add', '冷藏加入 牛油果'), ('board', 'note_add', '贴便签「看板上写的」'), ('agent', 'shop_add', '买菜清单 +可乐 ×1')])
        self.assertEqual(board_note['source'], 'board')

    def test_snapshot_summarises_the_live_kitchen_for_the_agent(self):
        db.dispatch(self.c, 'recipe', 'add', {'id': 'r1', 'title_json': {'zh': '番茄炒蛋', 'en': 'Tomato & Eggs'}})
        beef = db.dispatch(self.c, 'fridge', 'add', {'name_json': {'zh': '牛腩', 'en': 'Beef'}, 'days_left': 5, 'qty_json': {'metric': '500g', 'imperial': '1.1 lb'}})
        self.c.execute("UPDATE fridge_items SET updated_at=datetime('now','-2 days') WHERE id=?", (beef['id'],)); self.c.commit()
        eggs = db.dispatch(self.c, 'fridge', 'add', {'name_json': {'zh': '鸡蛋', 'en': 'Eggs'}})
        db.dispatch(self.c, 'fridge', 'update', {'id': eggs['id'], 'level': 0})
        db.dispatch(self.c, 'shop', 'add', {'name_json': {'zh': '可乐'}, 'qty_count': 2, 'qty_text': '500ml'})
        wings = db.dispatch(self.c, 'shop', 'add', {'name_json': {'zh': '鸡翅'}})
        db.dispatch(self.c, 'shop', 'update', {'id': wings['id'], 'done': 1})
        db.dispatch(self.c, 'meal', 'plan', {'recipe_id': 'r1', 'note': '今晚主菜'})
        self.c.execute("INSERT INTO planned_meals(id,recipe_id,target_date,note) VALUES('yesterday','r1',?,'昨天的')", ((self.today - timedelta(days=1)).isoformat(),))
        self.c.execute("INSERT INTO planned_meals(id,recipe_id,target_date,note,settled) VALUES('done','r1',?,'已出锅',1)", (self.today.isoformat(),)); self.c.commit()
        db.dispatch(self.c, 'diner', 'add', {'name_json': {'zh': '爸爸'}, 'hard_restrictions_json': ['gluten_free'], 'favorites_json': ['烤鸡腿']})
        db.dispatch(self.c, 'note', 'add', {'content': '周五加班不回家吃'})
        data = db.snapshot(self.c)
        self.assertEqual(list(data), ['generated_at', 'timezone', 'today', 'profile', 'diners', 'fridge', 'empty', 'today_plan', 'cook_order',
                                      'shopping', 'shopping_bought', 'notes', 'recent_changes', 'shopping_pending', 'active_notes', 'recent_liveware_events'])
        self.assertEqual((data['today'], data['timezone'], data['profile']), (self.today.isoformat(), 'Asia/Shanghai', {'onboarded': False, 'locale': 'zh-CN', 'unit_system': 'metric', 'auto_dish_image': True}))
        self.assertEqual(data['fridge'], [{'id': beef['id'], 'name': '牛腩', 'zone': '冷藏', 'level': 4, 'qty': '500g', 'days_left': 3}])
        self.assertEqual(data['empty'], ['鸡蛋'])
        self.assertEqual(data['today_plan'], [{'recipe_id': 'r1', 'title': '番茄炒蛋', 'note': '今晚主菜'}])
        self.assertEqual([(item['name'], item['qty_count'], item['qty_text']) for item in data['shopping']], [('可乐', 2, '500ml')])
        self.assertEqual(data['shopping_bought'], ['鸡翅'])
        self.assertEqual(data['diners'], [{'name': '爸爸', 'active': True, 'hard_restrictions': ['gluten_free'], 'favorites': ['烤鸡腿']}])
        self.assertEqual([(note['content'], note['pinned'], note['source']) for note in data['notes']], [('周五加班不回家吃', False, 'agent')])
        self.assertEqual([(event['source'], event['kind'], event['text']) for event in data['recent_changes'][:2]],
                         [('agent', 'note_add', '贴便签「周五加班不回家吃」'), ('agent', 'diner_add', '添加家人 爸爸')])
        self.assertRegex(data['recent_changes'][0]['at'], r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$')
        size=len(json.dumps(data, ensure_ascii=False))
        print('snapshot fixture characters:',size)
        self.assertLess(size, 7000)
        code, payload = self.cli('snapshot')
        self.assertEqual((code, payload['ok'], payload['data']['empty'], payload['data']['fridge'][0]['days_left']), (0, True, ['鸡蛋'], 3))
        self.assertEqual(self.cli('snapshot', 'extra')[0], 1)
        db.dispatch(self.c, 'profile', 'update', {'locale': 'en-US', 'unit_system': 'imperial'})
        english = db.snapshot(self.c)
        self.assertEqual((english['fridge'][0], english['profile']['locale']), (dict(english['fridge'][0], name='Beef', zone='fridge', qty='1.1 lb'), 'en-US'))
        # Wording is fixed when a change happens; later writes follow the new household language.
        self.assertEqual((english['recent_changes'][0]['kind'], english['recent_changes'][0]['text']), ('note_add', '贴便签「周五加班不回家吃」'))
        db.dispatch(self.c, 'shop', 'add', {'name_json': {'zh': '纸巾', 'en': 'Paper towels'}})
        self.assertEqual(db.snapshot(self.c)['recent_changes'][0]['text'], 'Shopping +Paper towels ×1')

    def test_notes_default_to_three_days_and_validate_their_lifetime(self):
        note = db.dispatch(self.c, 'note', 'add', {'content': '  这周爸妈来住三天  '})
        self.assertEqual((note['content'], note['pinned'], note['expires_on'], note['source']), ('这周爸妈来住三天', 0, (self.today + timedelta(days=3)).isoformat(), 'agent'))
        far = (self.today + timedelta(days=40)).isoformat()
        self.assertEqual(db.dispatch(self.c, 'note', 'add', {'content': 'a', 'days': 3650})['expires_on'], (self.today + timedelta(days=3650)).isoformat())
        self.assertEqual(db.dispatch(self.c, 'note', 'add', {'content': 'b', 'expires_on': far})['expires_on'], far)
        pinned = db.dispatch(self.c, 'note', 'add', {'content': 'c', 'pinned': True})
        self.assertEqual((pinned['pinned'], pinned['expires_on']), (1, None))
        for payload in [{'content': '   '}, {'content': 'x' * 161}, {'content': 5}, {},
                        {'content': 'x', 'days': 0}, {'content': 'x', 'days': 3651}, {'content': 'x', 'days': '3'}, {'content': 'x', 'days': True},
                        {'content': 'x', 'expires_on': self.today.isoformat()}, {'content': 'x', 'expires_on': (self.today - timedelta(days=1)).isoformat()},
                        {'content': 'x', 'expires_on': '2026-02-30'}, {'content': 'x', 'expires_on': '20261210'}, {'content': 'x', 'expires_on': 20261210},
                        {'content': 'x', 'pinned': True, 'days': 3}, {'content': 'x', 'pinned': True, 'expires_on': far},
                        {'content': 'x', 'expires_on': far, 'days': 3}, {'content': 'x', 'pinned': 'yes'}, {'content': 'x', 'pinned': None},
                        {'content': 'x', 'id': 'chosen-by-caller'}, {'content': 'x', 'color': 'yellow'}]:
            with self.assertRaises(ValueError, msg=payload): db.dispatch(self.c, 'note', 'add', payload)
        self.assertEqual(len(self.c.execute('SELECT id FROM kitchen_notes').fetchall()), 4)
        before = len(self.events())
        again = db.dispatch(self.c, 'note', 'add', {'content': '这周爸妈来住三天'})
        self.assertEqual((again['id'], len(self.events())), (note['id'], before))
        self.assertEqual([(item['content'], bool(item['pinned'])) for item in db.dispatch(self.c, 'note', 'list', {})], [('c', True), ('b', False), ('a', False), ('这周爸妈来住三天', False)])
        for action, payload in [('get', {'id': note['id']}), ('add', ['x']), ('add', 'x'), ('list', {'id': note['id']}), ('delete', {}), ('delete', {'id': 'missing'})]:
            with self.assertRaises(ValueError, msg=action): db.dispatch(self.c, 'note', action, payload)

    def test_expired_notes_leave_the_door_and_are_purged(self):
        last_day = db.dispatch(self.c, 'note', 'add', {'content': '明天就撤下', 'days': 1})
        gone = db.dispatch(self.c, 'note', 'add', {'content': '已经过期', 'days': 3})
        pinned = db.dispatch(self.c, 'note', 'add', {'content': '长期有效', 'pinned': True})
        self.c.execute("UPDATE kitchen_notes SET expires_on=? WHERE id=?", (self.today.isoformat(), gone['id'])); self.c.commit()
        self.assertEqual([item['content'] for item in db.snapshot(self.c)['notes']], ['长期有效', '明天就撤下'])
        self.assertEqual([item['id'] for item in db.dispatch(self.c, 'note', 'list', {})], [pinned['id'], last_day['id']])
        self.assertIsNone(self.c.execute('SELECT id FROM kitchen_notes WHERE id=?', (gone['id'],)).fetchone())
        with self.assertRaises(ValueError): db.dispatch(self.c, 'note', 'delete', {'id': gone['id']})
        torn = db.dispatch(self.c, 'note', 'delete', {'id': last_day['id']})
        self.assertEqual((torn['content'], self.events()[-1][1:]), ('明天就撤下', ('note_remove', '撕掉便签「明天就撤下」')))
        code, payload = self.cli('note', 'delete', json.dumps({'id': torn['id']}))
        self.assertEqual((code, payload), (1, {'ok': False, 'error': 'record not found'}))
        self.assertEqual(self.cli('note', 'add', json.dumps({'content': '命令行贴的'}))[1]['data']['expires_on'], (self.today + timedelta(days=3)).isoformat())
        self.assertEqual([item['content'] for item in self.cli('note', 'list')[1]['data']], ['长期有效', '命令行贴的'])


if __name__ == '__main__': unittest.main()
