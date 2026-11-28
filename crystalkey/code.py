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
# On start the ring spins a rainbow once (so we know it works).
# Then it breathes dim purple while it waits, and glows up
# when the IR sensor sees something (the crystal), and taps Shift
# once so a sleeping Mac wakes up.

import time, math, board, digitalio, neopixel_write, usb_hid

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

HOLD = 0.3         # crystal must sit this long (seconds) before it counts
LET_GO = 1.5       # and be gone this long before it counts as taken out

N = 16             # LEDs on the ring
MAX = 0.30         # top brightness (keeps USB power use low)

pix = digitalio.DigitalInOut(board.GP0)
pix.direction = digitalio.Direction.OUTPUT
ir = digitalio.DigitalInOut(board.GP2)
ir.direction = digitalio.Direction.INPUT
ir.pull = digitalio.Pull.UP
led = digitalio.DigitalInOut(board.LED)
led.direction = digitalio.Direction.OUTPUT


def show(colors):
    buf = bytearray()
    for r, g, b in colors:
        buf += bytes((int(g * MAX), int(r * MAX), int(b * MAX)))  # ring wants G,R,B
    neopixel_write.neopixel_write(pix, buf)


def wheel(p):
    p %= 256
    if p < 85:
        return (255 - p * 3, p * 3, 0)
    if p < 170:
        p -= 85
        return (0, 255 - p * 3, p * 3)
    p -= 170
    return (p * 3, 0, 255 - p * 3)


def crystal_here():
    return not ir.value    # the module's output goes LOW when it sees something


# 1. Hello rainbow
for step in range(0, 256 * 2, 4):
    show([wheel(i * 256 // N + step) for i in range(N)])
    time.sleep(0.01)
print("crystal key: ring works, waiting for the crystal")

# 2. Wait / glow
# The sensor is only just in range inside the camera, so it can flicker
# for a moment. "seated" only turns off after the crystal has been gone
# for LET_GO seconds, so a flicker doesn't count as taking it out.
glow = 0.0           # 0 = idle, 1 = full crystal glow
seated = False
seen_at = None       # when the sensor started seeing it this time
gone_at = None       # when the sensor last stopped seeing it
t0 = time.monotonic()
while True:
    now = time.monotonic()
    here = crystal_here()
    led.value = here
    if here:
        gone_at = None
        if seen_at is None:
            seen_at = now
        if not seated and now - seen_at >= HOLD:
            seated = True
            print("crystal IN")
            wake_mac()
    else:
        seen_at = None
        if gone_at is None:
            gone_at = now
        if seated and now - gone_at >= LET_GO:
            seated = False
            print("crystal OUT")
    glow += (0.04 if (here or seated) else -0.03)
    glow = max(0.0, min(1.0, glow))

    t = time.monotonic() - t0
    breathe = 0.5 - 0.5 * math.cos(t * 2 * math.pi / 5)    # slow 5 s breath
    idle = (int(40 * breathe) + 4, 0, int(70 * breathe) + 8)  # dim purple
    lit = (255, 200, 230)                                    # soft crystal white-pink
    sparkle = int(t * 6) % N
    colors = []
    for i in range(N):
        c = tuple(int(idle[k] * (1 - glow) + lit[k] * glow) for k in range(3))
        if glow > 0.9 and i == sparkle:
            c = (255, 255, 255)
        colors.append(c)
    show(colors)
    time.sleep(0.02)
