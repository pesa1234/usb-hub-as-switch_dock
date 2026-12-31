#!/usr/bin/env python3
"""READ-ONLY dump of the Fresco Logic FL7102 firmware (UGREEN CM418).

Uses only the vendor request 0x40 device->host (bmRequestType 0xC0), the same
one fwupd's fresco_pd plugin uses to read version and memory. It contains no
write request (0x41) and neither stops nor resets the chip.

Output image (0x4400 bytes), a raw copy of the memory:
  file 0x0000-0x3FFF <- chip 0x2000-0x5FFF  (8051 code)
  file 0x4000-0x43FF <- chip 0x6400-0x67FF  (configuration)
WARNING: this is NOT a .bin that fwupd can install. In Fresco .bin files 0x4000
holds the "start symbols" (70 1d) and the boot table at 0x4020 maps to the chip
from 0x642F, not 0x6420: it would need converting.

Usage: dump_fl7102.py [PREFIX] [EXPECTED_IMAGE]
  PREFIX           name of the saved files (default: cm418-stock)
  EXPECTED_IMAGE   compare the reading with this file, e.g. patch/out/cm418-sw2.img
"""
import ctypes, fcntl, glob, hashlib, os, struct, sys

VID, PID = "1d5c", "7102"
USBDEVFS_CONTROL = 0xC0185500 if ctypes.sizeof(ctypes.c_void_p) == 8 else 0xC0105500
REGIONS = ((0x2000, 0x4000), (0x6400, 0x0400))


class Ctrl(ctypes.Structure):
    _fields_ = [("bRequestType", ctypes.c_uint8), ("bRequest", ctypes.c_uint8),
                ("wValue", ctypes.c_uint16), ("wIndex", ctypes.c_uint16),
                ("wLength", ctypes.c_uint16), ("timeout", ctypes.c_uint32),
                ("data", ctypes.c_void_p)]


def find():
    hits = []
    for d in glob.glob("/sys/bus/usb/devices/*"):
        try:
            rd = lambda n: open(os.path.join(d, n)).read().strip()
            if (rd("idVendor"), rd("idProduct")) == (VID, PID):
                hits.append("/dev/bus/usb/%03d/%03d" % (int(rd("busnum")), int(rd("devnum"))))
        except OSError:
            pass
    if len(hits) != 1:
        sys.exit("Expected 1 device %s:%s, found %d" % (VID, PID, len(hits)))
    return hits[0]


def read_byte(fd, addr):
    buf = (ctypes.c_uint8 * 1)()
    c = Ctrl(0xC0, 0x40, 0, addr, 1, 5000, ctypes.addressof(buf))
    n = fcntl.ioctl(fd, USBDEVFS_CONTROL, c)
    if n != 1:
        raise OSError("short read at 0x%04x" % addr)
    return buf[0]


def dump(fd, label):
    out = bytearray()
    for base, size in REGIONS:
        for i in range(size):
            out.append(read_byte(fd, base + i))
            if len(out) % 1024 == 0:
                print("\r%s: %d/17408 bytes" % (label, len(out)), end="", flush=True)
    print()
    return bytes(out)


def main():
    prefix = sys.argv[1] if len(sys.argv) > 1 else "cm418-stock"
    if os.path.basename(prefix) != prefix:
        sys.exit("PREFIX must be a name, not a path")
    want = None
    if len(sys.argv) > 2:
        with open(sys.argv[2], "rb") as f:
            want = f.read()
        if len(want) != sum(n for _, n in REGIONS):
            sys.exit("EXPECTED_IMAGE: wrong size (%d bytes)" % len(want))
    node = find()
    print("Device:", node)
    try:
        fd = os.open(node, os.O_RDWR)  # the kernel requires RDWR even for reads
    except PermissionError:
        sys.exit("Permission denied: run with sudo")
    try:
        a, b = dump(fd, "read 1"), dump(fd, "read 2")
    finally:
        os.close(fd)
    if a != b:
        bad = [i for i in range(len(a)) if a[i] != b[i]]
        print("WARNING: %d bytes differ between the two reads, first offsets: %s"
              % (len(bad), [hex(i) for i in bad[:16]]))
    ver = a[0x1000:0x1004]
    print("Version: %d.%d.%d.%d" % (ver[3], ver[1], ver[2], ver[0]))
    ok = a == b
    if want is not None:
        ok = ok and a == want
        bad = [i for i in range(len(want)) if a[i] != want[i]]
        print("COMPARE: identical" if not bad else "COMPARE: %d bytes differ, first offsets: %s"
              % (len(bad), [hex(i) for i in bad[:16]]))
    here = os.path.dirname(os.path.abspath(__file__))
    for name, data in ((prefix + "-1.bin", a), (prefix + "-2.bin", b)):
        path = os.path.join(here, name)
        with open(path, "xb") as f:  # never overwrites an existing dump
            f.write(data)
        if "SUDO_UID" in os.environ:
            os.chown(path, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))
        print(name, len(data), hashlib.sha256(data).hexdigest())
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
