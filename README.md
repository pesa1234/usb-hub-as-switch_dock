# UGREEN CM418 as a Nintendo Switch 2 dock

Firmware patch for the USB-C controller (Fresco Logic **FL7102**) of the **UGREEN CM418** hub. It makes the Switch 2 recognise the hub as a dock and turn on TV output.

> **Status: experimental, but it works here.** Tested on one hub and one console, with the official Switch 2 power adapter: games run on the TV with sound, and the battery level holds while playing. On the first day the picture came up only on the second try. On the second day it came up on the first try, and waking from sleep and a different display also worked: 4K at 60 Hz on the TV, 1920x1080 at 120 Hz on a monitor. Charging from a low battery level and many connections in a row are still untested.

| Test | Result |
|---|---|
| USB-PD exchange recorded from the official dock, in an emulator | passed |
| Cross-check with a second emulator (uCsim) | 308 calls, 0 differences |
| Behaviour with other hosts compared with stock, in an emulator | passed |
| Verified writer against a simulated chip that loses writes | passed |
| Installing with fwupd 2.0.20 | **failed**, incomplete write |
| Restoring the stock firmware with the verified writer | passed: 200 writes, 0 retries |
| Installing the patch with the verified writer | passed: 483 writes, 0 retries |
| Switch 2 TV output | works: second try on the first day, first try on the second day |
| Playing on the TV, with sound | works |
| Power while playing | battery held at 90% (console charge limit set to 90%) |
| Waking from sleep | works |
| Picture on the TV | 4K at 60 Hz |
| A different display (a monitor instead of the TV) | works, 1920x1080 at 120 Hz |
| VRR enabled on the console | no visible difference, no problems seen |
| Charging from a lower level, many connections in a row | to be tested |

## Risks

If the new firmware does not start, the hub may become unusable, and there is no known way to recover it over USB. Only do this on a hub you can afford to lose.

