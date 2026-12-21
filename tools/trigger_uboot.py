#!/usr/bin/env python3
"""Trigger UBOOT download mode on a Xiaomi Sound Party (MDZ-39-DB).

Must run on Linux or inside WSL with the normal-mode speaker USB device
(3654:4655) passed through. Sends the vendor control request that the
speaker firmware uses to reboot into JieLi UBOOT1.00 (4c4a:3442).

Requires pyusb (`python-usb` on Arch, `pip install pyusb` elsewhere).
"""
from __future__ import annotations

import argparse
import sys
import time

try:
    import usb.core
except ImportError:  # pragma: no cover
    sys.exit("pyusb is required (Arch: pacman -S python-usb; pip: pip install pyusb)")


VENDOR_ID = 0x3654
PRODUCT_ID = 0x4655


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--timeout", type=float, default=10.0,
                    help="seconds to wait for the normal-mode device (default 10)")
    args = ap.parse_args()

    print("waiting for normal-mode speaker 3654:4655 ...", flush=True)
    deadline = time.monotonic() + args.timeout
    dev = None
    while time.monotonic() < deadline:
        dev = usb.core.find(idVendor=VENDOR_ID, idProduct=PRODUCT_ID)
        if dev is not None:
            break
        time.sleep(0.1)
    if dev is None:
        print("ERROR: speaker 3654:4655 not found in WSL/Linux USB", file=sys.stderr)
        return 2

    print("sending UBOOT trigger (bmRequestType=0x83 bRequest=0 wValue=0xFC wIndex=0xFE)",
          flush=True)
    try:
        dev.ctrl_transfer(0x83, 0x00, 0xFC, 0xFE, 0, 3000)
    except usb.core.USBError as exc:
        # The device disconnects/reset while handling the request, so a USBError
        # here is expected when the trigger succeeds.
        print(f"control transfer ended: {exc} (expected on reboot)", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"trigger exception: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print("UBOOT trigger sent", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
