"""
main.py — sync time over NTP and transmit WWVB. Settings are in config.py;
progress prints to the USB serial console (`mpremote repl`).
"""

import time
import machine
import network

try:
    import config
except ImportError:  # checked in main(), once the LED can show it
    config = None
import ntp
import timecode
import transmitter

RESYNC_MS = 3_600_000  # hourly, to cancel crystal drift
RETRY_MS = 30_000
MAX_DRIFT_US = 500_000  # crystal drift is ~100 ms/hour at worst; more means a clock jump

led = machine.Pin("LED", machine.Pin.OUT)
led_on = None
failed = False
shown = None  # (epoch, second) last printed to the console
line_open = False  # a time code line is partly printed
resume = False     # a log() broke the line; pad the next symbol to its column
DST = {(0, 0): "standard time", (1, 1): "DST", (1, 0): "DST starts today", (0, 1): "DST ends today"}


def log(*args):
    global line_open, resume
    # One print, so a timer tick can't land between the newline and the message.
    msg = ("\n" if line_open else "") + " ".join(str(a) for a in args)
    line_open, resume = False, resume or line_open
    print(msg)


def show(epoch, sec, frame):
    # One symbol per transmitted second; the minute's decoded time after :59.
    global shown, line_open, resume
    shown = (epoch, sec)
    if resume and sec:
        # One column per symbol, plus a space after each marker.
        print(" " * (sec + sum(1 for m in timecode.MARKERS if m < sec)), end="")
    resume = False
    print({200: "0", 500: "1", 800: "M"}[frame[sec]], end="")
    if sec == 59:
        mn, hr, day, year, dst = timecode.decode(frame)
        print("  %02d:%02d UTC, day %d of %d, %s" % (hr, mn, day, year, DST[dst]))
    elif frame[sec] == 800:
        print(" ", end="")
    line_open = sec != 59


def blink(_):
    # Solid: syncing. Lit while the carrier is reduced: transmitting. Fast blink: sync failed.
    global led_on
    pos = transmitter.position()
    if pos:
        epoch, start, frame = pos
        ms = time.ticks_diff(time.ticks_us(), start) // 1000
        on = ms < 0 or (ms < 60_000 and ms % 1000 < frame[ms // 1000])
        if failed and 0 <= ms < 60_000 and not on:
            # Re-sync failed: 50 ms flashes after each blink, 100 ms clear of it.
            in_sec = ms % 1000
            on = in_sec >= frame[ms // 1000] + 100 and in_sec // 50 % 2 == 0
        if 0 <= ms < 60_000 and shown != (epoch, ms // 1000):
            show(epoch, ms // 1000, frame)
    else:
        on = not failed or time.ticks_ms() // 100 % 2 == 0
    if on != led_on:  # the LED is on the Wi-Fi chip, so skip redundant writes
        led.value(on)
        led_on = on


def fmt(epoch_s):
    return "%04d-%02d-%02d %02d:%02d:%02d UTC" % time.gmtime(epoch_s)[:6]


def wifi_connect():
    wlan = network.WLAN(network.STA_IF)
    if wlan.isconnected():
        return
    wlan.active(True)
    wlan.config(pm=network.WLAN.PM_NONE)  # power saving adds NTP jitter
    log("Connecting to", config.WIFI_SSID)
    wlan.connect(config.WIFI_SSID, config.WIFI_PASSWORD)
    for _ in range(30):
        if wlan.isconnected():
            log("Wi-Fi connected:", wlan.ifconfig()[0])
            return
        time.sleep(1)
    raise OSError("Wi-Fi connect timed out")


def sync():
    """Fresh NTP anchor, or None on failure."""
    global failed
    try:
        wifi_connect()
        anchor = ntp.query(config.NTP_SERVER)
    except Exception as e:
        log("NTP sync failed:", e)
        failed = True
        return None
    failed = False
    log("NTP sync:", fmt(ntp.now_us(anchor) // 1_000_000), "(rtt %.1f ms)" % (anchor[2] / 1000))
    return anchor


def start(anchor):
    # Next minute at least 0.2 s away, leaving time to set up the PIO.
    epoch = ((ntp.now_us(anchor) + 200_000) // 60_000_000 + 1) * 60
    transmitter.start(epoch, ntp.ticks_at(anchor, epoch * 1_000_000))
    log("Transmitting WWVB from", fmt(epoch))


def correct_drift(anchor, position):
    # Epoch microseconds, not ticks, so ticks_us() wrapping can't hide a large error.
    epoch, ticks, _ = position
    delta = epoch * 1_000_000 - (anchor[1] + time.ticks_diff(ticks, anchor[0]))
    if abs(delta) > MAX_DRIFT_US:
        log("Clock off by %+.1f s; restarting the transmitter" % (delta / 1_000_000))
        transmitter.stop()
        start(anchor)
        return
    transmitter.adjust(delta)
    log("Drift correction: %+.1f ms" % (delta / 1000))


def step(anchor):
    position = transmitter.position()
    if position:
        correct_drift(anchor, position)
    elif not transmitter.running():
        start(anchor)


def main():
    global failed
    timer = machine.Timer(period=20, callback=blink)
    # SystemExit in main.py soft-reboots into a loop; return to the REPL instead.
    if not config:
        failed = True
        log("config.py is missing; copy example.config.py to config.py")
        return
    if not config.WIFI_SSID:
        failed = True
        log("Set WIFI_SSID and WIFI_PASSWORD in config.py")
        return
    next_sync = time.ticks_ms()
    while True:
        now = time.ticks_ms()
        err = transmitter.take_error()
        if err:
            log("Transmit error:", repr(err))
            failed = True
        if not transmitter.running() and time.ticks_diff(next_sync, now) > RETRY_MS:
            log("Transmitter stopped; re-syncing in %d s" % (RETRY_MS // 1000))
            next_sync = time.ticks_add(now, RETRY_MS)
        if time.ticks_diff(now, next_sync) >= 0:
            try:
                anchor = sync()
                if anchor:
                    step(anchor)
            except Exception as e:  # keep going; Ctrl-C still stops it
                log("Error:", repr(e))
                failed = True
            wait = RESYNC_MS if transmitter.running() and not failed else RETRY_MS
            next_sync = time.ticks_add(time.ticks_ms(), wait)
        time.sleep_ms(1000)


if __name__ == "__main__":
    main()
