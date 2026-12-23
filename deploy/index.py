#!/usr/local/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Hosted demo over CGI for rental servers (e.g. Lolipop).

- Fictitious demo data is created automatically; anyone can view and edit it.
- The data is rebuilt on the first request of each day (Japan time).
- Roles are switched from the header: /admin/ /nurse/ /pharmacy/ /review/ /mock/.
- File attachments are refused. Never point this at real hospital data.

Upload the whole application folder, put this file next to app.py, fix the first
line to the server's Python 3 path, keep LF line endings and make it executable
(700/705/755 as the host requires). Demo data goes to ./demo-data (protected by
an .htaccess deny rule) unless MEDEVAL_DEMO_DATA is set.
"""
import os
import sys
from pathlib import Path
from wsgiref.handlers import CGIHandler

HERE = Path(__file__).resolve().parent


def _root():
    if os.environ.get('MEDEVAL_ROOT'):
        return Path(os.environ['MEDEVAL_ROOT'])
    for candidate in (HERE, HERE.parent):
        if (candidate / 'app.py').is_file():
            return candidate
    raise RuntimeError('Put index.py next to app.py or set MEDEVAL_ROOT')


ROOT = _root()
sys.path.insert(0, str(ROOT))
# The hosted demo never reads the production data directory.
os.environ.pop('MEDEVAL_PUBLIC_DEMO', None)
import app  # noqa: E402

app.enable_hosted_demo(Path(os.environ.get('MEDEVAL_DEMO_DATA') or ROOT / 'demo-data'))


def main():
    script = os.environ.get('SCRIPT_NAME', '')
    if not script.endswith('.py'):
        # Reached through DirectoryIndex (e.g. /medeval/): link to the script itself.
        script = script.rstrip('/') + '/index.py'
        os.environ['SCRIPT_NAME'] = script
    if not os.environ.get('PATH_INFO', '').strip('/'):
        sys.stdout.write('Status: 303 See Other\r\nLocation: ' + script + '/admin/\r\n'
                         'Cache-Control: no-store\r\n\r\n')
        sys.stdout.flush()
        return
    CGIHandler().run(app.application)


if __name__ == '__main__':
    main()
