#!/usr/bin/env python3
"""Deploy the exact reviewed release archive to an explicitly selected staging."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ssh-args-file', required=True)
    parser.add_argument('--archive', required=True, type=Path)
    args = parser.parse_args()
    ssh = json.loads(Path(args.ssh_args_file).read_text())
    with tarfile.open(args.archive) as archive:
        for member in archive.getmembers():
            name = Path(member.name)
            if name.is_absolute() or '..' in name.parts or name.parts[0] != 'simmer' or not member.isfile():
                raise ValueError('Unsafe release archive member')
    payload = args.archive.read_bytes()
    result = subprocess.run(ssh + ['mkdir -p /opt/data/workspace; tar -xz -C /opt/data/workspace'],
                            input=payload, capture_output=True)
    print(json.dumps({'ok': result.returncode == 0, 'bytes': len(payload),
                      'sha256': hashlib.sha256(payload).hexdigest()}))
    if result.returncode:
        raise SystemExit(result.returncode)

if __name__ == '__main__':
    main()
