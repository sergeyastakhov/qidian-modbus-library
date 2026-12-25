#!/usr/bin/env python3
"""One controlled FC06 write to a Qidian QDY30A parameter register.

Only the user-parameter registers 0x0000, 0x0001, 0x000C and 0x0025 are
allowed. This tool never writes calibration registers, the save command or
factory reset. Use it only while the target slave is isolated on the bus.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import serial

from qidian_ro_probe import add_crc, crc16_modbus, utc_now


ALLOWED_REGISTERS = {0x0000, 0x0001, 0x000C, 0x0025}


def read_frame(port: serial.Serial) -> tuple[bytes, str]:
    header = port.read(3)
    if len(header) < 3:
        return header + port.read(port.in_waiting or 0), "timeout"
    function = header[1]
    if function & 0x80:
        total = 5
    elif function == 6:
        total = 8
    elif function in (3, 4):
        total = 3 + header[2] + 2
    else:
        return header + port.read(port.in_waiting or 0), "bad_frame"
    frame = header + port.read(total - len(header))
    if len(frame) != total:
        return frame, "timeout"
    time.sleep(0.02)
    extra = port.read(port.in_waiting or 0)
    if extra:
        return frame + extra, "extra_bytes"
    return frame, "ok"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM6")
    parser.add_argument("--slave", type=lambda value: int(value, 0), default=1)
    parser.add_argument("--baud", type=int, default=9600)
    parser.add_argument("--parity", choices=("N", "E", "O"), default="N")
    parser.add_argument("--timeout", type=float, default=0.5)
    parser.add_argument("--register", type=lambda value: int(value, 0), required=True)
    parser.add_argument("--value", type=lambda value: int(value, 0), required=True)
    parser.add_argument("--log-dir", default=r".scratch\qidian-write")
    parser.add_argument("--session", required=True)
    args = parser.parse_args()

    if args.register not in ALLOWED_REGISTERS:
        print(
            f"refusing register 0x{args.register:04X}; allowed: "
            + ", ".join(f"0x{reg:04X}" for reg in sorted(ALLOWED_REGISTERS)),
            file=sys.stderr,
        )
        return 2
    if not -32768 <= args.value <= 65535:
        print("value is outside signed/unsigned 16-bit range", file=sys.stderr)
        return 2
    if not 1 <= args.slave <= 255:
        print("slave address must be 1..255 for this experiment", file=sys.stderr)
        return 2

    value_u16 = args.value & 0xFFFF
    log_dir = Path(args.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{args.session}.jsonl"
    meta_path = log_dir / f"{args.session}.meta.json"
    meta = {
        "utc_started": utc_now(),
        "port": args.port,
        "slave": args.slave,
        "baud": args.baud,
        "parity": args.parity,
        "databits": 8,
        "stopbits": 1,
        "timeout_s": args.timeout,
        "register": f"0x{args.register:04X}",
        "value_arg": args.value,
        "value_u16": value_u16,
        "function": 6,
        "read_only": False,
        "allowed_register_only": True,
    }
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    try:
        port = serial.Serial(
            port=args.port,
            baudrate=args.baud,
            bytesize=8,
            parity=args.parity,
            stopbits=1,
            timeout=args.timeout,
            write_timeout=args.timeout,
        )
    except (serial.SerialException, OSError) as err:
        print(f"cannot open {args.port}: {err}", file=sys.stderr)
        return 2

    started_at = utc_now()
    request = add_crc(
        struct.pack(">BBHH", args.slave, 6, args.register, value_u16)
    )
    entry: dict[str, Any] = {
        "seq": 1,
        "utc_start": started_at,
        "label": "single_write",
        "fc": 6,
        "slave": args.slave,
        "baud": args.baud,
        "parity": args.parity,
        "register": f"0x{args.register:04X}",
        "value_u16": value_u16,
        "request": request.hex(" ").upper(),
    }

    try:
        port.reset_input_buffer()
        started = time.perf_counter()
        port.write(request)
        port.flush()
        response, transport_status = read_frame(port)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
    except (serial.SerialException, OSError) as err:
        entry["status"] = "serial_error"
        entry["error"] = str(err)
        print(json.dumps(entry, ensure_ascii=False))
        return 2
    finally:
        port.close()

    entry["response"] = response.hex(" ").upper() if response else None
    entry["elapsed_ms"] = elapsed_ms
    entry["transport_status"] = transport_status
    entry["status"] = "bad_frame"

    if transport_status == "timeout":
        entry["status"] = "timeout"
    elif transport_status != "ok":
        entry["status"] = transport_status
    elif len(response) < 4:
        entry["status"] = "bad_frame"
    else:
        crc_ok = crc16_modbus(response[:-2]) == struct.unpack("<H", response[-2:])[0]
        entry["crc_ok"] = crc_ok
        entry["address_ok"] = response[0] == args.slave
        if not crc_ok:
            entry["status"] = "bad_crc"
        elif not entry["address_ok"]:
            entry["status"] = "bad_address"
        elif response[1] == 0x86:
            entry["status"] = "exception" if len(response) == 5 else "bad_frame"
            if len(response) == 5:
                entry["exception_code"] = response[2]
        elif response[1] == 6 and len(response) == 8:
            entry["response_register"] = f"0x{struct.unpack('>H', response[2:4])[0]:04X}"
            entry["response_value_u16"] = struct.unpack(">H", response[4:6])[0]
            if response == request:
                entry["status"] = "ok"
                entry["echo_ok"] = True
            else:
                entry["status"] = "echo_mismatch"
                entry["echo_ok"] = False
        else:
            entry["status"] = "bad_function_or_length"

    with log_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(json.dumps(entry, ensure_ascii=False))
    return 0 if entry["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
