#!/usr/bin/env python3
"""Runs the functions touched by the patch again in uCsim (s51) and compares with emu51."""
import re, shutil, subprocess, sys, tempfile, pathlib, concurrent.futures as cf
import test_patch as T
from emu51 import CPU
S51 = shutil.which("s51") or sys.exit("s51 not found (package sdcc-ucsim)")
def ihex(img):
    o = []
    for a in range(0, 0x4000, 16):
        r = bytes([16, a >> 8, a & 255, 0]) + img[a:a + 16]; o.append(":" + (r + bytes([-sum(r) & 255])).hex().upper())
    return "\n".join(o + [":00000001FF", ""])
def record(img, scenario):
    """Snapshots the state before and after every top-level call."""
    calls = []; orig = CPU.call
    def call(s, addr, limit=200000, **r):
        s0 = (dict(s.x), bytes(s.iram), bytes(s.sfr)); xw, s.xw = s.xw, None   # no peripherals: pure comparison
        x, i, f = dict(s.x), bytearray(s.iram), bytearray(s.sfr)
        try: orig(s, addr, limit, **r); calls.append((addr, dict(r, _img=bytes(s.code)), s0, (dict(s.x), bytes(s.iram), s.dptr)))
        except Exception: pass
        s.x, s.iram, s.sfr = x, i, f; s.xr = lambda a: T.CFG(img, a) if 0x4600 <= a < 0x4800 else s.x.get(a, 0)
        s.xw = xw; return orig(s, addr, limit, **r)
    CPU.call = call
    try: scenario()
    finally: CPU.call = orig
    return calls
def ucsim(job):
    img, (addr, regs, (x, iram, sfr), (x1, i1, dptr)) = job
    x = dict(x); x.update({0x4600 + k: T.CFG(img, 0x4600 + k) for k in range(0x200)})
    iram = bytearray(iram); sp = sfr[0x81]; iram[sp + 1], iram[sp + 2] = 0xF0, 0xFF
    for k, v in regs.items(): iram[(sfr[0xD0] & 0x18) + int(k[1])] = v
    pages = [r for r in ((0x4000, 0x4400), (0x4600, 0x4680), (0x5000, 0x5080), (0x6000, 0x6080), (0x7000, 0x7080), (0xA000, 0xA080))]
    c = [f'set memory xram {a:#x} ' + " ".join(hex(x.get(a + k, 0)) for k in range(16)) for lo, hi in pages for a in range(lo, hi, 16)]
    c += [f'set memory iram {a:#x} ' + " ".join(hex(v) for v in iram[a:a + 16]) for a in range(0, 256, 16)]
    c += [f'set memory sfr {a:#x} {v:#x}' for a, v in ((0x81, sp + 2), (0xD0, sfr[0xD0] & 0x7F), (0xE0, sfr[0xE0]), (0xF0, sfr[0xF0]), (0x82, sfr[0x82]), (0x83, sfr[0x83]), (0xA8, 0), (0x88, 0))]
    c += ["break 0xfff0", f"pc {addr:#x}", "run"] + [f"dump xram {lo:#x} {hi - 1:#x} 16" for lo, hi in pages] + ["dump iram 0 0x7f 16", "dump sfr 0x81 0x83 16", "quit"]
    with tempfile.TemporaryDirectory() as d:
        (pathlib.Path(d) / "a.ihx").write_text(ihex(img))
        r = subprocess.run([S51, "-t", "51", "a.ihx"], cwd=d, input="\n".join(c) + "\n", text=True, capture_output=True, timeout=50).stdout
    got = {}
    for m in re.finditer(r"^0x([0-9a-f]{2,4}) +((?:[0-9a-f]{2} ){16})", r[r.rindex("Stop at 0x00fff0"):] if "Stop at 0x00fff0" in r else "", re.M):
        for k, v in enumerate(m[2].split()): got[len(m[1]), int(m[1], 16) + k] = int(v, 16)
    want = sum(hi - lo for lo, hi in pages) + 0x80
    if len(got) != want: return f"{addr:04X}: uCsim output not parsed ({len(got)}/{want})\n{r[-600:]}"
    w = max(k[0] for k in got); bad = []
    for lo, hi in pages:
        for a in range(lo, hi):
            v = got.get((w, a)); e = x1.get(a, 0) if not 0x4600 <= a < 0x4800 else T.CFG(img, a)
            if v != e: bad.append(f"{a:04X}:{v}!={e}")
    for a in range(0x80):      # below the stack: variables and registers
        v = [got[k] for k in got if k[1] == a and k[0] < w]
        if a <= sp and v and i1[a] not in v: bad.append(f"iram{a:02X}:{v}!={i1[a]}")
    return bad and f"{addr:04X}{regs}: {bad[:6]}"
def pick(calls):
    """The 145B wait loop runs thousands of times: keep one in 97."""
    k = 0; out = []
    for c in calls:
        if c[0] == 0x145B:
            k += 1
            if k % 97: continue
        out.append(c)
    return out
if __name__ == "__main__":
    bad = 0
    for name in ("full_sequence", "sink_attach"):
        calls = pick(record(T.NEW, T.TESTS[name])); jobs = []
        for addr, r, a, b in calls:
            r = dict(r); code = r.pop("_img")[:0x4000]
            base = T.NEW if code[0x0F73:0x0F76] == T.NEW[0x0F73:0x0F76] else T.STOCK
            jobs.append((base is T.NEW, (code + base[0x4000:], (addr, r, a, b))))
        with cf.ThreadPoolExecutor(6) as ex: res = list(ex.map(ucsim, [j for _, j in jobs]))
        n = sum(k for k, _ in jobs); d = [r for r in res if r]; bad += len(d)
        print(f"{name}: {len(jobs)} calls compared ({len(jobs) - n} stock, {n} patch), {len(d)} different"); print("\n".join(map(str, d[:4])), end="")
    sys.exit(bool(bad))
