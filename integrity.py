# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""File type admission and optional authenticity tags for exported audit snapshots."""
from pathlib import Path
import hashlib
import hmac
import io
import os
import zipfile
import zlib
import xml.etree.ElementTree as ET

def admitted(filename,data):
    if not data or any(ord(c)<32 or c in '<>:"|?*/\\' for c in filename) or len(filename)>220:
        return False
    kind=filename.lower().rsplit('.',1)[-1]
    if kind in ('txt','csv'):
        if b'\x00' in data or data.startswith((b'MZ',b'PK\x03\x04')):
            return False
        for encoding in ('utf-8-sig','cp932'):
            try:
                data.decode(encoding)
                return True
            except UnicodeError:
                continue
        return False
    if kind=='pdf':
        return data.startswith(b'%PDF-') and b'%%EOF' in data[-4096:]
    if kind=='png':
        return data.startswith(b'\x89PNG\r\n\x1a\n') and data[12:16]==b'IHDR' and b'IEND' in data[-32:]
    if kind in ('jpg','jpeg'):
        return data.startswith(b'\xff\xd8\xff') and b'\xff\xd9' in data[-256:]
    if kind not in ('docx','xlsx','pptx') or not data.startswith(b'PK\x03\x04'):
        return False
    entry={'docx':'word/document.xml','xlsx':'xl/workbook.xml','pptx':'ppt/presentation.xml'}[kind]
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names=z.namelist()
            if len(names)>5000 or len(names)!=len(set(names)) or entry not in names:
                return False
            if sum(x.file_size for x in z.infolist())>128*1024*1024:
                return False
            for info in z.infolist():
                path=info.filename.lower()
                if (info.flag_bits & 1 or path.startswith('/') or '\\' in path
                    or '..' in path.split('/') or 'vbaproject' in path or '/activex/' in path
                    or path.endswith(('.exe','.dll','.js','.vbs','.bat','.cmd'))):
                    return False
            if z.getinfo('[Content_Types].xml').file_size>1024*1024:
                return False
            manifest=z.read('[Content_Types].xml')
            if b'<!' in manifest or b'\x00' in manifest or b'macroenabled' in manifest.lower():
                return False
            root=ET.fromstring(manifest)
            return any(x.get('PartName')=='/'+entry for x in root)
    except (zipfile.BadZipFile,KeyError,ValueError,RuntimeError,ET.ParseError,LookupError,EOFError,NotImplementedError,zlib.error):
        return False

def tag(path):
    key=os.environ.get('MEDEVAL_AUDIT_KEY','').encode()
    if len(key)<32:
        raise ValueError('MEDEVAL_AUDIT_KEY must contain at least 32 random bytes')
    mac=hmac.new(key,digestmod=hashlib.sha256)
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(65536),b''):
            mac.update(block)
    return mac.hexdigest()

def seal(path):
    if os.environ.get('MEDEVAL_AUDIT_KEY'):
        Path(str(path)+'.hmac').write_text(tag(path),'ascii')

def verify(path):
    return hmac.compare_digest(tag(path).encode(),Path(str(path)+'.hmac').read_bytes().strip())

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('archive')
    args=parser.parse_args()
    if not verify(args.archive):
        raise SystemExit('Verification failed')
    print('Verified')

