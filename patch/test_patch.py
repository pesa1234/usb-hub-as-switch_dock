#!/usr/bin/env python3
"""Offline tests of the patch: USB-PD messages simulated at register level.
Real firmware path: boot -> interrupt 340C -> receive -> timer 04F8 -> transmit.
Limit: the hardware is a simple model, it does not replace testing on a console.
Usage: test_patch.py            all tests, in parallel
       test_patch.py NAME ...   only the given ones"""
import concurrent.futures as cf, functools, os, pathlib, random, struct, sys, time, traceback
from emu51 import CPU
H = pathlib.Path(__file__).resolve().parent
STOCK = (H.parent / "cm418-stock-1.bin").read_bytes()
NEW = (H / "out" / "cm418-sw2.img").read_bytes()
READY = 0x26                    # hub is source, contract active
CFG = lambda img, a: img[a - 0x400] if a - 0x400 < len(img) else 0   # XDATA 46xx = configuration

def hx(o): return [[hex(t), [hex(v) for v in d]] for t, d in o]
def eq(a, b, m=""):
    if a != b: raise AssertionError(f"{m}\n  got      {a}\n  expected {b}")

@functools.lru_cache(None)
def booted(img):
    c = CPU(img); c.xr = lambda a: CFG(img, a) if 0x4600 <= a < 0x4800 else c.x.get(a, 0)
    while c.pc != 0x3DF2:       # start of the main loop
        c.step()
        if c.steps > 3_000_000: raise AssertionError("boot did not complete")
    return dict(c.x), bytes(c.iram), bytes(c.sfr)

class Hub:
    def __init__(s, img, pd2=False, ready=True):
        x, i, f = booted(img); s.c = c = CPU(img)
        c.x, c.iram, c.sfr = dict(x), bytearray(i), bytearray(f)
        c.xr = lambda a: CFG(img, a) if 0x4600 <= a < 0x4800 else c.x.get(a, 0)
        c.xw = s.hook; s.ev = {}; s.tx = []; s.msgid = 0; s.base = 0x5000
        s.st(0xD7, 1); s.st(0xDE, READY); s.st(0xE5, (4 if ready else 0) | (8 if pd2 else 0)); s.st(0xF2, 4)
        c.x[0x4310] = 0x34      # charger port: ready
    def st(s, off, v=None):
        if v is None: return s.c.x.get(0x4200 + off, 0)
        s.c.x[0x4200 + off] = v
    def hook(s, a, v):
        x = s.c.x
        if a in (0x5010, 0x5011): s.ev[a] = x[a] = s.ev.get(a, 0) & ~v
        elif a == 0x5050 and v & 0x0F: s.tx.append((0xFF, ()))   # hard reset
        elif a == 0x5050:       # transmit command
            n = x.get(0x5053, 0) >> 4 & 7; eq(x.get(0x5051), 2 + 4 * n, "length")
            s.tx.append((x[0x5052] & 0x1F, struct.unpack("<%dI" % n, bytes(x.get(0x5054 + i, 0) for i in range(4 * n)))))
    def irq(s, bits):
        s.ev = {0x5010: bits}; s.c.x[0x5010] = bits; s.c.call(0x340C, R7=0)
    def rx(s, mtype, objs):
        s.msgid = (s.msgid + 1) & 7
        h = mtype | 0x80 | len(objs) << 12 | s.msgid << 9
        for i, b in enumerate(struct.pack("<H%dI" % len(objs), h, *objs)): s.c.x[0x5032 + i] = b
        s.irq(4)
    def exchange(s, objs, mtype=0x0F, done=True):
        s.tx = []; s.rx(mtype, objs)
        if not s.tx: s.c.call(0x04F8, R7=0)
        r = s.tx[:]
        if done:
            for _ in r: s.irq(0x40)
        return r
    def charger(s, pdos):
        s.c.x[0x4121] = len(pdos)
        for i, b in enumerate(struct.pack("<%dI" % len(pdos), *pdos)): s.c.x[0x4122 + i] = b
    def source_caps(s):
        s.tx = []; s.c.iram[0x3A] = 0x23; s.c.call(0x310E, R7=0, R5=1, R3=0); eq([t for t, _ in s.tx], [1]); return s.tx[0][1]
    def nintendo(s): s.st(0xF2, s.st(0xF2) | 2); return s

