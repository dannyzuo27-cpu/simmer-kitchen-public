import unittest,subprocess,tempfile,pathlib,sqlite3,os
ROOT=pathlib.Path(__file__).resolve().parents[1]
class SeedTest(unittest.TestCase):
 def test_cold_seed_idempotent(self):
  with tempfile.TemporaryDirectory() as h:
   env={**os.environ,'HOME':h,'KITCHEN_AGENT_HOME':str(pathlib.Path(h)/'.kitchen-agent')}; script=ROOT/'pack-1-agent-orchestration/schema/seed_recipes.py'
   for _ in range(2): subprocess.run(['python3',str(script)],env=env,check=True,capture_output=True)
   db=pathlib.Path(h)/'.kitchen-agent/kitchen.db'; c=sqlite3.connect(db)
   self.assertEqual(c.execute('select count(*) from recipes').fetchone()[0],12)
   for col in ['prep_list_json','anti_fail_json','steps_json','ingredients_json']:
    self.assertEqual(c.execute(f"select count(*) from recipes where {col} is null or {col} in ('[]','{{}}','')").fetchone()[0],0)
   for t in ['fridge_items','family_members','shopping_items','meal_logs']:self.assertEqual(c.execute('select count(*) from '+t).fetchone()[0],0)
   self.assertEqual(c.execute('select onboarded from household_profile').fetchone()[0],0)
   self.assertEqual(db.stat().st_mode&0o777,0o600);self.assertEqual(db.parent.stat().st_mode&0o777,0o700)
if __name__=='__main__':unittest.main()