- It works **only** with firmware version `7.99.38.18`, customer ID `0x63`. The scripts refuse any other content.
- The Switch 1 dock mode of the stock firmware is removed.
- You need a power adapter that supplies 15 V at 2.8 A or more. The Switch 1 adapter (15 V / 2.6 A) is not enough.
- VRR is not known to work. The console offers it because the hub looks like the official dock. Enabling it made no visible difference here and caused no problems, but whether it is really active was not measured. Turn it off if the picture misbehaves.
- After sleep, the TV may not always turn back on right away. Waking worked in the tests done so far, but those are few.
- **A console ban cannot be ruled out.** The patched hub identifies itself to the console as the official dock. The title of a [GBAtemp thread](https://gbatemp.net/threads/be-careful-with-third-party-cables-friend-was-just-banned-for-using-a-usb-c-to-hdmi-cable-it-was-flashed-with-a-custom-fw-to-work-with-the-switch-2.673022/) says that a friend of the author was banned for using a USB-C to HDMI cable flashed with custom firmware for the Switch 2. This is a single, unverified report: we could not open the thread, and we found no other case linked to a dock or cable. In 2025 Nintendo said it does not intend to block ["legal" third-party docks](https://mynintendonews.com/2025/11/14/nintendo-says-it-has-no-intention-of-blocking-legal-third-party-switch-2-docks/), without explaining what that covers. If losing online services on your console is not acceptable, use the official dock.

## Usage

You need Linux, Python 3 and SDCC (`sdas8051`, `sdld`; `s51` for the uCsim cross-check).
The firmware is not included in this repository: you start from a dump of your own hub.

```bash
sudo python3 dump_fl7102.py            # reads the hub twice, writes nothing to it
python3 patch/build.py                 # creates the files in patch/out/
python3 patch/test_patch.py            # patch tests in the emulator
python3 patch/crosscheck_ucsim.py      # cross-check with uCsim
python3 patch/test_writer.py           # writer tests

sudo bash write_hub.sh check           # tells which firmware is in the hub
sudo bash write_hub.sh patch           # installs the patch
sudo bash write_hub.sh stock           # restores the stock firmware
```

Keep a copy of `cm418-stock-1.bin` somewhere safe: it is the only way back to the stock firmware.

`write_hub.sh` reads the hub before and after every write and compares every byte.

**Do not write the patch with fwupd.** It does not read back what it writes, and on this hub it left the firmware half written. If a write is interrupted, do not unplug the hub and run the script again: the writer leaves fwupd's safe boot mode active, which is meant to keep USB alive. Recovery after an interruption has only been tested in simulation.

### Connecting the console

1. Optional: turn off VRR on the console (see [Risks](#risks)).
2. Connect the TV and then the power adapter to the hub.
3. With the console awake and unlocked, connect the hub to its **bottom** USB-C port.
4. If the TV stays black after 15 seconds, unplug the hub from the console, wait 10 seconds and try again.

If something does not work, open an [issue](https://github.com/pesa1234/usb-hub-as-switch_dock/issues) with the script output, your power adapter ratings and the console system version. Do not attach firmware dumps: they are proprietary.

## Comparison with adapters sold for the Switch 2

We compared the patch with the public firmware updates of adapters sold as Switch 2 compatible. They use a different family of chips, made by ASL:

| Chip | Firmware | Source |
|---|---|---|
| CS5366AN | V00.00.7E.01 | [GuileKeys](https://www.amazon.it/dp/B0FDZBYMQ8) |
| CS5366BX | V00.00.23.02 | [GuileKeys](https://www.amazon.it/dp/B0FDZBYMQ8) |
| CS5366BX (nearly the same file: 7 bytes differ) | V00.00.23.01 | [Jemdo](https://support.jemdogame.com/en/support/firmware_update_dock_20251112) |
| CS5466AN | V10.00.75.04 | [JSAUX](https://jsaux.com/pages/dock-adapter-for-switch-2-firmware-upgrade-tutorial-en) |

All four contain the same table of replies to the Nintendo commands (`057E0001`). Of its 11 commands, 9 get exactly the same reply from this patch:

| Item | ASL firmware | This patch |
|---|---|---|
| Commands 01, 06, 20, 23, 29, 41, 44, 49, 51 | same | same |
| Command 02 | `0003005F` | `0003006E`, the newer value, [reported as required from system 23.0](https://github.com/gabireze/baseus-bs-oh102-switch2-dock/blob/f37ecdc041be925b962ed17a2cd96c72f1315f59/docs/02-root-causes-and-architecture.md) |
| Command 04 | same data, but the reply repeats command 06 | the reply repeats command 04, as in mkopec's project |
| Command 0131 | not in the table | answered, as in mkopec's project |
| Identity (`057E:2062`) | `6C00057E 00000000 20620001 0000003B` | `5460057E 00000000 20620000 65000031 00000000`, recorded from the official dock by mkopec |
| Order of the SVIDs | 057E, FF01 | FF01, 057E, as in mkopec's project |
| 15 V offer | 2.60 A value found in the data, use not traced | 2.80 A |

This is static analysis only: we did not run these firmware files, and they are not included here. DisplayPort modes, HDR and timing were not compared. **Do not install these files on the CM418, or this patch on those adapters.**

## Other hubs with the same chip

These hubs also use, or appear to use, the FL7102. **Only the CM418 has been tested. Do not install this patch on the others:** each model has its own firmware and would need its own version of the patch. The scripts refuse any firmware they do not know.

| Hub | Evidence for the FL7102 | Switch 2 |
|---|---|---|
| UGREEN CM418 (item 10919) | [teardown](https://www.163.com/dy/article/HOIKMKCP0511AJLQ.html) and our own hub | works with the patch |
| UGREEN CM260 (HDMI, VGA, DP) | [teardown round-up](https://news.qq.com/rain/a/20240311A084YI00) | untested |
| UGREEN 4-port hub with SD reader and Ethernet (model code not given) | [teardown round-up](https://news.qq.com/rain/a/20240311A084YI00) | untested |
| X-STATION CBDC05 (charger, dock and SSD) | [teardown](https://news.qq.com/rain/a/20230303A02Y8T00) | untested |
| Baseus UCN3266 | [teardown](https://www.chongdiantou.com/archives/31676.html), seen only as a search excerpt | untested |
| BlitzWolf BW-TH8 | [teardown](https://www.elektroda.pl/rtvforum/topic3816932.html), seen only as a search excerpt | untested |
| i-tec dock for three displays (model not given) | [USB ID only](https://github.com/Zenovs/zenOS/blob/HEAD/docs/module/dock.md) | untested |

The brand is not enough to tell: other UGREEN "5-in-1" and "9-in-1" hubs use different chips. The same model may also ship with a different firmware version.

### Have one of these? Please report it

Connect only that hub to a Linux PC and run these two commands. They do not write anything to the hub:

```bash
lsusb -d 1d5c:7102                       # no output: the FL7102 was not found
sudo python3 dump_fl7102.py my-hub       # prints the firmware version and SHA-256
```

Then open an [issue](https://github.com/pesa1234/usb-hub-as-switch_dock/issues) with the hub model, the output of both commands, and what happens when you connect it to a Switch 2. Reports from other CM418 owners are just as useful. Do not attach the dump files: they contain proprietary firmware.

## Contents

| File | Purpose |
|---|---|
| `dump_fl7102.py` | read-only firmware dump |
| `write_hub.sh` | installs, restores and checks the firmware |
| `write_fl7102.py`, `patch/test_writer.py` | verified writer and its tests |
| `patch/cm418_sw2.asm` | patch source (8051) |
| `patch/build.py` | checks the dump, assembles and creates the files |
| `patch/emu51.py`, `patch/test_patch.py` | emulator and patch tests |
| `patch/crosscheck_ucsim.py` | cross-check with uCsim |
| `analysis/NOTES.md` | firmware map and findings |
| `analysis/dis51.py` | 8051 disassembler; the full command is in `analysis/NOTES.md` |

## Credits and sources

This project would not exist without these two, both MIT-licensed. The FL7102 code is written from scratch, because they target a different chip (VIA VL103), but the protocol data comes from them. Links point to the exact versions used.

**[mkopec/switch2-hub-patcher](https://github.com/mkopec/switch2-hub-patcher)** by Michał Kopeć, for the Cable Matters 201031-BLK. Source of the protocol data:

| Source file | What was used |
|---|---|
| [`asm/identity_pd3.asm`](https://github.com/mkopec/switch2-hub-patcher/blob/0c6e5e6f67e2902dfba4f2e2d7ea9a7eeefbe5af/switch2_hub_patcher/asm/identity_pd3.asm) | identity of the official dock (Discover Identity reply) |
| [`asm/target_responder.asm`](https://github.com/mkopec/switch2-hub-patcher/blob/0c6e5e6f67e2902dfba4f2e2d7ea9a7eeefbe5af/switch2_hub_patcher/asm/target_responder.asm) | Nintendo commands, their lengths and replies |
| [`asm/query02.asm`](https://github.com/mkopec/switch2-hub-patcher/blob/0c6e5e6f67e2902dfba4f2e2d7ea9a7eeefbe5af/switch2_hub_patcher/asm/query02.asm) | reply to command 02 |
| [`asm/versions.asm`](https://github.com/mkopec/switch2-hub-patcher/blob/0c6e5e6f67e2902dfba4f2e2d7ea9a7eeefbe5af/switch2_hub_patcher/asm/versions.asm) | replies to commands 04 and 06 |
| [`patch_svid.py`](https://github.com/mkopec/switch2-hub-patcher/blob/0c6e5e6f67e2902dfba4f2e2d7ea9a7eeefbe5af/switch2_hub_patcher/patch_svid.py) | announcing SVID 057E next to FF01 |
| [`patch_power_15v.py`](https://github.com/mkopec/switch2-hub-patcher/blob/0c6e5e6f67e2902dfba4f2e2d7ea9a7eeefbe5af/switch2_hub_patcher/patch_power_15v.py) | the 15 V / 2.8 A offer the console expects |

**[gabireze/baseus-bs-oh102-switch2-dock](https://github.com/gabireze/baseus-bs-oh102-switch2-dock)** by Gabriel de Rezende Gonçalves, for the Baseus BS-OH102. Used to compare results and understand failed connections:

| Source file | What was used |
|---|---|
| [`baseus_v7_sf_hpd2.asm`](https://github.com/gabireze/baseus-bs-oh102-switch2-dock/blob/f37ecdc041be925b962ed17a2cd96c72f1315f59/firmware/vl103_138_81_2_38/baseus_v7_sf_hpd2.asm) | second implementation, to compare commands and replies |
| [`docs/01`](https://github.com/gabireze/baseus-bs-oh102-switch2-dock/blob/f37ecdc041be925b962ed17a2cd96c72f1315f59/docs/01-physical-validation-campaign.md) | real tests on a Switch 2, including the failed ones |
| [`docs/02`](https://github.com/gabireze/baseus-bs-oh102-switch2-dock/blob/f37ecdc041be925b962ed17a2cd96c72f1315f59/docs/02-root-causes-and-architecture.md) | why the console rejects a hub that attaches as sink, and the TV detection (HPD) values |

The register sequence used to write the chip was learned from the `fresco_pd` plugin of [fwupd](https://github.com/fwupd/fwupd/tree/2.0.20/plugins/fresco-pd).

## License

[MIT](LICENSE). The copyright notices of the two projects above are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The license does not cover the UGREEN / Fresco Logic firmware, which is not included.

Independent project, not affiliated with Nintendo, UGREEN or Fresco Logic.
