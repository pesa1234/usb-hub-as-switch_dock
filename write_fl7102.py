#!/usr/bin/env python3
"""Verified firmware writer for the FL7102 (UGREEN CM418). Used by write_hub.sh.

fwupd 2.0.20 writes one byte after another without reading back: on this hub 283
writes out of 479 were lost, probably because the chip was still busy storing the
previous byte. Here every byte is written, waited for, read back and retried
until it matches.

Sequence (same addresses and registers as fwupd's fresco_pd plugin):
  1. stop the internal CPU;
  2. set the safe boot table (CPU off, USB on) and verify it;
  3. write the code, then read the whole memory back several times;
  4. only if everything matches, restore the normal boot table, verify it, reset.
If interrupted before step 4 the safe boot table stays: just run it again.

Usage: write_fl7102.py IMAGE   (0x4400 bytes, same format as the dump)
Exit code: 0 written and reset, 2 nothing written, 3 incomplete.
"""
import ctypes, errno, fcntl, importlib.util, os, signal, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
SAFE = {0x64CA: 0x22, 0x64CD: 0x01}     # safe boot; the normal values come from the image
WAIT, TRIES, PASSES = 0.010, 40, 20


class Abort(Exception):
    pass


def addr(i):
    """file offset -> chip address"""
    return 0x2000 + i if i < 0x4000 else 0x6400 + i - 0x4000


class Chip:
    def __init__(self, node, dump):
        self.fd, self.d = os.open(node, os.O_RDWR), dump

    def rd(self, a):
        return self.d.read_byte(self.fd, a)

    def wr(self, a, v):
        buf = (ctypes.c_uint8 * 1)(v)
        c = self.d.Ctrl(0x40, 0x41, 0, a, 1, 5000, ctypes.addressof(buf))
        if fcntl.ioctl(self.fd, self.d.USBDEVFS_CONTROL, c) != 1:
            raise OSError(errno.EIO, "short write at 0x%04x" % a)

    sleep = staticmethod(time.sleep)


def put(chip, a, v, stat):
    """Write one byte and keep trying until it reads back correctly twice."""
    for n in range(TRIES):
        chip.sleep(WAIT)
        if chip.rd(a) == v:
            chip.sleep(WAIT / 5)
            if chip.rd(a) == v:
                return
            continue
        chip.wr(a, v)
        stat[0] += 1
        stat[1] += n > 0
        chip.sleep(WAIT * min(n, 5))
    raise Abort("byte 0x%04x does not accept the value 0x%02x" % (a, v))


def put_all(chip, values, stat):
    """Write a few critical bytes and check them again after a long pause."""
    for _ in range(PASSES):
        for a, v in values.items():
            put(chip, a, v, stat)
        chip.sleep(0.5)
        if all(chip.rd(a) == v for a, v in values.items()):
            return
    raise Abort("the boot table does not stay stable")


def write_image(chip, want, known, say=print):
    """known = images allowed as starting content (each byte must match one of them)."""
    size = len(want)
    boot = [i for i in range(size) if addr(i) in SAFE]
    cur = [chip.rd(addr(i)) for i in range(size)]
    odd = [i for i in range(size) if cur[i] not in {k[i] for k in known}
           and not (i in boot and cur[i] == SAFE[addr(i)])]
    if odd:
        raise Abort("%d unknown bytes in the hub, first at 0x%04x: nothing was written" % (len(odd), addr(odd[0])))
    todo = [i for i in range(size) if cur[i] != want[i]]
    say("bytes to change: %d" % len(todo))
    if any(want[i] != known[0][i] for i in range(0x4000, size)):
        raise Abort("the image changes the configuration, which is not allowed: nothing was written")

    chip.wr(0xA001, chip.rd(0xA001) & ~4 & 255)
    chip.wr(0x6C00, chip.rd(0x6C00) & ~2 & 255)
    chip.wr(0x6C04, 0x08)
    chip.sleep(0.05)
    a001, c00 = chip.rd(0xA001), chip.rd(0x6C00)
    say("internal CPU stopped: A001=%02x 6C00=%02x" % (a001, c00))
    if a001 & 4 or c00 & 2:
        raise Abort("the internal CPU does not stop: memory not touched")

    stat = [0, 0]
    put_all(chip, SAFE, stat)
    say("safe boot active and verified")

    code = [i for i in range(size) if i not in boot]
    clean = 0
    for n in range(PASSES):
        bad = [i for i in code if chip.rd(addr(i)) != want[i]]
        say("pass %d: %d bytes to fix" % (n + 1, len(bad)))
        clean = 0 if bad else clean + 1
        if clean == 2:
            break
        for i in bad:
            put(chip, addr(i), want[i], stat)
        chip.sleep(0.3)
    if clean < 2:
        raise Abort("the memory does not stay stable")
    for i in boot:                      # must still be safe at this point
        if chip.rd(addr(i)) != SAFE[addr(i)]:
            raise Abort("safe boot lost before the end")

    put_all(chip, {addr(i): want[i] for i in boot}, stat)
    bad = [i for i in range(size) if chip.rd(addr(i)) != want[i]]
    if bad:
        put_all(chip, SAFE, stat)
        raise Abort("%d bytes changed while finishing: safe boot restored" % len(bad))
    say("memory identical to the image: %d writes, %d of them retries" % tuple(stat))
    a003 = chip.rd(0xA003)
    try:
        chip.wr(0xA003, a003 | 8)
    except OSError as e:                # the chip resets before answering
        if e.errno not in (errno.EIO, errno.ENODEV, errno.EPIPE, errno.EPROTO, errno.ESHUTDOWN, errno.ETIMEDOUT):
            raise
    say("reset requested")


def say(t):
    try:
        print(t, flush=True)
    except OSError:                     # terminal closed: the write must still finish
        pass


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sp = importlib.util.spec_from_file_location("dump_fl7102", os.path.join(HERE, "dump_fl7102.py"))
    dump = importlib.util.module_from_spec(sp)
    sys.dont_write_bytecode = True
    sp.loader.exec_module(dump)
    load = lambda p: open(os.path.join(HERE, p), "rb").read()
    known = [load("cm418-stock-1.bin"), load("patch/out/cm418-sw2.img")]
    want = open(sys.argv[1], "rb").read()
    if want not in known:
        print("unknown image: nothing was written")
        return 2
    chip = Chip(dump.find(), dump)
    for s in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
        signal.signal(s, signal.SIG_IGN)    # Ctrl+C or a closed terminal must not stop it halfway
    try:
        write_image(chip, want, known, say)
    except (Abort, OSError) as e:
        say("INTERRUPTED: %s" % e)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
