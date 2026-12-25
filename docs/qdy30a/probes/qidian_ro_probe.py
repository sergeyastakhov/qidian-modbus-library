#!/usr/bin/env python3
"""Read-only Modbus RTU probe for Qidian QDY30A level transmitters.

The tool intentionally knows only FC03 and FC04. It never sends FC06/FC16,
never changes the slave address, and never uses broadcast.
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


READ_PLAN: tuple[tuple[int, int, str], ...] = (
    (0x0000, 1, "address"),
    (0x0001, 1, "baud_code"),
    (0x0002, 1, "unit_code"),
    (0x0003, 1, "decimal_places"),
    (0x0004, 1, "pv_int16"),
    (0x0005, 1, "range_zero"),
    (0x0006, 1, "range_full"),
    (0x000C, 1, "zero_offset"),
    (0x0016, 2, "pv_float32_abcd"),
    (0x0025, 1, "parity_code"),
)


def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc


def add_crc(pdu: bytes) -> bytes:
    return pdu + struct.pack("<H", crc16_modbus(pdu))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Probe:
    def __init__(self, args: argparse.Namespace, log_file: Path) -> None:
        self.args = args
        self.log_file = log_file
        self.sequence = 0
        self.port = serial.Serial(
            port=args.port,
            baudrate=args.baud,
            bytesize=8,
            parity=args.parity,
            stopbits=1,
            timeout=args.timeout,
            write_timeout=args.timeout,
        )

    def close(self) -> None:
        self.port.close()

    def _write_log(self, entry: dict[str, Any]) -> None:
        with self.log_file.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _read_frame(self) -> tuple[bytes, str]:
        header = self.port.read(3)
        if len(header) < 3:
            return header + self.port.read(self.port.in_waiting or 0), "timeout"

        function = header[1]
        if function & 0x80:
            total = 5
        elif function in (3, 4):
            total = 3 + header[2] + 2
        else:
            return header + self.port.read(self.port.in_waiting or 0), "bad_frame"

        body = self.port.read(total - len(header))
        frame = header + body
        if len(frame) != total:
            return frame, "timeout"

        time.sleep(0.02)
        extra = self.port.read(self.port.in_waiting or 0)
        if extra:
            return frame + extra, "extra_bytes"
        return frame, "ok"

    def read_register(self, fc: int, register: int, count: int, label: str) -> None:
        if fc not in (3, 4):
            raise ValueError("only read functions 3 and 4 are allowed")
        if not 0 <= register <= 0xFFFF:
            raise ValueError("register address is outside 0..65535")
        if not 1 <= count <= 125:
            raise ValueError("register count is outside 1..125")

        self.sequence += 1
        self.port.reset_input_buffer()
        request = add_crc(struct.pack(">BBHH", self.args.slave, fc, register, count))
        started_at = utc_now()
        started = time.perf_counter()
        try:
            self.port.write(request)
            self.port.flush()
            response, read_status = self._read_frame()
            elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
        except serial.SerialException as err:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
            entry = {
                "seq": self.sequence,
                "utc_start": started_at,
                "label": label,
                "fc": fc,
                "register": f"0x{register:04X}",
                "count": count,
                "request": request.hex(" ").upper(),
                "response": None,
                "elapsed_ms": elapsed_ms,
                "status": "serial_error",
                "error": str(err),
            }
            self._write_log(entry)
            print(json.dumps(entry, ensure_ascii=False))
            raise

        entry: dict[str, Any] = {
            "seq": self.sequence,
            "utc_start": started_at,
            "label": label,
            "fc": fc,
            "register": f"0x{register:04X}",
            "count": count,
            "request": request.hex(" ").upper(),
            "response": response.hex(" ").upper() if response else None,
            "elapsed_ms": elapsed_ms,
            "transport_status": read_status,
            "status": "bad_frame",
        }

        if read_status not in ("ok", "timeout"):
            if read_status == "extra_bytes":
                entry["error"] = "more bytes than the expected Modbus response"
            self._write_log(entry)
            print(json.dumps(entry, ensure_ascii=False))
            return
        if len(response) < 4:
            entry["status"] = "timeout" if read_status == "timeout" else "bad_frame"
            entry["response"] = response.hex(" ").upper() if response else None
            self._write_log(entry)
            print(json.dumps(entry, ensure_ascii=False))
            return

        crc_ok = crc16_modbus(response[:-2]) == struct.unpack("<H", response[-2:])[0]
        entry["crc_ok"] = crc_ok
        entry["address_ok"] = response[0] == self.args.slave
        response_fc = response[1]
        entry["response_fc"] = response_fc
        if not crc_ok or not entry["address_ok"]:
            entry["status"] = "bad_crc" if not crc_ok else "bad_address"
            self._write_log(entry)
            print(json.dumps(entry, ensure_ascii=False))
            return

        if response_fc == (fc | 0x80):
            if len(response) != 5:
                entry["status"] = "bad_frame"
            else:
                entry["status"] = "exception"
                entry["exception_code"] = response[2]
            self._write_log(entry)
            print(json.dumps(entry, ensure_ascii=False))
            return

        if response_fc != fc:
            entry["status"] = "bad_function"
            self._write_log(entry)
            print(json.dumps(entry, ensure_ascii=False))
            return
        if len(response) != 3 + 2 * count + 2 or response[2] != 2 * count:
            entry["status"] = "bad_length"
            self._write_log(entry)
            print(json.dumps(entry, ensure_ascii=False))
            return

        payload = response[3:-2]
        words = list(struct.unpack(f">{count}H", payload))
        entry["status"] = "ok"
        entry["words_u16"] = words
        entry["words_hex"] = [f"0x{word:04X}" for word in words]
        entry["words_i16"] = [
            struct.unpack(">h", struct.pack(">H", word))[0] for word in words
        ]
        if count == 2:
            entry["float_abcd"] = struct.unpack(">f", payload)[0]
            entry["float_cdab"] = struct.unpack(">f", payload[2:] + payload[:2])[0]
            entry["float_dcba"] = struct.unpack("<f", payload)[0]
        self._write_log(entry)
        print(json.dumps(entry, ensure_ascii=False))


def common_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--port", default="COM6")
    parser.add_argument("--slave", type=lambda value: int(value, 0), default=1)
    parser.add_argument("--baud", type=int, default=9600)
    parser.add_argument("--parity", choices=("N", "E", "O"), default="N")
    parser.add_argument("--timeout", type=float, default=0.5)
    parser.add_argument("--pause-ms", type=float, default=100.0)
    parser.add_argument("--log-dir", default=r".scratch\qidian-live")
    parser.add_argument("--session")
    return parser


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    single = subparsers.add_parser("single", parents=[common_parser()])
    single.add_argument("--fc", type=int, choices=(3, 4), required=True)
    single.add_argument("--register", type=lambda value: int(value, 0), required=True)
    single.add_argument("--count", type=int, default=1)
    single.add_argument("--label", default="single")

    snapshot = subparsers.add_parser("snapshot", parents=[common_parser()])
    snapshot.add_argument("--fc", type=int, choices=(3, 4), required=True)
    snapshot.add_argument("--label", default="snapshot")

    sample = subparsers.add_parser("sample", parents=[common_parser()])
    sample.add_argument("--fc", type=int, choices=(3, 4), required=True)
    sample.add_argument("--register", type=lambda value: int(value, 0), required=True)
    sample.add_argument("--count", type=int, default=1)
    sample.add_argument("--samples", type=int, default=1)
    sample.add_argument("--interval-ms", type=float, default=1000.0)
    sample.add_argument("--label", default="sample")

    args = parser.parse_args()
    log_dir = Path(args.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    session = args.session or datetime.now().strftime("session-%Y%m%d-%H%M%S")
    log_file = log_dir / f"{session}.jsonl"
    meta_file = log_dir / f"{session}.meta.json"
    meta = {
        "utc_started": utc_now(),
        "port": args.port,
        "slave": args.slave,
        "baud": args.baud,
        "parity": args.parity,
        "databits": 8,
        "stopbits": 1,
        "timeout_s": args.timeout,
        "pause_ms": args.pause_ms,
        "interval_ms": getattr(args, "interval_ms", None),
        "samples": getattr(args, "samples", None),
        "command": args.command,
        "label": args.label,
        "read_only": True,
    }
    meta_file.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    try:
        probe = Probe(args, log_file)
    except (serial.SerialException, OSError) as err:
        print(f"cannot open {args.port}: {err}", file=sys.stderr)
        return 2

    try:
        if args.command == "single":
            probe.read_register(args.fc, args.register, args.count, args.label)
        elif args.command == "snapshot":
            for index, (register, count, label) in enumerate(READ_PLAN):
                if index:
                    time.sleep(max(args.pause_ms, 10.0) / 1000)
                probe.read_register(args.fc, register, count, label)
        else:
            for index in range(args.samples):
                if index:
                    time.sleep(max(args.interval_ms, 10.0) / 1000)
                probe.read_register(
                    args.fc,
                    args.register,
                    args.count,
                    f"{args.label}-{index + 1:03d}",
                )
    finally:
        probe.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
