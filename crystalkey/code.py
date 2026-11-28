# Crystal Key.
# Copy this file onto the Pico's CIRCUITPY drive as code.py.
#
# Wiring:
#   LED ring  5V  -> Pico pin 40 (VBUS)
#   LED ring  GND -> Pico pin 38 (GND)
#   LED ring  DI  -> Pico pin 1  (GP0)
#   IR sensor VCC -> Pico pin 36 (3V3 OUT)
#   IR sensor GND -> Pico pin 33 (GND)
#   IR sensor D0  -> Pico pin 4  (GP2)
#
# On start the ring spins a rainbow once (so we know it works), then goes dark.
# Put the crystal in: the ring powers up and plays rainbow shows, a new one
# every SHOW_TIME seconds, and it taps Shift once so a sleeping Mac wakes up.
# Take the crystal out: the ring fades back to dark, and if the lock is on
# (lock.txt on the Pico says "on"), the Mac locks 3 seconds later.

import time, math, random, board, digitalio, neopixel_write, usb_hid

# The Pico also acts as a tiny USB keyboard. Putting the crystal in
# taps Shift (which does nothing on its own), and that wakes the Mac.
kbd = None
for d in usb_hid.devices:
    if d.usage_page == 0x01 and d.usage == 0x06:
        kbd = d


def wake_mac():
    if kbd is None:
        print("no keyboard device, can't wake the Mac")
        return
    try:
        kbd.send_report(bytes([0x02, 0, 0, 0, 0, 0, 0, 0]))   # Shift down
        time.sleep(0.05)
        kbd.send_report(bytes(8))                            # all keys up
        print("tapped Shift to wake the Mac")
    except Exception as e:
        print("wake failed:", e)


def lock_mac():
    if kbd is None:
        return
    try:
        kbd.send_report(bytes([0x09, 0, 0x14, 0, 0, 0, 0, 0]))  # Ctrl + Cmd + Q = Lock Screen
        time.sleep(0.05)
        kbd.send_report(bytes(8))
        print("locked the Mac")
    except Exception as e:
        print("lock failed:", e)


# The lock switch is a file on the Pico's drive, lock.txt: "on" or "off".
# The "Crystal Lock" app on the Mac's Desktop flips it. Changing the file
# restarts this program, so it only needs reading once here.
def lock_switch():
    try:
        with open("/lock.txt") as f:
            return f.read().strip().lower() == "on"
    except OSError:
        return False      # no file = lock off

LOCK = lock_switch()

HOLD = 0.3         # crystal must sit this long (seconds) before it counts
LET_GO = 1.5       # and be gone this long before it counts as taken out
LOCK_AFTER = 3.0   # and gone this long before the Mac locks (if the lock is on)
SHOW_TIME = 20     # seconds per light show while the crystal is in

N = 16             # LEDs on the ring
MAX = 0.30         # top brightness (keeps USB power use low)

pix = digitalio.DigitalInOut(board.GP0)
pix.direction = digitalio.Direction.OUTPUT
ir = digitalio.DigitalInOut(board.GP2)
ir.direction = digitalio.Direction.INPUT
ir.pull = digitalio.Pull.UP
led = digitalio.DigitalInOut(board.LED)
led.direction = digitalio.Direction.OUTPUT


def show(colors, level=1.0):
    buf = bytearray()
    m = MAX * level
    for r, g, b in colors:
        buf += bytes((int(g * m), int(r * m), int(b * m)))  # ring wants G,R,B
    neopixel_write.neopixel_write(pix, buf)


def wheel(p):
    """Rainbow colour for p = 0..255 (red -> green -> blue -> red)."""
    p = int(p) % 256
    if p < 85:
        return (255 - p * 3, p * 3, 0)
    if p < 170:
        p -= 85
        return (0, 255 - p * 3, p * 3)
    p -= 170
    return (p * 3, 0, 255 - p * 3)


def dim(c, f):
    return (int(c[0] * f), int(c[1] * f), int(c[2] * f))


def crystal_here():
    return not ir.value    # the module's output goes LOW when it sees something


# ---- The light shows. Each one gets the time t (seconds) and returns 16 colours.

