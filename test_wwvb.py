#!/usr/bin/env python3
"""Desktop test: decode every 97th minute of 2026-2028 from timecode.frame()
and check markers, fields, and DST bits against datetime/zoneinfo. 2028 is
a leap year, and the last day of February and of each year is always
checked."""

import calendar
import datetime as dt
import zoneinfo
import timecode

MARKERS = (0, 9, 19, 29, 39, 49, 59)
CHICAGO = zoneinfo.ZoneInfo("America/Chicago")


def decode(ms):
    sym = [{800: "M", 500: 1, 200: 0}[x] for x in ms]
    for s in range(60):
        assert (sym[s] == "M") == (s in MARKERS), "marker at :%02d" % s
    val = lambda fields: sum(w for s, w in fields if sym[s] == 1)
    return (val(timecode.MINUTE), val(timecode.HOUR), val(timecode.DAY_OF_YEAR),
            val(timecode.YEAR), sym[55], sym[57], sym[58])


def dst(t):
    return int(bool(t.astimezone(CHICAGO).dst()))


def check(t):
    frame = timecode.frame(int(t.timestamp()))
    got = decode(frame)
    midnight = t.replace(hour=0, minute=0)
    want = (t.minute, t.hour, t.timetuple().tm_yday, t.year % 100,
            int(calendar.isleap(t.year)), dst(midnight + dt.timedelta(days=1)), dst(midnight))
    assert got == want, (t, got, want)
    assert timecode.decode(frame) == (*want[:3], 2000 + want[3], want[5:]), t


utc = dt.timezone.utc
t = dt.datetime(2026, 1, 1, tzinfo=utc)
n = 0
while t.year < 2029:
    check(t)
    n += 1
    t += dt.timedelta(minutes=97)

for year in (2026, 2027, 2028):
    feb_end = 29 if calendar.isleap(year) else 28
    for t in (dt.datetime(year, 2, feb_end, 12, 34, tzinfo=utc),
              dt.datetime(year, 3, 1, 0, 0, tzinfo=utc),
              dt.datetime(year, 12, 31, 23, 59, tzinfo=utc)):
        check(t)
        n += 1

assert timecode.decode(timecode.frame(int(dt.datetime(2028, 12, 31, tzinfo=utc).timestamp())))[2] == 366

print("OK: %d frames match" % n)
