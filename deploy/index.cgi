#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Copy only this gateway to the public directory. Configure paths in Apache."""
import os
import sys
from wsgiref.handlers import CGIHandler
from pathlib import Path
def _root():
    # MEDEVAL_ROOT wins. Otherwise look next to this script and one level up
    # (repository layout deploy/index.cgi), so hosts without SetEnv still work.
    if os.environ.get('MEDEVAL_ROOT'):
        return os.environ['MEDEVAL_ROOT']
    here=Path(__file__).resolve().parent
    for candidate in (here,here.parent):
        if (candidate/'app.py').is_file():
            return str(candidate)
    raise RuntimeError('Set MEDEVAL_ROOT to the MedEval application directory')
sys.path.insert(0,_root())
import app
if not app.PUBLIC and os.environ.get('DOCUMENT_ROOT'):
    # A database below the web root could be downloaded directly.
    if app._within(app.DATA,Path(os.environ['DOCUMENT_ROOT']).resolve()):
        raise RuntimeError('MEDEVAL_DATA must be outside DOCUMENT_ROOT')
if not app.PUBLIC and not (app.DATA/'medeval.db').is_file():
    raise RuntimeError('Initialize the private database before CGI deployment')
if not os.environ.get('PATH_INFO'):
    print('Status: 303 See Other')
    print('Location: '+os.environ['SCRIPT_NAME']+'/')
    print()
else:
    CGIHandler().run(app.application)

