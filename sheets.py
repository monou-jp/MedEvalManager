# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 MONOU (https://monou.jp)
"""Minimal text workbook interchange; no Office automation or formulas."""
import io,zipfile,re,xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
def build(rows):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        for p,kind,target in [('_rels/.rels','officeDocument','xl/workbook.xml'),('xl/_rels/workbook.xml.rels','worksheet','worksheets/sheet1.xml')]:
            z.writestr(p,f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{REL}/{kind}" Target="{target}"/></Relationships>')
        z.writestr('xl/workbook.xml',f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets><sheet name="MedEval" sheetId="1" r:id="rId1"/></sheets></workbook>')
        xml=[f'<worksheet xmlns="{NS}"><cols><col min="1" max="12" width="24" customWidth="1"/></cols><sheetData>']
        for n,row in enumerate(rows,1):
            xml.append(f'<row r="{n}">')
            for j,value in enumerate(row):
                v=escape(re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',str(value)))
                xml.append(f'<c r="{chr(65+j)}{n}" t="inlineStr"><is><t xml:space="preserve">{v}</t></is></c>')
            xml.append('</row>')
        z.writestr('xl/worksheets/sheet1.xml',''.join(xml)+'</sheetData></worksheet>')
    return buf.getvalue()
def download(a,rows):
    a.res.content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    a.res.set_header('Content-Disposition','attachment; filename=medeval.xlsx')
    return build(rows)
def read(b):
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        if len(z.infolist())>100 or sum(e.file_size for e in z.infolist())>12000000 or any(p.lower().endswith('.bin') for p in z.namelist()):raise ValueError()
        def xml(p):
            s=z.read(p).decode('utf-8-sig')
            if '<!' in s or '\0' in s:raise ValueError()
            return ET.fromstring(s)
        shared=[]
        if 'xl/sharedStrings.xml' in z.namelist():shared=[''.join(n.itertext()) for n in xml('xl/sharedStrings.xml')]
        rows=[]
        for r in xml('xl/worksheets/sheet1.xml').findall('.//{*}row'):
            row=['']*6
            for cell in r.findall('{*}c'):
                if cell.find('{*}f') is not None:raise ValueError()
                col=re.fullmatch(r'([A-F])\d+',cell.get('r',''))
                if not col:raise ValueError()
                v=cell.findtext('{*}v','')
                t=cell.get('t')
                if t=='s':v=shared[int(v)]
                elif t=='inlineStr':v=''.join(cell.find('{*}is').itertext())
                row[ord(col[1])-65]=v.strip()
            if any(row):rows.append(row)
            if len(rows)>2001:raise ValueError()
        return rows
