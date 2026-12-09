#!/usr/bin/env python3
"""Anonymous release checks and explicitly approved, rollback-protected updates."""
import argparse
import fcntl
import http.client
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit, urljoin

def default_workspace(script=None, profile=None):
    script = Path(script or __file__).resolve()
    profile = Path(profile or Path.home()).resolve()
    checkout = profile/'workspace/simmer'
    if script.parent == profile/'tools' and checkout.is_dir():return checkout
    return script.parents[2]


REPO = os.environ.get('SIMMER_UPDATE_REPO', 'dannyzuo27-cpu/simmer-kitchen-public')
BRANCH = os.environ.get('SIMMER_UPDATE_BRANCH', 'main')
WORKSPACE = Path(os.environ.get('SIMMER_WORKSPACE', default_workspace()))
HOME = Path(os.environ.get('KITCHEN_AGENT_HOME', Path.home()/'.kitchen-agent'))
PROFILE = Path('/opt/data')
PACKS = ('pack-1-agent-orchestration', 'pack-2-liveware-dashboard')
SUPERVISOR = Path('/opt/clawnest/bin/supervisord')
LIMIT = 100 * 1024 * 1024
SHA = re.compile(r'^[0-9a-f]{40}$')


def validate_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.hostname not in {'api.github.com', 'codeload.github.com'}
            or parsed.username or parsed.password or parsed.port not in (None, 443)):
        raise ValueError('unapproved update URL')
    addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError('non-public update address')
    return parsed, addresses[0][4][0]


def fetch(url, limit=LIMIT):
    """Pin a validated public IP; TLS still verifies the original GitHub hostname."""
    for _ in range(4):
        parsed, address = validate_url(url)
        conn = http.client.HTTPSConnection(parsed.hostname, timeout=10)
        raw = socket.create_connection((address, 443), timeout=10)
        try:
            conn.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=parsed.hostname)
            conn.request('GET', parsed.path + ('?' + parsed.query if parsed.query else ''),
                         headers={'User-Agent': 'SimmerKitchen/1.0', 'Accept': 'application/vnd.github+json'})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                url = urljoin(url, response.getheader('Location', '')); continue
            if response.status != 200:raise ValueError('GitHub HTTP ' + str(response.status))
            data = response.read(limit + 1)
            if len(data) > limit:raise ValueError('release exceeds size limit')
            return data
        finally:
            conn.close(); raw.close()
    raise ValueError('too many update redirects')


def fetch_json(url):
    return json.loads(fetch(url, 1024 * 1024))


def latest(ref=None):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', REPO):raise ValueError('invalid repository')
    result = fetch_json('https://api.github.com/repos/' + REPO + '/commits/' + quote(ref or BRANCH, safe=''))
    if not SHA.fullmatch(result.get('sha', '')):raise ValueError('invalid commit SHA')
    return result


def current():
    version = WORKSPACE/'.simmer-version'
    if version.exists():return version.read_text().strip()
    return subprocess.check_output(['git', '-C', str(WORKSPACE), 'rev-parse', 'HEAD'], stderr=subprocess.DEVNULL, text=True).strip()


def atomic_json(path, value):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, ensure_ascii=False, separators=(',', ':')); stream.flush(); os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):os.unlink(name)


def check(notification_gate=None):
    old = current(); release = latest(); sha = release['sha']
    state_path = HOME/'update_state.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    if old == sha or state.get('last_notified_sha') == sha:return None
    if notification_gate is not None and not notification_gate():return None
    state['last_notified_sha'] = sha; atomic_json(state_path, state)
    return {'update_available': True, 'repo': REPO, 'current_sha': old, 'latest_sha': sha,
            'short_sha': sha[:7], 'summary': release['commit']['message'].splitlines()[0][:500],
            'published_at': release['commit']['committer']['date']}


def protected(path):
    return any(p in {'dish-images', '.env', 'ui_master_reference.html', '__pycache__'}
               or p.startswith('.env.') or p.endswith(('.db', '.db-wal', '.db-shm', '.pyc')) for p in path.parts)


def unpack(archive, destination):
    with tarfile.open(archive, 'r:gz') as tar:
        members = []; total = 0; root = None; seen = set()
        for member in tar:
            members.append(member)
            if len(members) > 20000:raise ValueError('too many archive entries')
            path = PurePosixPath(member.name)
            if (path.is_absolute() or '..' in path.parts or '\\' in member.name or not path.parts
                    or not (member.isdir() or member.isfile()) or member.name in seen):
                raise ValueError('unsafe archive entry')
            seen.add(member.name)
            root = root or path.parts[0]
            if path.parts[0] != root:raise ValueError('multiple archive roots')
            total += member.size
            if total > 400 * 1024 * 1024:raise ValueError('expanded archive exceeds limit')
        for member in members:
            path = PurePosixPath(member.name)
            if len(path.parts) < 2 or path.parts[1] not in PACKS or protected(path):continue
            target = destination.joinpath(*path.parts[1:])
            if member.isdir():target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as source, target.open('wb') as output:shutil.copyfileobj(source, output)
                target.chmod(0o755 if member.mode & 0o111 else 0o644)
    if not all((destination/p).is_dir() for p in PACKS):raise ValueError('missing release packs')


