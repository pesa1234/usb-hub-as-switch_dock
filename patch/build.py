#!/usr/bin/env python3
"""Build the Switch 2 patch for the CM418. Works on files only: it never opens
the hub. Accepts only the exact stock firmware version it was written for.

Output in patch/out/:
  cm418-sw2.img          expected memory after patching (same format as the dump);
                         write_hub.sh installs this one
  cm418-sw2.fwupd.bin    fwupd container format, used only by the tests
  cm418-stock.fwupd.bin  same, for the stock firmware
DO NOT install the .fwupd.bin files with fwupd: it drops writes on this chip.
"""
import hashlib, pathlib, shutil, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
STOCK = HERE.parent / "cm418-stock-1.bin"
STOCK_SHA = "3fd9b08497d5517953005aabcb19fd4563384dbd8d99f79b08deaa2179b47802"
SIZE = 0x4400

# (start, end (exclusive), expected stock bytes at start, purpose)
REGIONS = (
    (0x0751, 0x0760, "bfff03ee6006bfff06be0103753640", "accepted SVIDs"),
    (0x0F73, 0x0F76, "123caa", "identity hook"),
    (0x18ED, 0x18EF, "9404", "15 V threshold"),
    (0x18F8, 0x18FB, "754e04", "15 V current"),
    (0x20EF, 0x21B4, "8f36ef120c5f7403f0", "command replies"),
    (0x2333, 0x23E2, "8f36e4f5377dd6123e57", "command parser"),
    (0x3162, 0x317A, "120dc0a374fff0120c9d", "Discover SVIDs"),
    (0x361C, 0x3650, "ef121006a3e020e20eed", "console detection"),
    (0x3A1B, 0x3A23, "120d597405f08007", "Discover Modes hook"),
    (0x3F4A, 0x4000, "00" * 182, "free space"),
)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def tool(name):
    p = shutil.which(name)
    if not p:
        sys.exit(f"{name} not found: install sdcc or add it to PATH")
    return p


def assemble():
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(HERE / "cm418_sw2.asm", d)
        for cmd in ([tool("sdas8051"), "-los", "cm418_sw2.asm"],
                    [tool("sdld"), "-n", "-i", "cm418_sw2.rel"]):
            r = subprocess.run(cmd, cwd=d, text=True, capture_output=True)
            if r.returncode or "Error" in r.stdout + r.stderr:
                sys.exit(r.stdout + r.stderr)
        (HERE / "out").mkdir(exist_ok=True)
        lst = pathlib.Path(d) / "cm418_sw2.lst"
        if lst.exists():
            shutil.copy(lst, HERE / "out")
        mem = {}
        for line in (pathlib.Path(d) / "cm418_sw2.ihx").read_text().split():
            rec = bytes.fromhex(line[1:])
            if sum(rec) & 255 or len(rec) != rec[0] + 5:
                sys.exit("invalid HEX record")
            if rec[3] == 0:
                at = rec[1] << 8 | rec[2]
                for i, b in enumerate(rec[4:-1]):
                    if at + i in mem:
                        sys.exit(f"overlap at {at + i:04X}")
                    mem[at + i] = b
        return mem


def build(stock):
    if len(stock) != SIZE or sha(stock) != STOCK_SHA:
        sys.exit("the dump is not the expected firmware: stopping")
    for lo, hi, old, what in REGIONS:
        b = bytes.fromhex(old)
        if stock[lo:lo + len(b)] != b:
            sys.exit(f"unexpected stock bytes: {what}")
    out = bytearray(stock)
    for at, b in assemble().items():
        if not any(lo <= at < hi for lo, hi, _, _ in REGIONS):
            sys.exit(f"byte outside the allowed regions: {at:04X}")
        out[at] = b
    return bytes(out)


def to_fwupd(img):
    """fwupd looks for the first two bytes of block 0x4000 in the boot table
    (chip 0x6420): with 74 06 it finds it at once and rewrites it unchanged."""
    b = bytearray(img)
    if b[0x4020:0x4022] != b"\x74\x06" or b[0x1001] != 0x63:
        sys.exit("unexpected configuration")
    b[0x4000:0x4002] = b"\x74\x06"
    return bytes(b)


def main():
    stock = STOCK.read_bytes()
    img = build(stock)
    out = HERE / "out"
    for name, data in (("cm418-sw2.img", img),
                       ("cm418-sw2.fwupd.bin", to_fwupd(img)),
                       ("cm418-stock.fwupd.bin", to_fwupd(stock))):
        (out / name).write_bytes(data)
        print(f"{name:24} {sha(data)}")
    diff = [i for i in range(SIZE) if img[i] != stock[i]]
    print("bytes changed:", len(diff))
    for lo, hi, _, what in REGIONS:
        n = sum(lo <= i < hi for i in diff)
        print(f"  {lo:04X}-{hi - 1:04X} {n:4}  {what}")


if __name__ == "__main__":
    main()
