#!/usr/bin/env python3
"""Tests of write_fl7102.py against a chip model that loses writes like the real
one did with fwupd (busy after each byte, plus a share of random losses)."""
import concurrent.futures as cf, importlib.util, itertools, pathlib, random, sys
sys.dont_write_bytecode = True
R = pathlib.Path(__file__).resolve().parent.parent
sp = importlib.util.spec_from_file_location("w", R / "write_fl7102.py"); W = importlib.util.module_from_spec(sp); sp.loader.exec_module(W)
STOCK = (R / "cm418-stock-1.bin").read_bytes(); NEW = (R / "patch/out/cm418-sw2.img").read_bytes()
USB = 0.0002                                    # duration of one transfer

class FakeChip:
    def __init__(s, img, seed, loss=.26, busy=.001, stop=None, latch=0):
        s.m = {W.addr(i): b for i, b in enumerate(img)}; s.r = {0xA001: 0x15, 0x6C00: 3, 0x6C04: 0, 0xA003: 0}
        s.rnd = random.Random(seed); s.t = 0; s.free = 0; s.loss, s.busy, s.stop, s.lat = loss, busy, stop, latch
        s.n = 0; s.writes = []; s.reset = None; s.ghost = {}; s.running_write = 0
    def op(s):
        s.t += USB; s.n += 1
        if s.stop is not None and s.n > s.stop: raise OSError(19, "unplugged")
    def sleep(s, d): s.t += d
    def rd(s, a):
        s.op()
        if a in s.ghost and s.t < s.ghost[a][1]: return s.ghost[a][0]      # value that only looks stored
        return s.m[a] if a in s.m else s.r.get(a, 0)
    def wr(s, a, v):
        s.writes.append(s.n); s.op()
        if a not in s.m:
            s.r[a] = v
            if a == 0xA003 and v & 8: s.reset = s.image(); raise OSError(5, "Input/output error")
            return
        s.running_write += bool(s.r[0x6C00] & 2)
        if s.t < s.free: return
        if s.rnd.random() < s.loss:
            if s.lat: s.ghost[a] = (v, s.t + s.lat)
            return
        s.m[a] = v; s.free = s.t + s.busy
    def image(s): return bytes(s.m[W.addr(i)] for i in range(len(STOCK)))
def safe(img): return img[0x40CA] == 0x22 and img[0x40CD] == 1
def go(chip, want):
    out = []
    try: W.write_image(chip, want, [STOCK, NEW], out.append); return None, out
    except (W.Abort, OSError) as e: return str(e), out
def mixed(seed):
    r = random.Random(seed); return bytes(a if r.random() < .59 else b for a, b in zip(STOCK, NEW))

def t_fwupd_loses():
    """The model reproduces the failure: without waiting it loses roughly the observed share (59%)."""
    c = FakeChip(STOCK, 1)
    for i in range(0x4000):
        if c.rd(W.addr(i)) != NEW[i]: c.wr(W.addr(i), NEW[i])
    k = sum(a != b for a, b in zip(c.image(), NEW)); assert 200 < k < 360, k; return f"{k} bytes lost out of 479 (real hub: 283)"
REAL = R / "hub-20261231-143955-dopo-1.bin"      # optional local file: the real mixed content left by fwupd
CASES = {"stock-patch": (STOCK, NEW), "patch-stock": (NEW, STOCK), "mixed-stock": (mixed(9), STOCK), "mixed-patch": (mixed(8), NEW), "same": (STOCK, STOCK)}
if REAL.exists(): CASES["real-stock"] = (REAL.read_bytes(), STOCK)
FAULTS = {"typical": {}, "slow": dict(loss=.6, busy=.005), "perfect": dict(loss=0, busy=0), "ghost50": dict(latch=.05), "ghost200": dict(latch=.2)}
def t_write(case, fault):
    start, want = CASES[case]; most = 0
    for seed in range(4):
        c = FakeChip(start, seed, **FAULTS[fault]); e, o = go(c, want); assert e is None, (e, o)
        assert c.reset == want and c.running_write == 0; most = max(most, sum(x.startswith("pass ") for x in o))
    return f"at most {most} of {W.PASSES} passes, simulated time {c.t:.0f} s"
def t_interruptions(case, k):
    """Unplugged before every single write (memory only changes there): half-written
    code only with safe boot; a rerun every 6 points must complete."""
    base, want = CASES[case]; c = FakeChip(base, 5); go(c, want); pts = c.writes[k::4]; mid = again = edge = 0
    for j, p in enumerate(pts):
        c = FakeChip(base, 5, stop=p); e, _ = go(c, want); img = c.image()
        if e is None: assert img == want and p == max(c.writes); continue   # gone at the reset command
        assert "unplugged" in e and c.reset is None
        half = img[:0x4000] not in (base[:0x4000], want[:0x4000]); assert not half or safe(img), p; mid += half
        boot = (img[0x40CA], img[0x40CD]); part = boot not in ((0x22, 1), (0x20, 3)); edge += part
        if j % 6 == 0 or part:          # boot table half done: the code is whole, the rerun must succeed
            d = FakeChip(img, p); e, _ = go(d, want); assert e is None and d.reset == want, (p, e); again += 1
    return f"{len(pts)} points, {mid} mid-code, {edge} mid-boot-table, {again} successful reruns"
def t_refusals():
    odd = bytearray(STOCK); odd[0x100] ^= 1; c = FakeChip(bytes(odd), 1); e, _ = go(c, STOCK); assert "unknown bytes" in e and c.image() == bytes(odd) and c.reset is None
    c = FakeChip(STOCK, 1, loss=1); e, _ = go(c, NEW); assert "does not accept" in e and c.image() == STOCK and c.reset is None
    class StillRunning(FakeChip):
        def wr(s, a, v): super().wr(a, v | 2 if a == 0x6C00 else v)
    c = StillRunning(STOCK, 1); e, _ = go(c, NEW); assert "does not stop" in e and c.image() == STOCK
    class BadByte(FakeChip):
        def wr(s, a, v):
            if a != 0x2751: super().wr(a, v)
    c = BadByte(STOCK, 1); e, _ = go(c, NEW); assert "0x2751" in e and safe(c.image()) and c.reset is None
T = {"model": (t_fwupd_loses,), "refusals": (t_refusals,),
     **{f"write_{c}_{g}": (t_write, c, g) for c, g in itertools.product(CASES, FAULTS)},
     **{f"interruptions_{c}_{k}": (t_interruptions, c, k) for c in CASES if c in ("mixed-stock", "stock-patch", "real-stock") for k in range(4)}}
def run(n): return n, T[n][0](*T[n][1:])
if __name__ == "__main__":
    with cf.ProcessPoolExecutor(12) as ex:
        for n, r in ex.map(run, sys.argv[1:] or T): print("ok  ", n, "-", r or "")
    print("all passed")
