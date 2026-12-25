"""Millisecond edges through the production session and monitor."""
from datetime import datetime,timedelta,UTC
from backend.classroom_worker import Session,ScheduledClass
from backend.monitor import PeriodMonitor
base=datetime(2026,1,1,tzinfo=UTC)
def at(t):
    return base+timedelta(seconds=t)
slot=ScheduledClass('A','P','Fixture',base,at(1800))

def test(t,arrival):
    s=Session(slot,base,1)
    for i in sorted(set(range(1800))|{t}):
        s.observe(at(i),i>=t if arrival else i<t,lambda:(i,b''),lambda x:str(x[0]))
    s.finish(at(1800))
    return s.summary(True)

for t in [299.999,300,300.001,899.999,900,900.001]:
    result=test(t,True)
    expected='Started on time' if t<=300 else 'Late start' if t<=900 else 'Not attended'
    assert result['status']==expected,(t,result)
    assert len(result['events'])==int(t>300)
    print(t,expected)
for t in (1499.999,1500,1500.001):
    r=test(t,False)
    assert r['end_assessment']['status']==('Ended early' if t<1500 else 'Ended on time')
    print(t,r['end_assessment']['status'])
for t in (1349.999,1350,1350.001):
    r=test(t,False)['presence_summary']
    assert r['meets_75']==(t>=1350)
    print(t,r['meets_75'])
for t in [9.999,10,10.001]:
    m=PeriodMonitor(slot,base)
    for i in [0,*range(1,11),1+t]:
        m.observe(at(i),dict(person_in_zone=i==0,presence_confirmed=i==0))
    assert len(m.events)==int(t>=10)
    if m.events:
        assert m.events[0]['actual']==at(1).isoformat()
    print(t,len(m.events))
for gap in (2.999,3,3.001):
    m=PeriodMonitor(slot,base)
    for i in (0,gap):
        m.observe(at(i),dict(person_in_zone=False,presence_confirmed=False))
    assert (m.start_status=='No data')==(gap>3)
print('PASS 18 millisecond boundary cases')
failures=[]
for hz in (1,2,5,10,25,30):
    s=Session(slot,base,1.1)
    for i in range(1800*hz):
        s.observe(at(i/hz),i<1350*hz,lambda:(i,b''),lambda x:str(x[0]))
    s.finish(slot.end)
    print('75 percent',hz,s.detected,s.summary()['presence_summary']['meets_75'])
    if not s.summary()['presence_summary']['meets_75']:
        failures.append(f'75% at {hz} fps')
for start in (0,.001,.1):
    s=Session(slot,base,1.5)
    for i in range(905):
        s.observe(at(i+start),i>=301,lambda:(i,b''),lambda x:str(x[0]))
    print('offset',start,s.summary()['status'])
for delay in (0,.001):
    s=Session(slot,base,1)
    for i in range(901):
        s.observe(at(i),False,lambda:(i,b''),lambda x:str(x[0]),checking=i==899)
        if i==899:
            s.finish(at(900+delay))
            print('pending finish',delay,s.summary()['status'])
            if s.summary()['status']!='No data' or s.summary()['events']:
                failures.append('Pending candidate at partial finish')
            break
for confirmation, expected in ((True,'Late start'),(False,'Not attended')):
    s=Session(slot,base,1)
    for i in range(901):
        s.observe(at(i),confirmation and i==900,lambda:(i,b''),lambda x:str(x[0]),checking=i==899)
    assert s.summary()['status']==expected and len(s.m.events)==1
for t in (1349.999999,1350.000001):
    assert test(t,False)['presence_summary']['meets_75']==(t>=1350)
if failures:
    raise SystemExit("FAIL " + ", ".join(failures))