pdo = lambda v, a: round(v * 20) << 10 | round(a * 100)
rdo = lambda pos, a: pos << 28 | round(a * 100) << 10 | round(a * 100)
show = lambda l: [f"{(p >> 10 & 1023) / 20:g}V@{(p & 1023) / 100:g}A" for p in l]
CHARGER = [pdo(5, 3), pdo(9, 3), pdo(15, 3), pdo(20, 3.25)]
svdm = lambda svid, cmd, pos=0: svid << 16 | 0xA000 | pos << 8 | cmd
ACK = 0x40
IDENT = (0x5460057E, 0, 0x20620000, 0x65000031, 0)

def dialogue(h):
    def ack(req, *data, extra=()):
        eq(hx(h.exchange([req, *extra])), hx([(0x0F, (req | ACK,) + data)]), hex(req)); eq(h.st(0xDE), READY)
    ack(svdm(0xFF00, 1), *IDENT); ack(svdm(0xFF00, 2), 0xFF01057E, 0)
    ack(svdm(0x057E, 3), 0); ack(svdm(0xFF01, 3), 0x000C0C05)
    ack(svdm(0x057E, 4, 1)); ack(svdm(0xFF01, 4, 1))
    r = h.exchange([svdm(0xFF01, 0x10, 1), 1]); eq(r[0][1][0], svdm(0xFF01, 0x10, 1) | ACK, "DP Status")
    ack(svdm(0xFF01, 0x11, 1), extra=(0x806,))
    rec = lambda t: (0x330107DA, 0x06016D00 | t) * 2
    for q, a in (((0x20,), (0,)), ((1,), (0x03010503,)), ((2,), (0x0003006E,)), ((6,), rec(0x68)), ((4,), rec(0x61)),
                 ((0x29, 1, 2, 3), ()), ((0x44, 9), ()), ((0x41, 9), ()), ((0x49, 9), ()), ((0x23, 9), ()),
                 ((0x131, 9), ()), ((0x51, 0), ()), ((0x20,), (0,))):
        eq(hx(h.exchange((0x057E0001,) + q)), hx([(0x0F, (0x057E0041, q[0]) + a)]), hex(q[0])); eq(h.st(0xDE), READY)

def t_full_sequence():
    """15V/3A charger -> offer -> 15V/2.8A request -> detection -> official dock trace."""
    out = []
    for img in (STOCK, NEW):
        h = Hub(img, ready=False); h.charger(CHARGER); caps = h.source_caps(); h.irq(0x40)
        amps = (caps[2] & 1023) / 100
        h.tx = []; h.rx(2, [rdo(3, amps)]); eq([t for t, _ in h.tx], [3], "Accept")
        out.append((show(caps), bool(h.st(0xF2) & 2))); h.st(0xDE, READY); h.st(0xE5, 4)
        if img is NEW: dialogue(h); eq(h.c.maxsp < 0xE0, True, "stack"); sp = h.c.maxsp
        else: eq(h.exchange([svdm(0xFF00, 1)])[0][1][1] & 0xFFFF, 0x1D5C, "stock: generic identity")
    eq([o[1] for o in out], [False, True]); eq(out[1][0][2], "15V@2.8A"); eq(out[0][0][:2] + out[0][0][3:], out[1][0][:2] + out[1][0][3:])
    return f"stock {out[0]}; patch {out[1]}; stack max {sp:#x}"

def t_other_requests():
    for a in (0.5, 1, 2, 2.6, 2.79):
        h = Hub(NEW, ready=False); h.charger(CHARGER); h.source_caps(); h.irq(0x40); h.tx = []; h.rx(2, [rdo(3, a)])
        eq([t for t, _ in h.tx], [3]); eq(h.st(0xF2) & 2, 0, str(a))
    h = Hub(NEW, ready=False); h.charger(CHARGER); h.source_caps(); h.irq(0x40); h.tx = []; h.rx(2, [rdo(4, 2.8)]); eq(h.st(0xF2) & 2, 0, "20V")

