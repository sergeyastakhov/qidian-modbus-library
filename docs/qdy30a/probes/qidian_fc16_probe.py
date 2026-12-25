#!/usr/bin/env python3
"""One controlled FC16 write to Qidian line-parameter registers.

This probe only accepts documented line-parameter ranges: address (0x0000),
baud code (0x0001), both contiguous words together, or parity alone (0x0025).
It refuses every other range, so it cannot write calibration registers,
commands or the undocumented gap. A link change takes effect after the
response; verify it through a new connection.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
import time
from pathlib import Path
from typing import Any

import serial
from qidian_ro_probe import add_crc, crc16_modbus, utc_now


def read_frame(port: serial.Serial) -> tuple[bytes, str]:
    header = port.read(3)
    if len(header) < 3:
        return header + port.read(port.in_waiting or 0), "timeout"
    function = header[1]
    if function & 0x80:
        # A normal exception is five bytes. The device also answered an FC16
        # write to 0x0025 with an eight-byte 0x90 frame, so collect whichever
        # form follows before the caller inspects it.
        response = header + port.read(2)
        time.sleep(0.02)
        extra = port.read(port.in_waiting or 0)
        if extra:
            response += extra
        return response, "ok"
    elif function == 0x10:
        total = 8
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


def validate_target(start: int, values: list[int]) -> str | None:
    """Return an error, or None when the FC16 range is safe and supported."""
    if start == 0x0000:
        if len(values) not in (1, 2):
            return "start 0x0000 requires one value or address plus baud code"
        if not 1 <= values[0] <= 255:
            return "address must be 1..255"
        if len(values) == 2 and not 0 <= values[1] <= 7:
            return "baud code must be 0..7"
        return None
    if start == 0x0001:
        if len(values) != 1:
            return "start 0x0001 requires exactly one baud-code value"
        if not 0 <= values[0] <= 7:
            return "baud code must be 0..7"
        return None
    if start == 0x0025:
        if len(values) != 1:
            return "start 0x0025 requires exactly one value: parity code"
        if not 0 <= values[0] <= 2:
            return "parity code must be 0..2"
        return None
    return "only 0x0000 (address or address+baud), 0x0001 (baud) and 0x0025 (parity) are allowed"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM6")
    parser.add_argument("--slave", type=lambda value: int(value, 0), default=1)
    parser.add_argument("--baud", type=int, default=9600)
    parser.add_argument("--parity", choices=("N", "E", "O"), default="N")
    parser.add_argument("--timeout", type=float, default=0.5)
    parser.add_argument("--start", type=lambda value: int(value, 0), required=True)
    parser.add_argument("--values", nargs="+", type=lambda value: int(value, 0), required=True)
    parser.add_argument("--log-dir", default=r".scratch\qidian-fc16")
    parser.add_argument("--session", required=True)
    args = parser.parse_args()

    target_error = validate_target(args.start, args.values)
    if target_error:
        print(target_error, file=sys.stderr)
        return 2
    if not 1 <= args.slave <= 255:
        print("slave address must be 1..255", file=sys.stderr)
        return 2

    words = [value & 0xFFFF for value in args.values]
    payload = struct.pack(f">{len(words)}H", *words)
    request_pdu = struct.pack(">BBHHB", args.slave, 0x10, args.start, len(words), len(payload))
    request = add_crc(request_pdu + payload)

    log_dir = Path(args.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{args.session}.jsonl"
    meta_path = log_dir / f"{args.session}.meta.json"
    started_at = utc_now()
    meta = {
        "utc_started": started_at,
        "port": args.port,
        "slave": args.slave,
        "baud": args.baud,
        "parity": args.parity,
        "databits": 8,
        "stopbits": 1,
        "timeout_s": args.timeout,
        "function": 16,
        "start": f"0x{args.start:04X}",
        "quantity": len(words),
        "values_u16": words,
        "allowed_line_range_only": True,
    }
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    entry: dict[str, Any] = {
        "seq": 1,
        "utc_start": started_at,
        "label": "fc16_line_write",
        "fc": 16,
        "slave": args.slave,
        "baud": args.baud,
        "parity": args.parity,
        "start": f"0x{args.start:04X}",
        "quantity": len(words),
        "values_u16": words,
        "request": request.hex(" ").upper(),
    }

    try:
        with serial.Serial(
            port=args.port,
            baudrate=args.baud,
            bytesize=8,
            parity=args.parity,
            stopbits=1,
            timeout=args.timeout,
            write_timeout=args.timeout,
        ) as port:
            port.reset_input_buffer()
            started = time.perf_counter()
            port.write(request)
            port.flush()
            response, transport_status = read_frame(port)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
    except (serial.SerialException, OSError) as err:
        entry["status"] = "serial_error"
        entry["error"] = str(err)
    else:
        entry["response"] = response.hex(" ").upper() if response else None
        entry["elapsed_ms"] = elapsed_ms
        entry["transport_status"] = transport_status
        entry["status"] = "bad_frame"
        if transport_status == "timeout":
            entry["status"] = "timeout"
        elif transport_status != "ok":
            entry["status"] = transport_status
        elif len(response) < 5:
            entry["status"] = "bad_frame"
        else:
            crc_ok = crc16_modbus(response[:-2]) == struct.unpack("<H", response[-2:])[0]
            entry["crc_ok"] = crc_ok
            entry["address_ok"] = response[0] == args.slave
            if not crc_ok:
                entry["status"] = "bad_crc"
            elif not entry["address_ok"]:
                entry["status"] = "bad_address"
            elif response[1] == 0x90:
                entry["status"] = "exception" if len(response) in (5, 8) else "bad_frame"
                if len(response) == 5:
                    entry["exception_code"] = response[2]
                elif len(response) == 8:
                    response_start, response_quantity = struct.unpack(">HH", response[2:6])
                    entry["exception_frame"] = "extended"
                    entry["response_start"] = f"0x{response_start:04X}"
                    entry["response_quantity"] = response_quantity
            elif response[1] == 0x10 and len(response) == 8:
                response_start, response_quantity = struct.unpack(">HH", response[2:6])
                entry["response_start"] = f"0x{response_start:04X}"
                entry["response_quantity"] = response_quantity
                if response == add_crc(request[:6]):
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
