# CM418 / Fresco FL7102, firmware 7.99.38.18 (CID 0x63)

Dump SHA-256: 3fd9b08497d5517953005aabcb19fd4563384dbd8d99f79b08deaa2179b47802
8051 code, base 0x0000 (chip 0x2000). Configuration: file 0x42xx = MCU XDATA 0x46xx.
The disassembly, `cm418-stock.lst`, is not included. To generate it from your own dump, run this from the main folder
(`s:021f` = switch helper; the others are entry points reached only through jump tables):

```bash
python3 analysis/dis51.py cm418-stock-1.bin analysis/cm418-stock.lst s:021f \
    1fa2 1fa5 1fa8 1fab 1fae 1fb1 1fb4 1fb7 1fba 1fbd 1fc0 1fc3 \
    1fc6 1fc9 1fcc 1fcf 1fd2 1fd5 2122 2125 2128 \
    212b 212e 2131 2134 2137 213a 213d 331d 3329
```

This is what the stock firmware does:

| Address | Purpose |
|---|---|
| 183B (18E2-18FA) | Rewrites the PDOs: 15 V at >= 2.60 A is offered at 2.60 A |
| 1B1D -> 361C | RDO for 15 V / 0.5 A, then 15 V / 2.60 A: sets 42F2 bit1 (Nintendo console) |
| 3CAA | If bit1 is set: mode 416F = 2 |
| 2C1A | Identity: mode 2 = config 0x4210 (057E:2003), otherwise 1D5C:7102 |
| 0F61-0FFB | Builds Discover Identity |
| 315B | Discover SVIDs; in mode 2 announces FF01 + 057E |
| 3A0F | Discover Modes (DP only) |
| 0716 (SVID at 0751) | Accepts only SVIDs FF00/FF01; Enter Mode always ACKed in mode 2 |
| 2333-23E1 | Parses unstructured Nintendo VDMs (Switch 1 commands, byte 2 of the VDO) |
| 20EF-21B3 | Switch 1 replies (header 057E0041) |
| 3CE2 | Turns the USB billboard on/off (B000): DO NOT TOUCH, it is needed to rewrite the chip |
| 3F4A-3FFF | Free, 182 bytes |

## Power role towards the console (port 0)

If the hub attaches as sink with the charger present: sink contract (state 34),
after 800 ms PR_Swap (145B, 0DD8; type 0A, state 76), then 73 -> 75 -> 21 -> Source_Cap.
Rejected: 2A8A sets 42F2 bit1 and schedules a hard reset after 1028 ms (2F26, r4=80).
Accepted: the stock code does NOT make the console ask for the identity again, so it keeps 1D5C:7102.
The patch records that the generic identity was given as sink (42F2 bit6, unused in stock) and, once the
console is detected, schedules the same hard reset, only once.
Precedent: on the Baseus BS-OH102 about 4 in 5 attaches failed before the fix, see
[docs/01](https://github.com/gabireze/baseus-bs-oh102-switch2-dock/blob/f37ecdc041be925b962ed17a2cd96c72f1315f59/docs/01-physical-validation-campaign.md) and
[docs/02](https://github.com/gabireze/baseus-bs-oh102-switch2-dock/blob/f37ecdc041be925b962ed17a2cd96c72f1315f59/docs/02-root-causes-and-architecture.md), root cause #1.
Unknown: which role the hardware prefers (700E = 1C, written by 392E when the charger is ready).

## HPD

2548 polls GPIO2 continuously; after DP Configure it sends Attention 9A (1A if the TV turns off).
DP Status: 1A / 9A, like the official dock. Command 0x23 (sleep) only gets an echo.

## Tests (patch/)

`build.py` rebuilds; `test_patch.py` runs the emulator tests; `crosscheck_ucsim.py` compares with uCsim (needs SDCC);
`test_writer.py` tests the writer against a simulated chip.

## Writing to the hub

fwupd 2.0.20 ends with "failed to reset device: failed to write offset 0xa003". This error alone is harmless: the chip
resets before answering and `transfer_write` does not convert the error, so the case the plugin expects never triggers.
It says nothing about whether the data was written: only reading back does.

2026-12-31, stock over stock with fwupd: hub back in about 4 s, content identical. This only rewrote the 2 boot bytes
(64CA, 64CD), so it could not reveal the problem below.

2026-12-31, patch with fwupd: **failed silently**. Of the 479 bytes to change, 196 were new and 283 still stock;
no foreign values, configuration identical, hub restarted with mixed code.
- fwupd's `set_byte` writes without waiting and without reading back.
- After a successful write the next one succeeded only 19 times out of 189; after a lost one, 163 out of 271.
  Hypothesis: the memory stays busy and drops writes that come too close. This does not explain 5 of the 19 isolated
  bytes, which were lost too.

`write_fl7102.py` replaces fwupd: same registers, but it waits, reads back and retries every byte, and restores the normal
boot table (64CA=20, 64CD=03) only after two complete correct reads. Until then the safe one applies (22, 01).
The reset (A003 bit 3) changes the hub's USB device number: the script uses this to check that it happened.

- Stock restored: 200 writes (196 code, 4 boot), no retries, identical after the reset. With about 10 ms of waiting per
  byte nothing is lost, against 59% with fwupd: timing matters, not address or value.
- Still identical after about 14 s without power.
- Patch installed: 483 writes (479 + 4 boot), no retries, identical after the reset. Hub back in about 3 s, with
  billboard and Ethernet visible from the PC.

## Testing on the Switch 2

2026-12-31, with the official Switch 2 power adapter:
- The TV shows the console, "on the second attempt, I think" (from memory, not measured). The cause of the first miss is
  unknown. Hypotheses: the hub started as sink (see "Power role"), or a slow TV/HDMI link.
- While playing: sound from the TV, console screen off (normal in TV mode).
- The battery stayed at 90% while playing, with the console charge limit set to 90%: the hub supplies enough power.

Still to collect: several connections in a row, charging from a lower level, wake from sleep, console system version.