def t_chargers():
    r = {}
    for name, l in {"15V/3A": CHARGER, "15V/2A": [pdo(5, 3), pdo(9, 3), pdo(15, 2)], "9V only": [pdo(5, 3), pdo(9, 2)], "15V/5A": [pdo(5, 3), pdo(15, 5)]}.items():
        c = []
        for img in (STOCK, NEW): h = Hub(img, ready=False); h.charger(l); c.append(show(h.source_caps()))
        r[name] = c[1]; eq([x for x in c[0] if x != "15V@2.6A"], [x for x in c[1] if x != "15V@2.8A"], name)
    return r

def t_unknown_commands():
    known = {0x20: 2, 1: 2, 2: 2, 4: 2, 6: 2, 0x29: 5, 0x44: 3, 0x41: 3, 0x49: 3, 0x23: 3, 0x51: 3, 0x131: 3}
    rnd = random.Random(1); h = Hub(NEW).nintendo(); h.exchange([svdm(0xFF00, 1)])
    for c, n in [(c, n) for c in range(0x200) for n in (2, 3, 5)] + [(rnd.getrandbits(32), 2) for _ in range(300)]:
        r = h.exchange([0x057E0001, c] + [0] * (n - 2))
        if known.get(c) == n: eq(r[0][1][:2], (0x057E0041, c))
        else: eq(r, [(0x10, ())], f"{c:x}/{n}")
        eq(h.st(0xDE), READY)
    for k in range(32): eq(h.exchange([0x057E0001, 0x51, 1 << k]), [(0x10, ())])

def t_other_hosts(seed):
    """Non-Nintendo hosts: same replies and same final memory as stock."""
    rnd = random.Random(seed); acks = 0
    for run in range(25):
        a, b = Hub(STOCK, pd2=run & 1), Hub(NEW, pd2=run & 1)
        for _ in range(25):
            sv = rnd.choice([0xFF00, 0xFF01, 0xFF01, 0x057E, 0x05AC, 0x8087, 0xFF7E, 0x0500, rnd.getrandbits(16)])
            o = [svdm(sv, rnd.choice([1, 2, 3, 4, 5, 6, 0x10, 0x11, 0x12]), rnd.randrange(3))] if rnd.random() < .8 else [sv << 16 | rnd.getrandbits(15)]
            o += [rnd.choice([0x806, 0x406, rnd.getrandbits(32)]) for _ in range(rnd.randrange(3))]
            for h in (a, b): h.st(0xDE, READY); h.c.x[0x4169] = 0; h.st(0xE4, 0)     # start again from "ready" even after a reset
            ra = a.exchange(o); eq(ra, b.exchange(o), str([hex(v) for v in o])); acks += sum(1 for t, d in ra if d and d[0] & 0xC0 == ACK)
        eq([hex(k) for k in set(a.c.x) | set(b.c.x) if a.c.x.get(k, 0) != b.c.x.get(k, 0)], [])
    eq(acks > 50, True, "test not meaningful"); return f"{acks} ACKs compared"