def rainbow_spin(t):
    return [wheel(i * 256 / N + t * 60) for i in range(N)]


def rainbow_breathe(t):
    c = wheel(t * 15)                                       # whole ring, one slow-changing colour
    b = 0.35 + 0.65 * (0.5 - 0.5 * math.cos(t * 2 * math.pi / 4))
    return [dim(c, b)] * N


def comet(t):
    head = (t * 10) % N                                     # a rainbow comet with a fading tail
    out = []
    for i in range(N):
        back = (head - i) % N
        f = max(0.0, 1 - back / 7)
        out.append(dim(wheel(t * 40 + back * 12), f * f))
    return out


sparks = [0.0] * N
spark_col = [(0, 0, 0)] * N


def twinkle(t):
    if random.random() < 0.25:                              # rainbow sparkles popping on and off
        i = random.randrange(N)
        sparks[i] = 1.0
        spark_col[i] = wheel(random.randrange(256))
    out = []
    for i in range(N):
        sparks[i] *= 0.93
        out.append(dim(spark_col[i], sparks[i]))
    return out


def aurora(t):
    out = []                                                # two waves of colour flowing round
    for i in range(N):
        a = 0.5 + 0.5 * math.sin(t * 1.3 + i * 0.6)
        b = 0.5 + 0.5 * math.sin(-t * 0.9 + i * 0.4 + 2)
        c1 = wheel(t * 8)
        c2 = wheel(t * 8 + 110)
        out.append(tuple(min(255, int(c1[k] * a + c2[k] * b)) for k in range(3)))
    return out


SHOWS = [rainbow_spin, rainbow_breathe, twinkle, aurora]   # comet is still above, but the user didn't like it


def power_up():
    """A white flash that spins up around the ring, like the crystal switching on."""
    for k in range(N):
        show([(255, 255, 255) if i <= k else (0, 0, 0) for i in range(N)])
        time.sleep(0.02)
    for s in range(10, -1, -1):
        show([(255, 255, 255)] * N, s / 10)
        time.sleep(0.02)


# 1. Hello rainbow, then dark
for step in range(0, 256 * 2, 4):
    show([wheel(i * 256 // N + step) for i in range(N)])
    time.sleep(0.01)
show([(0, 0, 0)] * N)
print("crystal key: ring works, waiting for the crystal")
print("crystal lock:", "ON" if LOCK else "OFF")

# 2. Wait in the dark, play shows while the crystal is in.
# The sensor is only just in range inside the camera, so it can flicker
# for a moment. "seated" only turns off after the crystal has been gone
# for LET_GO seconds, so a flicker doesn't count as taking it out.
level = 0.0          # 0 = dark, 1 = full brightness
seated = False
lock_pending = False # crystal just came out and the lock is on: lock soon
seen_at = None      # when the sensor started seeing it this time
gone_at = None       # when the sensor last stopped seeing it
show_no = -1         # which show is playing (moves on each time)
show_start = time.monotonic()
while True:
    now = time.monotonic()
    here = crystal_here()
    led.value = here
    if here:
        gone_at = None
        lock_pending = False
        if seen_at is None:
            seen_at = now
        if not seated and now - seen_at >= HOLD:
            seated = True
            print("crystal IN")
            power_up()
            wake_mac()
            level = 0.0
            show_no = (show_no + 1) % len(SHOWS)
            show_start = time.monotonic()
            print("show:", SHOWS[show_no].__name__)
    else:
        seen_at = None
        if gone_at is None:
            gone_at = now
        if seated and now - gone_at >= LET_GO:
            seated = False
            lock_pending = LOCK
            print("crystal OUT")
        if lock_pending and now - gone_at >= LOCK_AFTER:
            lock_pending = False
            lock_mac()

    if seated and now - show_start >= SHOW_TIME:
        show_no = (show_no + 1) % len(SHOWS)
        show_start = now
        print("show:", SHOWS[show_no].__name__)

    level += 0.05 if seated else -0.03
    level = max(0.0, min(1.0, level))
    if level > 0:
        show(SHOWS[show_no](now - show_start), level)
    else:
        show([(0, 0, 0)] * N)
    time.sleep(0.02)
