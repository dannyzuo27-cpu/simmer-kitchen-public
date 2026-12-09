#!/usr/bin/env python3
"""Initialize a private shared DB and idempotently seed the approved 12 recipes."""
import json,sqlite3,pathlib,os,argparse
HERE=pathlib.Path(__file__).resolve().parent
MAPPING={'time':'time_str','timerMin':'timer_min','festId':'fest_id','daysToFest':'days_to_fest','skinName':'skin_name_json','fxEmojis':'fx_emojis_json','safeNote':'safe_note_json','favKeywords':'fav_keywords_json','prepList':'prep_list_json','antiFail':'anti_fail_json','isSaved':'is_saved'}
ASSETS={'r1': 'tomato_eggs', 'r2': 'cola_wings', 'r3': 'pepper_pork', 'r4': 'braised_tofu', 'r5': 'garlic_broccoli', 'r6': 'tomato_beef', 'd1': 'pear_tremella', 'd2': 'double_skin_milk', 'f_cny': 'braised_pork', 'f_qingming': 'qingtuan', 'f_xmas': 'butter_cookies', 'f_halloween': 'pumpkin_soup'}
def seed(data_dir=None):
 os.umask(0o077); folder=pathlib.Path(data_dir or os.environ.get('KITCHEN_AGENT_HOME') or pathlib.Path.home()/'.kitchen-agent');folder.mkdir(parents=True,exist_ok=True,mode=0o700);folder.chmod(0o700)
 db=folder/'kitchen.db';conn=sqlite3.connect(db);db.chmod(0o600);conn.executescript((HERE/'init.sql').read_text())
 if 'auto_dish_image' not in {x[1] for x in conn.execute('PRAGMA table_info(household_profile)')}:conn.execute('ALTER TABLE household_profile ADD COLUMN auto_dish_image INTEGER NOT NULL DEFAULT 1')
 columns={x[1] for x in conn.execute('PRAGMA table_info(recipes)')}
 recipes=json.loads((HERE/'starter_recipes.json').read_text())
 assert len(recipes)==12
 with conn:
  for recipe in recipes:
   row={}
   for k,v in recipe.items():
    col=MAPPING.get(k,k+'_json' if isinstance(v,(dict,list)) else k)
    if col in columns:row[col]=json.dumps(v,ensure_ascii=False) if col.endswith('_json') else v
   row['votes_json']='[]'
   if recipe['id'] in ASSETS:row['asset_key']='dishes/'+ASSETS[recipe['id']]+'.png'
   conn.execute('INSERT OR REPLACE INTO recipes ('+','.join(row)+') VALUES ('+','.join('?'*len(row))+')',list(row.values()))
 conn.close();print(json.dumps({'ok':True,'recipes':len(recipes),'db':str(db)}))
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--data-dir');seed(parser.parse_args().data_dir)
