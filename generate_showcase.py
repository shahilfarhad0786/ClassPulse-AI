"""Rebuild the browser fixtures with the production session. No camera or model access."""
from datetime import datetime, timedelta, UTC
import json
from pathlib import Path
from backend.classroom_worker import Session, ScheduledClass

ROOT = Path(__file__).resolve().parent
START = datetime(2026, 1, 1, 9, tzinfo=UTC)
DURATION = 1800


def at(second):
    return START + timedelta(seconds=second)


def build(room, arrival, leave, back, outage):
    session = Session(ScheduledClass(room, 'P1', 'Demo', START, at(DURATION)), START, 1)
    segments = []
    checkpoints = []
    for i in range(DURATION):
        yes = i >= arrival and (i < leave or i >= back)
        if outage and 240 <= i < 540:
            yes = None
        if not segments or segments[-1][2] != yes:
            segments.append([i, i, yes])
        segments[-1][1] = i + 1
        session.observe(at(i), yes, lambda: (i, b''), lambda image: None)
        summary = session.summary()
        key = [summary['status'], summary['end_assessment']['status']]
        if not checkpoints or checkpoints[-1][1:] != key:
            checkpoints.append([i, *key])
    session.finish(at(DURATION))
    summary = session.summary(True)
    checkpoints.append([DURATION, summary['status'], summary['end_assessment']['status']])
    stats = summary['presence_summary']
    assert (stats['meets_75'] is None) == outage
    assert stats['missing_seconds'] == (300 if outage else 0)
    def seconds(value):
        return int((datetime.fromisoformat(value) - START).total_seconds()) if value else None
    events = [[e['status'], seconds(e['actual']), seconds(e['confirmed_at']), seconds(e['return_time'])]
              for e in summary['events']]
    return dict(room=room, segments=segments, milestones=checkpoints, events=events,
                percent=stats['class_presence_percent'], qualifies=stats['meets_75'])


def payload():
    rows = [build(*room, outage) for room in [('Room 101',420,1080,1140), ('Room 102',30,1380,1800)]
            for outage in (False, True)]
    assert rows[0]['events'] == [['Late start',420,420,None],['Ended early',1080,1090,1140]]
    assert rows[0]['qualifies'] is False and rows[2]['qualifies'] is True
    assert rows[1]['milestones'][-1][1] == 'No data'
    return 'const cases = ' + json.dumps(rows, separators=(',', ':')) + ';\n'


if __name__ == '__main__':
    target = ROOT/'showcase'/'cases.js'
    target.parent.mkdir(exist_ok=True)
    target.write_text(payload(), encoding='utf-8', newline='\n')
    print('PASS four synthetic rule traces')
