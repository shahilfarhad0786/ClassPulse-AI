from datetime import datetime, timedelta, UTC
from backend.classroom_worker import Session, ScheduledClass

base = datetime(2026, 1, 1, tzinfo=UTC)
def at(i):
    return base + timedelta(seconds=i)

def run(signal, skip=(), gap=1):
    s = Session(ScheduledClass("Lab", "P", "Demo", base, at(1800)), base, gap)
    for i in range(1800):
        if i not in skip:
            s.observe(at(i), signal(i), lambda: (i, b""), lambda x: str(x[0]))
    s.finish(at(1800))
    s.finish(at(1800))
    return s.summary(True)

for t in (1499, 1500, 1501):
    result = run(lambda i: i < t)
    assert result["end_assessment"]["status"] == ("Ended early" if t < 1500 else "Ended on time"), t
    assert len(result["events"]) == int(t < 1500)
for t in (0, 100, 899, 900):
    r = run(lambda i: None if i == t else False, gap=3)
    assert r["status"] == "No data" and not r["events"], t
    assert r["presence_summary"]["meets_75"] is None
r = run(lambda i: i >= 901, skip=[99])
assert r["status"] == "No data" and not r["events"]
r = run(lambda i: None if i == 108 else i < 100, gap=3)
assert not r["events"] and r["presence_summary"]["missing_seconds"] == 1
r = run(lambda i: None if i == 112 else i < 100 or i >= 120)
assert r["events"][0]["return_time"] == at(120).isoformat()
assert r["end_assessment"]["status"] == "Ended early"
r = run(lambda i: i >= 901, skip=[0], gap=3)
assert r["status"] == "No data" and not r["events"]
r = run(lambda i: i >= 301)
assert r["presence_summary"]["undetected_seconds"] == 301
s=Session(ScheduledClass("Lab","P","Demo",base,at(1800)),base,1)
for i in range(60):
    s.observe(at(i),i<20,lambda:(i,b""),lambda x:str(x[0]),checking=i==30)
assert not s.summary()["events"]
s=Session(ScheduledClass("Lab","P","Demo",base,at(1800)),base,1)
for i in range(901):
    s.observe(at(i),False,lambda:(i,b""),lambda x:str(x[0]),checking=i==900)
assert s.summary()["status"]=="No data" and not s.summary()["events"]
s=Session(ScheduledClass("Lab","P","Demo",base,at(1800)),base,3)
for i in range(0,902,2):
    if i==900:
        s.observe(at(899),False,lambda:(899,b""),lambda x:str(x[0]),checking=True)
        continue
    s.observe(at(i),False,lambda:(i,b""),lambda x:str(x[0]))
s.observe(at(901),False,lambda:(901,b""),lambda x:str(x[0]))
assert s.summary()["status"]=="No data" and not s.summary()["events"]
s.finish(at(902))
s.finish(at(902))
assert s.covered==902
print("PASS exact end, missing start, one-tick outage, unknown cutoff, retained return")