class HubSink(Hub):
    """Charger already present, but the console wins the source role: the hub starts as sink."""
    def __init__(s, img, charger=True, reply=3):
        super().__init__(img[:0x3908] + b"\x22" + img[0x3909:], ready=False)     # no software delays: time does not advance here
        s.charger(CHARGER); x = s.c.x; s.log = []; s.reply = reply
        s.st(0xD7, 0); s.st(0xD8, 0); s.st(0xDE, 0x30); x[0x4310] = 0x34 if charger else 0; x[0x501E] = 4; x[0x7009] = 1; x[0x700A] = 0x2C
        for a in (0x5028, 0x5628): x[a] = 0x10          # VBUS discharged
        s.c.call(0x294A, R7=0); s.rx(1, [pdo(5, 3) | 1 << 29]); s.irq(0x40); s.rx(3, []); s.rx(6, []); s.tx = []; eq(s.st(0xDE), 0x34, "sink contract")
    def tm(s, k):
        b = 0xA000 + k * 2; v = s.c.x.get(b + 6, 0) << 8 | s.c.x.get(b + 5, 0); return v & 0x7FF if v & 0x800 else None
    def fire(s):                # the nearest timer of port 0 expires
        l = [(s.tm(k), k) for k in (0, 2) if s.tm(k) is not None]
        if not l: return False
        k = min(l)[1]; s.c.x[0xA006 + k * 2] = 0; s.c.call({0: 0x04F8, 2: 0x0DD8}[k], R7=0); return True
    def exchange(s, objs, mtype=0x0F):
        s.tx = []; s.rx(mtype, objs); r = s.tx[:]
        if not r and s.tm(0) is not None: s.fire(); r = s.tx[:]
        for _ in r: s.irq(0x40)
        s.tx = []; return r
    def run(s, volts, amps, n=60):
        """The console answers on its own: accepts the swaps and requests the given PDO."""
        for _ in range(n):
            if not s.c.x.get(0x4301, 0) | s.c.x.get(0x4302, 0):
                for _ in range(256): s.c.call(0x145B, R7=0)
            s.tx = []
            if not s.fire(): break
            while s.tx:
                t, d = s.tx.pop(0); s.log.append(t)
                if t == 0xFF: s.c.x[0x7010] = s.c.x.get(0x7010, 0); continue
                s.irq(0x40)
                if t in (9, 10, 11):
                    s.rx(s.reply, [])
                    if t == 10 and s.reply == 3: s.rx(6, [])
                elif t == 1 and s.st(0xD7) == 1:
                    i = [k for k, v in enumerate(d) if (v >> 10 & 1023) == volts * 20][0]; s.rx(2, [rdo(i + 1, amps)])
            if s.st(0xDE) == READY and s.tm(0) is None and s.tm(2) is None and not s.c.x.get(0x4302, 0): s.log.append("ready")
            if s.log[-2:] == ["ready"] * 2: break
        return s

def t_sink_attach():
    """The console is source at attach and gets the generic identity: after the swap it must be able to ask again."""
    out = {}
    for name, img, a in (("stock", STOCK, 2.6), ("patch", NEW, 2.8)):
        h = HubSink(img); eq(h.exchange([svdm(0xFF00, 1)])[0][1][1] & 0xFFFF, 0x1D5C); h.run(15, a); eq(h.st(0xDE), READY); eq(h.st(0xD7), 1); out[name] = h.log
    eq(out["stock"].count(0xFF), 0); eq(out["patch"].count(0xFF), 1, "exactly one hard reset")
    k = out["patch"].index(0xFF); eq(10 in out["patch"][:k] and 1 in out["patch"][k:], True); eq(h.st(0xF2) & 0x42, 2); dialogue(h)
    h = HubSink(NEW); h.run(15, 2.8); eq(h.log.count(0xFF), 0, "identity never requested before: no reset"); dialogue(h)
    return {k: [t if t == "ready" else hex(t) for t in v] for k, v in out.items()}

def t_sink_other_hosts(charger, reply):
    """Laptops attached as source (with or without charger, swap accepted or rejected): same as stock."""
    n = 0
    for v, a in ((5, 3), (9, 3), (20, 3), (15, 2)):
                r = []
                for img in (STOCK, NEW):
                    h = HubSink(img, charger, reply); i = h.exchange([svdm(0xFF00, 1)]); h.run(v, a); r.append((i, h.log, {k: x & ~0x40 if k == 0x42F2 else x for k, x in h.c.x.items() if x and k not in range(0x4000, 0x4020)}))
                eq(r[0][:2], r[1][:2]); d = [hex(k) for k in set(r[0][2]) | set(r[1][2]) if r[0][2].get(k) != r[1][2].get(k)]
                eq([k for k in d if not 0x4104 <= int(k, 16) < 0x4180 and not 0x5050 <= int(k, 16) < 0x5080], [], f"{charger} {reply} {v}"); n += 1
    return f"{n} cases"

def t_boot(seed):
    """From reset, random but equal registers: same writes in the same order (boot, billboard, loop)."""
    logs = []
    for img in (STOCK, NEW):
        c = CPU(img); rnd = random.Random(seed)
        def rd(a):
            if 0x4600 <= a < 0x4800: return CFG(img, a)
            if 0x4000 <= a < 0x4600 or seed == 0 or rnd.random() > .2: return c.x.get(a, 0)
            return rnd.getrandbits(8)
        c.xr = rd
        for n in range(120000):
            c.step()
            if n % 997 == 996 and c.sfr[0xA8] & 0x80: c.push(c.pc & 255); c.push(c.pc >> 8); c.pc = 3
        logs.append((c.wlog, c.pc, bytes(c.iram)))
    eq(logs[0] == logs[1], True, "boot differs"); return f"{len(logs[0][0])} identical writes"

