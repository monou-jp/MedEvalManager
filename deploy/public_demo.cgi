#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Read-only public demo over CGI. No database file is read or written.

For rental servers where .htaccess SetEnv is not available. Fix the first line
to the server's Python 3 path if needed, upload with LF line endings, and make
the file executable (e.g. 700 or 755 as the host requires).
"""
import os
import runpy
from pathlib import Path
os.environ['MEDEVAL_PUBLIC_DEMO']='1'
runpy.run_path(str(Path(__file__).resolve().with_name('index.cgi')),run_name='__main__')
