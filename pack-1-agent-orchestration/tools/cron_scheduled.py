#!/usr/bin/env python3
"""Hermes No-Agent entrypoint: only a due SQLite reservation invokes the model."""
from pathlib import Path
import sys

# Installed under the Hermes profile's scripts/, with shared CLIs under tools/.
if (Path.home()/'tools/cron_daily_check.py').is_file():
    sys.path.insert(0,str(Path.home()/'tools'))
from cron_daily_check import main

if __name__=='__main__':
    sys.argv[1:]=['--speak']
    sys.exit(main())
