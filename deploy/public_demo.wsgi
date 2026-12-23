# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
# Use a dedicated process for the public demo.
import sys
import os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
os.environ['MEDEVAL_PUBLIC_DEMO']='1'
import app
if not app.PUBLIC:
    raise RuntimeError('Dedicated demo process required')
application=app.application
