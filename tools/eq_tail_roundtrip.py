"""Check EQ77 measurement logs and calculate bracketed differences. No device I/O."""
import argparse
import csv
import struct
from pathlib import Path

import numpy as np

from tools.cfg_tool_probe import parse_reply
from tools.eq_tail_compare import db, inverse_butter, band


def verify_log(path, block, changes):
    """Rebuild the expected payload independently and check each observed ACK."""
    gain, bypass, count = struct.unpack_from("<fBB", block)
    if count != 12 or len(block) != 200:
        raise ValueError("expected a 12-record EQ77 block")
    tx = []
    ack = []
    for line in path.read_text().splitlines():
        _, event = line.split(" ", 1)
        if event.startswith("TX "):
            tx.append(bytes.fromhex(event[3:]))
        elif event.startswith("RX "):
            ack.append(event[3:])
    expected = [(9, struct.pack("<ifi", bypass, gain, count)), (10, block[8:])]
    for index, field, value in changes:
        edited = bytearray(block[8:])
        if field == "q":
            struct.pack_into("<f", edited, 16*index+12, value)
        elif field == "freq":
            struct.pack_into("<I", edited, 16*index+4, value)
        else:
            raise ValueError(field)
        expected.extend([(10, edited), (10, block[8:])])
    if len(tx) != len(expected) or len(ack) != len(expected):
        raise ValueError(f"{path}: unexpected TX/RX count")
    for seq, (cmd, data) in enumerate(expected, 2):
        payload = struct.pack("<IHH16sI", 0x500, 0x737B, 0, b"EQ77Media", cmd) + data
        packet = tx[seq-2]
        if len(packet) != 9+len(payload) or parse_reply(packet) != [(0x21, seq, payload)]:
            raise ValueError(f"{path}: unexpected frame {seq}")
        if ack[seq-2] != str([(0, seq, b'OK')]):
            raise ValueError(f"{path}: unconfirmed frame {seq}")
    return len(expected)


def analyze(root, block):
    hp = (10, "freq", 50)
    lp = (11, "freq", 3800)
    cases = [
        ("C0", []), ("HP1", [hp, hp]), ("LP1", [lp, lp]),
        ("HPq", [(10, "q", 1), (11, "q", 1), (11, "freq", 2000)]),
    ]
    runs = []
    for name, changes in cases:
        paths = list(root.glob(f"stock12_*/{name}.wav"))
        if len(paths) != 1:
            raise ValueError(f"expected one run with {name}, found {len(paths)}")
        folder = paths[0].parent
        count = verify_log(folder/"events.log", block, changes)
        print(folder.name, count, "frames checked")
        runs.append(np.genfromtxt(folder/"response.csv", names=True, delimiter=","))
    c, h, l, q = runs
    f = c["Hz"]
    if not all(np.array_equal(run["Hz"], f) for run in runs):
        raise ValueError("frequency grids differ")
    cols = {"Hz": f, "sync": c["C1"]-c["C0"], "resume": c["C2"]-c["C0"]}
    for prefix, run in [("HP", h), ("LP", l)]:
        for i, before in [(1, "base"), (2, "restore1")]:
            after = run[f"restore{i}"]
            cols[f"{prefix}{i}"] = run[f"{prefix}{i}"] - (run[before]+after)/2
            cols[f"{prefix}_restore{i}"] = after-run[before]
    before = "base"
    for name in ("HPq", "LPq", "LP2000"):
        after = name+"_stock"
        cols[name] = q[name] - (q[before]+q[after])/2
        cols[after] = q[after]-q[before]
        before = after
    cols["final"] = q["final"]-q["base"]
    for name, highpass, stock, edit, bounds in [
        ("HP", True, 45, 50, (45, 80)),
        ("LP", False, 4000, 3800, (2500, 4500)),
        ("LP2000", False, 4000, 2000, (1000, 2500)),
    ]:
        mask = band(f, bounds)
        if name == "LP2000":
            x = cols[name]
        else:
            a, b = cols[name+"1"], cols[name+"2"]
            x = (a+b)/2
            print(name, "correlation", np.corrcoef(a[mask], b[mask])[0, 1])
        if name != "LP":
            rms = []
            for order in range(1, 7):
                prediction = db(inverse_butter(f, stock, order, highpass) /
                                inverse_butter(f, edit, order, highpass))
                rms.append(np.sqrt(np.mean((x[mask]-prediction[mask])**2)))
            print(name, "orders 1-6 RMS dB", np.round(rms, 4))
    for name, bounds in [("HPq", (35, 80)), ("LPq", (2500, 4500)), ("final", (45, 4500))]:
        print(name, "median and p95 absolute dB",
              np.round(np.percentile(abs(cols[name][band(f, bounds)]), [50, 95]), 4))
    return cols


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Mac 100 percent sweep directory")
    parser.add_argument("--stock", required=True, type=Path,
                        help="stock unpacked stream.bin or 2 MiB backup")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    raw = args.stock.read_bytes()
    if len(raw) > 0x200000:
        raise SystemExit("stock file is too large")
    from tools.firmware_layout import detect_image_layout
    if len(raw) == 0x200000:
        raw = detect_image_layout(raw).stream
    data = analyze(args.root, raw[0x28f6:0x29be])
    with args.out.open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(data)
        writer.writerows(np.array(list(data.values())).T.round(5))
