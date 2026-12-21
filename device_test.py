"""Try drift correction and crash recovery on a Pico; see README.md's Testing section."""

import main
import timecode

# drift:   re-sync every 2 min; expect small "Drift correction" lines.
# restart: every correction counts as too large; expect a restart at the next minute.
# crash:   crash the transmitter once; expect "Transmit error", then a restart.
# nosync:  fail the 2nd and 3rd NTP syncs; expect the LED to flicker until a sync works.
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

    timecode.frame = frame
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
