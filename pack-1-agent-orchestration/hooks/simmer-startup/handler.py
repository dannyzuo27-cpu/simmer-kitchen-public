"""Start an idempotent per-clone installer without blocking gateway readiness."""
import subprocess
import sys


def handle(event_type, context):
    from hermes_cli.config import get_hermes_home
    profile = get_hermes_home()
    if (profile / 'simmer-startup.disabled').exists():
        return
    script = profile / 'workspace/simmer/pack-1-agent-orchestration/tools/clone_bootstrap.py'
    if not script.is_file():
        return
    state = profile / '.kitchen-agent'
    state.mkdir(mode=0o700, exist_ok=True)
    with (state / 'clone-bootstrap.log').open('ab') as log:
        subprocess.Popen([sys.executable, str(script), 'run', '--profile', str(profile),
                          '--workspace', str(profile / 'workspace/simmer')],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                         start_new_session=True)
