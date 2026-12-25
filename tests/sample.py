"""Sztuczny lot: hol 5 min, komin w lewo 5 min z wiatrem z zachodu, przeskok na wschód, powrót i lądowanie."""
import math


def flight(date="010726", pilot="Jan Testowy", reg="SP-0001", start=36000, la=52.0, lo=19.0, turn=-1, tow_dip=False):
    out = ["AXXXTST", f"HFDTE{date}", f"HFPLTPILOTINCHARGE:{pilot}", "HFGTYGLIDERTYPE:SZD-30 Pirat", f"HFGIDGLIDERID:{reg}"]
    x = y = 0.0
    alt, hdg, t = 100.0, 90.0, start

    def rec():
        a, b = la + y / 111195, lo + x / (111195 * math.cos(math.radians(la)))
        dm = lambda v, w: f"{int(v):0{w}d}{round((v % 1) * 60000):05d}"
        h = round(alt)
        out.append(f"B{t // 3600:02d}{t % 3600 // 60:02d}{t % 60:02d}{dm(a, 2)}N{dm(b, 3)}EA{h:05d}{h + 40:05d}")

    def fly(secs, v, climb, rate=0.0, wind=0.0):
        nonlocal x, y, alt, hdg, t
        for _ in range(secs):
            hdg += rate
            x += v * math.sin(math.radians(hdg)) + wind
            y += v * math.cos(math.radians(hdg))
            alt += climb
            t += 1
            rec()

    fly(30, 0, 0)
    fly(150, 32, 2.0)
    if tow_dip:
        fly(20, 32, 0)
    fly(150, 32, 2.0)
    fly(20, 25, -1.0)
    fly(300, 24, 2.0, rate=turn * 15, wind=4.0)
    hdg = 90
    fly(400, 30, -1.0)
    hdg = 270
    fly(int((x - 1500) / 30), 30, -(alt - 130) / ((x - 1500) / 30))
    fly(45, 28, -30 / 45)
    fly(60, 0, 0)
    return ("\r\n".join(out) + "\r\n").encode()


def ground():
    f = flight().decode().splitlines()
    rows = [r for r in f if r[0] == "B"][:200]
    flat = [r[:25] + "00100" + "00140" for r in rows[:30]] + [rows[30][:25] + "0010200142"] * 1
    return "\r\n".join(f[:5] + flat).encode()
