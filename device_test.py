"""
device_test.py — try the drift correction and crash recovery on a Pico
without editing main.py or transmitter.py. Settings are overridden in
memory only, so a reset puts the Pico back to normal.

Copy the normal files first, set MODE below, then run this from your
computer (it isn't copied to the Pico):

  uvx mpremote cp main.py transmitter.py timecode.py ntp.py config.py :
  uvx mpremote run device_test.py

Ctrl-C stops it; `uvx mpremote reset` goes back to normal operation.
"""

import main
import timecode

# "drift":   re-sync every 2 minutes; expect "Drift correction: ..." lines
# "restart": treat every correction as too large; expect "Clock off by
#            ... restarting the transmitter", then a restart at the next minute
# "crash":   crash the transmitter once at the start of its second minute;
#            expect "Transmit error", "Transmitter stopped; re-syncing", then
#            a restart
# "nosync":  after the first sync, fail the next two NTP re-syncs; expect
#            "NTP sync failed" at about 2:00 and 2:30, the LED flickering
#            between time code blinks, then a normal sync at about 3:00
MODE = "drift"

if MODE in ("drift", "restart", "nosync"):
    main.RESYNC_MS = 120_000
if MODE == "restart":
    main.MAX_DRIFT_US = 1
if MODE == "crash":
    _frame, _calls = timecode.frame, [0]

    def frame(epoch_s):
        _calls[0] += 1
        if _calls[0] == 2:
            raise ValueError("test crash")
        return _frame(epoch_s)

    timecode.frame = frame  # transmitter.py calls timecode.frame each minute
elif MODE == "nosync":
    _query, _syncs = main.ntp.query, [0]

    def query(host):
        _syncs[0] += 1
        if _syncs[0] in (2, 3):
            raise OSError("test sync failure")
        return _query(host)

    main.ntp.query = query
elif MODE not in ("drift", "restart"):
    raise SystemExit("Unknown MODE: %r" % MODE)

print("device_test: mode", MODE)
main.main()
