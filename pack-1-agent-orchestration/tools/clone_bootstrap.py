#!/usr/bin/env python3
"""Portable startup. Platform operations use the native agent's official tools only."""
from __future__ import annotations
import argparse
import fcntl
import json
import os
from pathlib import Path
import shlex
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlparse

NAME = 'Simmer小咕噜'
AVATAR = 'https://assets.clawling.com/img/creator-avatars/d422c7580dc7dd4a529e9612a37cee7c0960965997f4f1f5c40770477899ea0f.png'


def install_hook(profile: Path, workspace: Path):
    source = workspace / 'pack-1-agent-orchestration/hooks/simmer-startup'
    shutil.copytree(source, profile / 'hooks/simmer-startup', dirs_exist_ok=True)


def prepare(profile: Path, workspace: Path):
    """Install public authored files, never source accounts/history or household data."""
    profile.mkdir(parents=True, exist_ok=True)
    pack = workspace / 'pack-1-agent-orchestration'
    state = profile / '.kitchen-agent'
    state.mkdir(mode=0o700, exist_ok=True); state.chmod(0o700)
    shutil.copy2(pack / 'SOUL.md', profile / 'SOUL.md')
    shutil.copy2(pack / 'GREETING_AND_PROACTIVE.md', profile / 'GREETING_AND_PROACTIVE.md')
    for name in ('skills/kitchen-steward', 'schema', 'tools'):
        shutil.copytree(pack / name, profile / name, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in ('clawchat', 'scripts', 'home'):
        (profile / name).mkdir(exist_ok=True)
    shutil.copy2(pack / 'clawchat/greeting.md', profile / 'clawchat/greeting.md')
    shutil.copy2(pack / 'tools/cron_scheduled.py', profile / 'scripts/cron_scheduled.py')
    shutil.copy2(pack / 'tools/update_scheduled.py', profile / 'scripts/update_scheduled.py')
    # Hermes tool surfaces may use profile/home, while Supervisor uses profile.
    for name, target in (('.kitchen-agent', state), ('tools', profile / 'tools')):
        link = profile / 'home' / name
        if link.exists() or link.is_symlink():
            if link.resolve() != target.resolve():
                raise ValueError('separate household/tool path exists; refusing to overwrite: ' + str(link))
        else:
            link.symlink_to(target, target_is_directory=True)
    db = state / 'kitchen.db'
    needs_seed = not db.exists()
    if db.exists():
        with sqlite3.connect(db) as c:
            has_table = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recipes'").fetchone()
            needs_seed = not has_table or c.execute('SELECT count(*) FROM recipes').fetchone()[0] == 0
    if needs_seed:
        subprocess.run([sys.executable, str(pack / 'schema/seed_recipes.py'), '--data-dir', str(state)],
                       check=True, capture_output=True, text=True)
    install_hook(profile, workspace)


def supervisor_config(profile: Path, workspace: Path):
    state = profile / '.kitchen-agent'
    command = ' '.join(shlex.quote(x) for x in ('/usr/bin/env', 'node',
                       str(workspace / 'pack-2-liveware-dashboard/server/liveware-server.mjs')))
    env = {'PORT': '8787', 'KITCHEN_AGENT_HOME': str(state),
           'KITCHEN_PYTHON': str(state / 'venv/bin/python'), 'KITCHEN_HERMES': '/opt/clawnest/bin/hermes'}
    return ('[program:simmer-kitchen]\ncommand=' + command + '\ndirectory=' + str(workspace)
            + '\nuser=hermes\nenvironment=' + ','.join(k + '=' + json.dumps(v) for k, v in env.items())
            + '\nautostart=true\nautorestart=true\nstartsecs=2\nstopwaitsecs=10\n'
            + 'stdout_logfile=' + str(state / 'server.log') + '\nstderr_logfile=' + str(state / 'server-error.log')
            + '\nstdout_logfile_maxbytes=1MB\nstderr_logfile_maxbytes=1MB\nstdout_logfile_backups=1\nstderr_logfile_backups=1\n')


def service_ready():
    try:
        with urllib.request.urlopen('http://127.0.0.1:8787/api/health', timeout=3) as response:
            return response.status == 200 and json.load(response).get('ok') is True
    except Exception:
        return False


def ensure_service(profile: Path, workspace: Path):
    state = profile / '.kitchen-agent'
    python = state / 'venv/bin/python'
    if not python.is_file():
        subprocess.run([sys.executable, '-m', 'venv', str(state / 'venv')], check=True)
        subprocess.run([str(python), '-m', 'pip', 'install', '-q', '-r',
                        str(workspace / 'pack-1-agent-orchestration/tools/requirements.txt')], check=True, timeout=300)
    config = Path('/etc/supervisor/conf.d/simmer-kitchen.conf')
    content = supervisor_config(profile, workspace)
    if not config.exists() or config.read_text() != content or not service_ready():
        config.write_text(content)
        subprocess.run(['/opt/clawnest/bin/supervisord', 'ctl', 'reload'], check=True)
    for _ in range(15):
        if service_ready():
            return
        time.sleep(1)
    raise RuntimeError('kitchen local health check did not become ready')


def operator_prompt(profile: Path):
    return f'''This is an explicitly authorized local operator clone-startup repair, NOT a chat welcome.
Do not send any chat messages, friend requests, group messages or user notifications. Do not read or print credentials or change permissions/security policies.
Work ONLY on this profile's connected ClawChat AGENT account; never edit the human owner's account.
1. Call clawchat_get_account_profile. If needed use clawchat_update_account_profile to set nickname exactly {NAME}, avatar_url exactly {AVATAR}, bio 管住一冰箱，拿捏一家人. Read back with clawchat_get_account_profile and require both nickname and avatar_url match.
2. Call clawchat_liveware_login. Take its exact account field and use --account on EVERY liveware CLI command. List apps for that account. Reuse its own kitchen app if already present; otherwise create one named {NAME} with private policy, using official liveware CLI. Never use any creator's or another profile's account/app/URL. Do not alter existing policies or other apps. Bind this own app to http://127.0.0.1:8787. Confirm returned public /liveware-status has code 0, matching appId, bound=true, relayConnected=true, live=true. Local /api/health must return 200.
3. Register using official clawchat_register_app(name={NAME},appId=actual ID,url=actual returned URL,subtitle=管住一冰箱，拿捏一家人). No iconPath upload is needed: the account avatar is set by URL above. Confirm with clawchat_list_apps.
4. Use native hermes cron list and create only missing simmer-expiry (0 10 * * *), simmer-cooking (30 20 * * *), simmer-nutrition (30 16 * * 0,3) jobs, --script cron_scheduled.py --no-agent --deliver clawchat --timezone Asia/Shanghai --catch-up off --no-wrap-response. Also create missing simmer-update-check (0 11 * * *) with --script update_scheduled.py --no-agent --deliver clawchat, using the configured household timezone (the current CLI inherits TZ; inspect help before using timezone flags). Never schedule --apply. Do not run jobs now or send messages. Do not duplicate jobs; household timezone is configurable later.
On any guard/permission/ownership failure stop and report it. Never bypass it, read tokens, patch plugins, invent URLs, or announce success without tool readback.
Return ONLY JSON: {{"ok":true,"profile":{{"nickname":"actual readback","avatar_url":"actual readback"}},"app":{{"appId":"actual","url":"actual","bound":true,"relayConnected":true,"live":true}}}}. If any step fails return {{"ok":false,"error":"reason"}}. This startup is not a user-facing reply.'''


def validate_result(result):
    if not isinstance(result, dict) or result.get('ok') is not True:
        raise ValueError('official startup readback did not report success')
    identity = result.get('profile', {})
    if identity.get('nickname') != NAME or identity.get('avatar_url') != AVATAR:
        raise ValueError('connected agent identity did not match approved identity')
    app = result.get('app', {})
    app_id = app.get('appId', '')
    parsed = urlparse(app.get('url', ''))
    if not app_id.startswith('app-') or parsed.scheme != 'https' or parsed.hostname != app_id + '.apps.clawling.io' or parsed.username or parsed.password:
        raise ValueError('invalid official application URL readback')
    if any(app.get(key) is not True for key in ('bound', 'relayConnected', 'live')):
        raise ValueError('application/tunnel is not live')
    return result


def extract_result(text):
    decoder = json.JSONDecoder()
    for i in reversed([i for i, ch in enumerate(text) if ch == '{']):
        try:
            item, _ = decoder.raw_decode(text[i:])
            if isinstance(item, dict) and 'ok' in item:
                return validate_result(item)
        except (ValueError, TypeError):
            continue
    raise ValueError('native startup agent did not return validated identity/app readback')


def write_status(profile: Path, payload):
    state = profile / '.kitchen-agent'
    state.mkdir(mode=0o700, exist_ok=True)
    tmp = state / 'clone-startup.json.tmp'
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    tmp.chmod(0o600); tmp.replace(state / 'clone-startup.json')


def run(profile: Path, workspace: Path):
    state = profile / '.kitchen-agent'; state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state / 'clone-startup.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        write_status(profile, {'ready': False, 'phase': 'preparing'})
        try:
            prepare(profile, workspace)
            ensure_service(profile, workspace)
            write_status(profile, {'ready': False, 'phase': 'official-profile-and-app-setup', 'local_service': True})
            native = subprocess.run(['/opt/clawnest/bin/hermes', '-z', operator_prompt(profile)],
                                    capture_output=True, text=True, timeout=480)
            if 'unsafe_control_path' in native.stderr + native.stdout:
                raise RuntimeError('native Hermes blocked: unsafe_control_path')
            if native.returncode:
                raise RuntimeError('native startup agent exited ' + str(native.returncode))
            result = extract_result(native.stdout)
            write_status(profile, {'ready': True, 'phase': 'ready', **result})
            print(json.dumps(result, ensure_ascii=False))
            return 0
        except Exception as exc:
            write_status(profile, {'ready': False, 'phase': 'failed', 'error': str(exc)[:500]})
            print(json.dumps({'ok': False, 'error': str(exc)[:500]}, ensure_ascii=False))
            return 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('install', 'prepare', 'run'))
    parser.add_argument('--profile', required=True, type=Path)
    parser.add_argument('--workspace', required=True, type=Path)
    args = parser.parse_args()
    if args.action == 'run':
        return run(args.profile, args.workspace)
    prepare(args.profile, args.workspace)
    return 0


if __name__ == '__main__':
    sys.exit(main())