def fwupd_write(mem, buf):
    """Replica of fu_fresco_pd_device_write_firmware (fwupd 2.0.20); mem = chip 0x2000-0x67FF.
    Assumes every write succeeds, which is NOT true on the real chip (see analysis/NOTES.md)."""
    rd = lambda a: mem[a]; log = []
    def st(a, v):
        if mem[a] != v: mem[a] = v; log.append((a, v, dict(b=(mem[0x64C5 + k] for k in ())), bytes(mem[0x6420:0x6500])))
    begin = 0x6420; s0, s1 = buf[0x4000], buf[0x4001]
    for i in range(0, 0x400, 3):
        c = [rd(begin + i + j) for j in range(3)]
        if c[:2] == [s0, s1]: begin = 0x6420 + i; break
        if c == [0, 0, 0]: break
    for i in range(begin + 3, begin + 0x400, 3):
        c = [rd(i + j) for j in range(3)]
        if c[0] == 0x74 and c[1] == 6 and c[2] != 0x22: st(i + 2, 0x22)
        elif c[0] == 0x6C and c[1] == 0 and c[2] != 1: st(i + 2, 1)
        elif c[0] == 0 and c[1] == 0 and c[2]: break
    for i in range(0x4000): st(0x2000 + i, buf[i])
    for i in range(6):
        for o in (0, 0x10, 0x20): st(0x6600 + o + i, buf[0x4200 + o + i])
    st(0x6630, buf[0x4230])
    for i in range(0x1E0): st(begin + i, buf[0x4020 + i])
    return begin, log

def t_fwupd_write():
    tomem = lambda img: {**{0x2000 + i: img[i] for i in range(0x4000)}, **{0x6400 + i: (img[0x4000 + i] if i < 0x400 else 0) for i in range(0x900)}}
    class M(dict):
        def __getitem__(s, k): return bytes(s.get(i, 0) for i in range(k.start, k.stop)) if isinstance(k, slice) else s.get(k, 0)
    m = M(tomem(STOCK)); r = []
    for name, want in (("cm418-sw2.fwupd.bin", NEW), ("cm418-stock.fwupd.bin", STOCK)):
        begin, log = fwupd_write(m, (H / "out" / name).read_bytes()); eq(begin, 0x6420)
        eq(m[0x2000:0x6000] + m[0x6400:0x6800] == want, True, name)
        code = [t for a, _, _, t in log if a < 0x6000]
        for t in code:          # while the code is written the CPU stays off across a reboot
            cpu = [t[i + 2] for i in range(0, len(t) - 2, 3) if t[i:i + 2] == b"\x6c\x00"]; eq(cpu, [1, 1], "safe boot")
        r.append(f"{name}: {len(log)} bytes written")
    return r

TESTS = {"full_sequence": t_full_sequence, "other_requests": t_other_requests, "chargers": t_chargers,
         "unknown_commands": t_unknown_commands, "fwupd_write": t_fwupd_write,
         "sink_attach": t_sink_attach, 
         **{f"sink_other_hosts_{'with' if c else 'without'}_charger_{r}": functools.partial(t_sink_other_hosts, c, r) for c in (True, False) for r in (3, 4, 12, 16)},
         **{f"other_hosts_{i}": functools.partial(t_other_hosts, i) for i in range(4)},
         **{f"boot_{i}": functools.partial(t_boot, i) for i in range(6)}}
def run(name):
    t = time.time()
    try: return name, True, TESTS[name](), time.time() - t
    except Exception: return name, False, traceback.format_exc(limit=-3), time.time() - t
if __name__ == "__main__":
    names = sys.argv[1:] or list(TESTS); bad = 0
    with cf.ProcessPoolExecutor(min(6, os.cpu_count() or 1)) as ex:
        for n, ok, info, dt in ex.map(run, names): bad += not ok; print(f"{'ok  ' if ok else 'FAIL'} {n} ({dt:.1f}s) {info or ''}")
    print("all passed" if not bad else f"{bad} FAILED"); sys.exit(bool(bad))