def targets(source):
    result = [(source/name, WORKSPACE/name) for name in PACKS]
    if all((PROFILE/name).is_dir() for name in ('tools', 'schema', 'skills/kitchen-steward')):
        pack = source/PACKS[0]
        result += [(pack/name, PROFILE/name) for name in ('tools', 'schema', 'skills/kitchen-steward')]
        result += [(pack/'GREETING_AND_PROACTIVE.md', PROFILE/'GREETING_AND_PROACTIVE.md'),
                   (pack/'tools/update_scheduled.py', PROFILE/'scripts/update_scheduled.py')]
    return result


def reject_symlinks(path):
    if any(p.is_symlink() for p in (path, *path.parents)):raise ValueError('symlink in update target')
    if path.is_dir() and any(p.is_symlink() for p in path.rglob('*')):raise ValueError('symlink inside update target')


def sync(source, target):
    if source.is_dir():
        target.mkdir(parents=True, exist_ok=True)
        for child in source.iterdir():
            if not protected(Path(child.name)):sync(child, target/child.name)
    else:shutil.copy2(source, target)
    if PROFILE in target.parents and target != WORKSPACE:
        # On the container all copied authored files belong to the runtime user.
        import pwd
        account = pwd.getpwnam('hermes')
        if os.geteuid() == 0:os.chown(target, account.pw_uid, account.pw_gid)
        elif target.stat().st_uid != account.pw_uid:raise PermissionError('runtime file is not owned by hermes')


def restart():
    if not SUPERVISOR.exists():return
    subprocess.run([str(SUPERVISOR), 'ctl', 'restart', 'simmer-kitchen'], check=True, capture_output=True, timeout=30)
    for _ in range(20):
        conn = http.client.HTTPConnection('127.0.0.1', 8787, timeout=2)
        try:
            conn.request('GET', '/api/health')
            if conn.getresponse().status == 200:return
        except OSError:pass
        finally:conn.close()
        time.sleep(1)
    raise RuntimeError('kitchen health check failed')


def apply(ref=None):
    old = current(); backup = None; snapshots = []; modified = False
    version = WORKSPACE/'.simmer-version'
    reject_symlinks(version)
    old_version = version.read_bytes() if version.exists() else None
    try:
        if ref and not SHA.fullmatch(ref):raise ValueError('--sha requires a full commit SHA')
        release = latest(ref); sha = release['sha']
        with tempfile.TemporaryDirectory(prefix='simmer-update-') as temp:
            temp = Path(temp); archive = temp/'release.tar.gz'
            archive.write_bytes(fetch('https://codeload.github.com/' + REPO + '/tar.gz/' + sha))
            source = temp/'source'; source.mkdir(); unpack(archive, source)
            mappings = targets(source)
            for src, dst in mappings:
                reject_symlinks(dst)
                if not src.exists():raise ValueError('missing runtime source')
            backup = HOME/'backups'/('pre-update-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
            backup.mkdir(parents=True, mode=0o700)
            db = HOME/'kitchen.db'
            if db.exists():
                with sqlite3.connect(db.as_uri()+'?mode=ro', uri=True) as conn, sqlite3.connect(backup/'kitchen.db') as dest:conn.backup(dest)
            for i, (src, dst) in enumerate(mappings):
                saved = backup/str(i); exists = dst.exists()
                if exists:
                    if dst.is_dir():shutil.copytree(dst, saved)
                    else:shutil.copy2(dst, saved)
                snapshots.append((dst, saved, exists))
            if old_version is not None:(backup/'.simmer-version').write_bytes(old_version)
            modified = True
            for src, dst in mappings:sync(src, dst)
            version.write_text(sha+'\n'); restart()
        return {'ok': True, 'updated_from': old, 'updated_to': sha, 'backup_dir': str(backup)}
    except Exception:
        restored = False; restarted = False
        if modified:
            try:
                for dst, saved, existed in reversed(snapshots):
                    if dst.is_dir():shutil.rmtree(dst)
                    elif dst.exists():dst.unlink()
                    if existed:
                        if saved.is_dir():shutil.copytree(saved, dst)
                        else:shutil.copy2(saved, dst)
                if old_version is None:version.unlink(missing_ok=True)
                else:version.write_bytes(old_version)
                restored = True
                restart(); restarted = True
            except Exception:pass
        return {'ok': False, 'rolled_back': restored, 'rollback_healthy': restarted,
                'error': 'update failed; previous code restored' if restored else 'update failed; inspect local backup',
                'backup_dir': str(backup) if backup else None}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true'); mode.add_argument('--apply', action='store_true')
    parser.add_argument('--confirm-user-approved', action='store_true'); parser.add_argument('--sha')
    args = parser.parse_args(argv)
    if args.apply and not args.confirm_user_approved:parser.error('--apply requires --confirm-user-approved')
    try:
        HOME.mkdir(parents=True, mode=0o700, exist_ok=True)
        with (HOME/'update.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = check() if args.check else apply(args.sha)
        if result:print(json.dumps(result, ensure_ascii=False, separators=(',', ':')))
        return 1 if result and result.get('ok') is False else 0
    except Exception:
        if args.check:return 0
        print('{"ok":false,"rolled_back":false,"error":"update unavailable or another update is running"}')
        return 1

if __name__ == '__main__':raise SystemExit(main())
