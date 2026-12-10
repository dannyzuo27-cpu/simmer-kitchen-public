"""Isolated contract for the agent's shared cooking order."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('sequence_db', ROOT/'pack-1-agent-orchestration/tools/kitchen_db.py')
db = importlib.util.module_from_spec(spec)
spec.loader.exec_module(db)

class SequenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = patch.dict(os.environ, {'KITCHEN_AGENT_HOME': self.tmp.name}); self.home.start()
        self.c = db.connect(); self.today = db.household_now(self.c).date().isoformat()
        for i in range(2):
            db.dispatch(self.c, 'recipe', 'add', {'id': 'r'+str(i), 'title_json': {'zh':'菜'+str(i)}, 'steps_json':[{'title':{'zh':'切菜'}},{'title':{'zh':'炒香'}},{'title':{'zh':'出锅'}}]})
            db.dispatch(self.c, 'meal', 'add', {'id':'p'+str(i), 'recipe_id':'r'+str(i), 'target_date':self.today})
        self.payload = {'v':1,'totalMinutes':10,'summary':'一起上桌','steps':[], 'dishes':[]}
        for i in range(2):
            self.payload['steps'] += [{'dish':'p'+str(i),'prep':[0]}, {'dish':'p'+str(i),'step':1,'at':0,'handsOff':False}, {'dish':'p'+str(i),'step':2,'at':5,'handsOff':False}]
            self.payload['dishes'].append({'dish':'p'+str(i),'start':0,'finish':10,'canWait':False})
    def tearDown(self):
        self.c.close(); self.home.stop(); self.tmp.cleanup()
    def get(self): return db.dispatch(self.c,'sequence','get',{})
    def put(self, p=None, **extra): return db.dispatch(self.c,'sequence','set',{'payload':p or self.payload,**extra})
    def test_roundtrip_normalization_and_no_events(self):
        before=self.c.execute('select count(*) from kitchen_events').fetchone()[0]
        self.assertEqual(self.get()['state'],'missing')
        out=self.put()['order']; self.assertEqual(self.get()['order'],out)
        self.assertIsNone(out['steps'][0]['minutes']); self.assertIsNone(out['steps'][0]['note'])
        self.assertEqual(self.c.execute('select count(*) from kitchen_events').fetchone()[0],before)
    def test_substantive_errors(self):
        mutations=[lambda p:p.update(v=2), lambda p:p['dishes'].pop(), lambda p:p['steps'][0].update(dish='ghost'), lambda p:p['steps'][0].update(prep=[0,0]), lambda p:p['steps'][0].update(prep=[]), lambda p:p['steps'].__setitem__(slice(1,3),list(reversed(p['steps'][1:3]))), lambda p:p['steps'].__setitem__(2,{'dish':'p0','prep':[2]}), lambda p:p['steps'][1].update(at=-1),lambda p:p['dishes'][0].update(finish=601),lambda p:p['steps'][1].update(handsOff=1),lambda p:p['dishes'][0].update(canWait=0),lambda p:p['steps'][2].update(at=11)]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                p=copy.deepcopy(self.payload);mutate(p)
                with self.assertRaises(ValueError) as e:self.put(p)
                self.assertTrue(e.exception.problems)
    def test_lenient_values(self):
        p=copy.deepcopy(self.payload);p.update(totalMinutes='500',summary='字'*80+'\x00')
        p['steps'][1].update(step='1',at='0',minutes='2',note='字'*40+'\x01');p['dishes'][0].update(start='3',finish='10')
        out=self.put(p)['order'];self.assertEqual(out['totalMinutes'],10);self.assertEqual(out['dishes'][0]['start'],0)
        self.assertEqual(len(out['summary']),60);self.assertEqual(len(out['steps'][1]['note']),30)
    def test_stale_superseded_cleanup(self):
        signature=self.get()['signature'];self.put(via='agent')
        board=copy.deepcopy(self.payload);board['summary']='不应覆盖'
        self.assertTrue(self.put(board,via='board',signature=signature)['superseded'])
        self.assertEqual(self.get()['order']['summary'],'一起上桌')
        with self.assertRaisesRegex(ValueError,'stale'):self.put(signature='old')
        self.c.execute("insert into cook_sequences(target_date,state,signature) values('2000-01-01','failed','old')");self.c.commit()
        self.put();self.assertEqual(self.c.execute('select count(*) from cook_sequences').fetchone()[0],1)
    def test_snapshot_states_and_bound(self):
        self.assertEqual(db.snapshot(self.c)['cook_order'],{'state':'missing'})
        self.put();o=db.snapshot(self.c)['cook_order'];self.assertEqual(o['state'],'ready');self.assertLessEqual(len(json.dumps(o,ensure_ascii=False)),700)
        self.c.execute("update cook_sequences set signature='old'");self.c.commit();self.assertEqual(db.snapshot(self.c)['cook_order'],{'state':'stale'})
        self.c.execute("delete from planned_meals where id='p1'");self.c.commit();self.assertEqual(db.snapshot(self.c)['cook_order'],{'state':'none'})
    def test_cli_rejects_invalid_and_extra_arguments(self):
        for args in [['sequence','set','{}'],['sequence','get','{}','{}']]:
            p=subprocess.run(['python3',str(ROOT/'pack-1-agent-orchestration/tools/kitchen_db.py'),*args],env=os.environ,capture_output=True,text=True)
            self.assertEqual(p.returncode,1);self.assertFalse(json.loads(p.stdout)['ok'])

    def test_cli_success_and_large_snapshot_truncation(self):
        result=subprocess.run(['python3',str(ROOT/'pack-1-agent-orchestration/tools/kitchen_db.py'),'sequence','set','-'],input=json.dumps({'payload':self.payload}),env=os.environ,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout)
        self.assertEqual(json.loads(result.stdout)['data']['order'],self.get()['order'])
        for i in range(2):
            db.dispatch(self.c,'recipe','update',{'id':'r'+str(i),'title_json':{'zh':'很长的菜名'*10},'steps_json':[{'title':{'zh':'步骤标题'*20}} for _ in range(20)]})
        p={'v':1,'totalMinutes':40,'summary':'一起上桌','steps':[],'dishes':[]}
        for i in range(2):
            key='p'+str(i);p['dishes'].append({'dish':key,'start':0,'finish':40,'canWait':False})
            p['steps'] += [{'dish':key,'step':j,'at':j,'handsOff':False} for j in range(20)]
        self.put(p);out=db.snapshot(self.c)['cook_order'];self.assertLessEqual(len(json.dumps(out,ensure_ascii=False)),700);self.assertEqual(out['steps'][-1],'…')
