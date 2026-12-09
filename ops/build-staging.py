#!/usr/bin/env python3
"""Package an explicit source allowlist, excluding household state and evidence."""
from pathlib import Path
import hashlib
import json
import tarfile
import argparse

ROOT=Path(__file__).resolve().parents[1]

def sources():
    files=[]
    for folder in ('pack-1-agent-orchestration','pack-2-liveware-dashboard','tests'):
        for path in (ROOT/folder).rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix!='.pyc':
                files.append(path)
    files.extend(ROOT/'ops'/name for name in ('README.md','sanitize-for-market.sh','supervisor-kitchen.conf','build-staging.py'))
    return sorted(files)


def build(target=None):
    target=Path(target) if target else ROOT/'output/simmer-staging-build.tar.gz'
    target.parent.mkdir(exist_ok=True)
    files=sources()
    with tarfile.open(target,'w:gz') as archive:
        for path in files:
            info=archive.gettarinfo(str(path),'simmer/'+str(path.relative_to(ROOT)))
            info.uid=info.gid=0;info.uname=info.gname='';info.mtime=0
            with path.open('rb') as stream:archive.addfile(info,stream)
    result={'files':len(files),'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}
    print(json.dumps(result))
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--out');build(parser.parse_args().out)
