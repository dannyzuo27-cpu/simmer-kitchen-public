import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT/'pack-1-agent-orchestration/tools'
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location('simmer22', TOOLS/'kitchen_db.py')
db = importlib.util.module_from_spec(spec)
spec.loader.exec_module(db)
PNG = (ROOT/'pack-2-liveware-dashboard/public/assets/dishes/roast_chicken.png').read_bytes()

class Simmer22Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'KITCHEN_AGENT_HOME': self.tmp.name})
        self.env.start()
        self.c = db.connect()
        db.dispatch(self.c, 'recipe', 'add', {'id':'dish_22','title_json':{'zh':'测试菜'}})
    def tearDown(self):
        self.c.close(); self.env.stop(); self.tmp.cleanup()
    def test_seed_exact_names_and_asset_mappings(self):
        subprocess.run(['python3', str(ROOT/'pack-1-agent-orchestration/schema/seed_recipes.py')],check=True,capture_output=True)
        rows=self.c.execute("SELECT * FROM recipes WHERE id!='dish_22' ORDER BY id").fetchall()
        expected=['番茄炒蛋','可乐鸡翅','青椒炒肉丝','家常红烧豆腐','蒜蓉炒西兰花','番茄土豆炖牛腩','冰糖雪梨银耳羹','顺德双皮奶','家常红烧肉','豆沙青团','黄油曲奇饼干','奶油南瓜浓汤']
        self.assertEqual({json.loads(r['title_json'])['zh'] for r in rows},set(expected))
        source=json.loads((ROOT/'pack-1-agent-orchestration/schema/starter_recipes.json').read_text())
        manifest=json.loads((ROOT/'pack-2-liveware-dashboard/assets_manifest.json').read_text())
        self.assertEqual(len(manifest['assets']),13)
        for recipe in source:
            row=next(r for r in rows if r['id']==recipe['id'])
            self.assertEqual(row['asset_key'],recipe['asset_key'])
            self.assertIn('public/assets/'+recipe['asset_key'],[a['outputPath'] for a in manifest['assets']])
            for field in ['title','tag','safeNote','antiFail','adapted','orig']:
                self.assertTrue(all(recipe[field][lang] for lang in ['zh','en']))
    def test_basics_default_and_explicit_empty(self):
        rules=json.loads((db.SCHEMA.parent/'basic-seasonings.json').read_text())
        for key,aliases in rules.items():
            for alias in aliases:
                ing={'id':'basic','name':{'zh':alias}}
                self.assertTrue(db.recipe_match_info({'ingredients':[ing]},[])['haveList'][0]['pantryBasic'])
                self.assertEqual(db.recipe_match_info({'ingredients':[ing]},[{'name':{'en':aliases[-1]},'level':0}])['missingList'],[ing])
        self.assertIsNone(db.basic_seasoning({'name':{'en':'green pepper'}}))
    def test_image_copy_permissions_and_cli_payloads(self):
        source=Path(self.tmp.name)/'source.png';source.write_bytes(PNG)
        for args in [('dish_22',str(source)), (json.dumps({'id':'dish_22','path':str(source)}),)]:
            result=subprocess.run(['python3',str(TOOLS/'kitchen_db.py'),'recipe','save-image',*args],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual(json.loads(result.stdout)['url'],'/api/dish-images/dish_22.png')
        target=source.parent/'dish-images/dish_22.png'
        self.assertEqual(target.read_bytes(),PNG)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode),0o600)
        self.assertEqual(stat.S_IMODE(target.parent.stat().st_mode),0o700)
        self.assertEqual(db.fetch(self.c,'recipe','dish_22')['asset_key'],'custom:dish_22.png')
    def test_invalid_images_size_ids_and_private_urls(self):
        source=Path(self.tmp.name)/'invalid.png';source.write_bytes(b'not an image')
        for id,src in [('dish_22',str(source)),('../escape',str(source)),('dish_22','http://127.0.0.1/image.png'),('dish_22','http://169.254.169.254/image.png')]:
            with self.assertRaises((ValueError,OSError)):db.save_image(self.c,id,src)
        source.write_bytes(PNG[:24]+b'x'*(db.MAX_DISH_IMAGE))
        with self.assertRaises(ValueError):db.save_image(self.c,'dish_22',str(source))
        self.assertIsNone(db.fetch(self.c,'recipe','dish_22')['asset_key'])
    def test_download_validates_bytes_and_uses_bounded_pinned_fetch(self):
        with patch('scrape_recipe.fetch',return_value=(PNG,'text/plain','https://example.com/a')) as fetch:
            result=db.save_image(self.c,'dish_22','https://example.com/a')
            self.assertEqual(result['asset_key'],'custom:dish_22.png')
            self.assertEqual(fetch.call_args.kwargs['limit'],10*1024*1024)
        with patch('scrape_recipe.fetch',return_value=(b'<html>','image/png','https://example.com/a')):
            with self.assertRaises(ValueError):db.save_image(self.c,'dish_22','https://example.com/a')
    def test_profile_default_persistence_and_legacy_migration(self):
        self.assertEqual(db.fetch(self.c,'profile',1)['auto_dish_image'],1)
        db.dispatch(self.c,'profile','update',{'auto_dish_image':False})
        with db.connect() as other:self.assertEqual(db.fetch(other,'profile',1)['auto_dish_image'],0)
        self.c.execute('ALTER TABLE household_profile DROP COLUMN auto_dish_image');self.c.commit()
        with db.connect() as other:self.assertEqual(db.fetch(other,'profile',1)['auto_dish_image'],1)

if __name__=='__main__':unittest.main()
