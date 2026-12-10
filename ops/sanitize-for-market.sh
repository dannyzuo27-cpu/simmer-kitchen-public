#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
python3 - "$ROOT" <<'PY'
import pathlib,sqlite3,sys,subprocess,json,os
root=pathlib.Path(sys.argv[1]);profile=pathlib.Path(os.environ.get('SIMMER_PROFILE_HOME') or pathlib.Path.home());folder=pathlib.Path(os.environ.get('KITCHEN_AGENT_HOME') or profile/'.kitchen-agent');folder.mkdir(mode=0o700,exist_ok=True);folder.chmod(0o700)
db=folder/'kitchen.db';con=sqlite3.connect(db);con.execute('pragma busy_timeout=5000')
with con:
 for table in ['kitchen_events','cook_sequences','kitchen_notes','fridge_items','family_members','shopping_items','meal_logs','secret_cravings','planned_meals','proactive_deliveries','proactive_state']:
  if con.execute("select 1 from sqlite_master where type='table' and name=?",(table,)).fetchone():con.execute('DELETE FROM '+table)
 con.execute('DELETE FROM recipes');con.execute('DELETE FROM household_profile')
con.executescript((root/'pack-1-agent-orchestration/schema/init.sql').read_text());con.execute('pragma wal_checkpoint(TRUNCATE)');con.execute('VACUUM');con.close()
subprocess.run(['python3',str(root/'pack-1-agent-orchestration/schema/seed_recipes.py')],check=True)
removed=[]
import shutil
for name in ['imports','receipts','uploads','dish-images']:
 p=folder/name
 if p.is_dir():
  count=sum(1 for f in p.rglob('*') if f.is_file());shutil.rmtree(p);removed.append(name+':'+str(count)+' files')
for p in folder.iterdir():
 if p.is_file() and (p.name.startswith(('receipt-','media-','scan-')) or p.suffix in ['.log','.jsonl']):p.unlink();removed.append(p.name)
for name in ['clone-startup.json','clone-startup.json.tmp','clone-startup.lock']:
 p=folder/name
 if p.is_file():p.unlink();removed.append(name)
# Only this project's workspace and this staging profile's private conversation artifacts.
# Platform-managed runtime credentials remain under platform control, never copied into project.
if os.environ.get('SIMMER_SANITIZE_PROFILE')=='1':
 # Stop the Hermes gateway before this opt-in sweep, so no process retains
 # an open private DB inode. Its native startup recreates empty stores.
 for name in ['sessions','memories','audio_cache','image_cache','logs','backups']:
  p=profile/name
  if p.is_dir():
   count=sum(1 for f in p.rglob('*') if f.is_file())
   shutil.rmtree(p);p.mkdir(mode=0o700);removed.append(name+':'+str(count)+' files')
 for name in ['state.db','memory_store.db','response_store.db','runs_idempotency.db']:
  for suffix in ['', '-wal', '-shm']:
   p=profile/(name+suffix)
   if p.is_file():p.unlink();removed.append(p.name)
 for name in ['USER.md','.bash_history','.python_history']:
  p=profile/name
  if p.is_file():p.unlink();removed.append(name)
 # Official Liveware login stores belong to THIS temporary staging, not the next clone.
 # Remove them without opening or reading tokens. Keep platform-managed ClawChat credentials.
 for p in [profile/'.clawling',profile/'home/.clawling']:
  if p.is_dir() and not p.is_symlink():
   count=sum(1 for f in p.rglob('*') if f.is_file());shutil.rmtree(p);removed.append(str(p.relative_to(profile))+':'+str(count)+' files')
print(json.dumps({'ok':True,'removed_project_artifacts':removed,'cold_start':True}))
PY
