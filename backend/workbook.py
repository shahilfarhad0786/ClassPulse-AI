"""Small OOXML report without macros, formulas or linked resources."""
from io import BytesIO
from zipfile import ZipFile,ZIP_DEFLATED
from xml.sax.saxutils import escape
from datetime import datetime,timedelta,timezone

def as_ist(s):
    return datetime.fromisoformat(s).astimezone(timezone(timedelta(hours=5,minutes=30))).isoformat() if s else ''

def workbook(data):
    sheets={'Class summary':[['Room','Period','Teacher','Scheduled IST','End IST','First seen IST','Start','End','Minutes','Coverage %','Presence %','Meets 75%','Mode','V4 entry','V8 fallback','Profile','Review']],
            'Class Start Report':[], 'Early End Report':[]}
    for name in list(sheets)[1:]:
        sheets[name].append(['Room','Period','Teacher','Status','Scheduled IST','Actual IST','Minutes','Confirmed IST','Return IST','Evidence seconds'])
    sheets['Temporary gaps']=[['Room','Period','Teacher','Lost IST','Seen again IST','Gap seconds']]
    for s in data['sessions']:
        p=s['presence_summary']
        ident=[s['room'],s['period'],s['teacher']]
        sheets['Class summary'].append(ident+[as_ist(s['scheduled_start']),as_ist(s['end_assessment']['scheduled_end']),as_ist(s['first_confirmed_at']),
            s['status'],s['end_assessment']['status'],p['detected_minutes'],p['coverage_percent'],p['class_presence_percent'],
            'N/A' if p['meets_75'] is None else 'YES' if p['meets_75'] else 'NO',data['mode'],data['threshold'],data.get('secondary_threshold'),'Exam hall' if data.get('exam') else 'Classroom','Model estimate - verify against recording'])
        for g in s.get('temporary_gaps',[]):
            delta=datetime.fromisoformat(g['return_time'])-datetime.fromisoformat(g['actual'])
            sheets['Temporary gaps'].append(ident+[as_ist(g['actual']),as_ist(g['return_time']),round(delta.total_seconds(),2)])
        for e in s['events']:
            sheets[e['report']].append(ident+[e['status'],as_ist(e['scheduled']),as_ist(e['actual']),e['minutes'],as_ist(e['confirmed_at']),as_ist(e['return_time']),', '.join(map(str,e['evidence_seconds']))])
    buf=BytesIO()
    ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    links='http://schemas.openxmlformats.org/package/2006/relationships'
    mime='application/vnd.openxmlformats-officedocument.spreadsheetml.'
    def cell(x):
        if isinstance(x,(float,int)):return f'<c><v>{x}</v></c>'
        txt=escape(''.join(c for c in str(x if x is not None else 'N/A') if ord(c)>=32))
        return f'<c t="inlineStr"><is><t>{txt}</t></is></c>'
    with ZipFile(buf,'w',ZIP_DEFLATED) as z:
        ids=range(1,len(sheets)+1)
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'+f'<Override PartName="/xl/workbook.xml" ContentType="{mime}sheet.main+xml"/>'+''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{mime}worksheet+xml"/>' for i in ids)+'</Types>')
        z.writestr('_rels/.rels',f'<Relationships xmlns="{links}"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml',f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets>'+''.join(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>' for i,name in enumerate(sheets,1))+'</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels',f'<Relationships xmlns="{links}">'+''.join(f'<Relationship Id="rId{i}" Type="{rel}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in ids)+'</Relationships>')
        for i,rows in enumerate(sheets.values(),1):
            z.writestr(f'xl/worksheets/sheet{i}.xml',f'<worksheet xmlns="{ns}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="14" width="28" customWidth="1"/></cols><sheetData>'+''.join('<row>'+''.join(map(cell,row))+'</row>' for row in rows)+'</sheetData></worksheet>')
    return buf.getvalue()


