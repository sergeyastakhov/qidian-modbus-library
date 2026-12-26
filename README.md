# Qidian Modbus Library

Async Python library for **Qidian QDY30A** pressure and level sensors over Modbus RTU.
The library accepts a caller-owned `modbus-connection` unit and does not depend on
Home Assistant or open a port itself.

The live-tested unit is an `HF-1` at address 1, 9600 8N1, with unit code 17 (`cm`) and one
decimal place. QDY30A-B is documented as having an RS485 option, but no B unit was connected:
its interface, register applicability and timing are not live-verified.

## Install

```bash
pip install qidian-modbus-library
```

Requires Python 3.14+ and `modbus-connection>=4.12.4,<5`. The example uses the optional
`tmodbus` transport (`pip install "modbus-connection[tmodbus]"`).

## Use

```python
import asyncio

from modbus_connection.tmodbus import ModbusConnection, ModbusSerialParams
from qidian_modbus_library import QidianSensorDevice


async def main() -> None:
    params = ModbusSerialParams(device="COM6", baudrate=9600, parity="N")
    connection = ModbusConnection(params)
    try:
        device = QidianSensorDevice(connection.for_unit(1))

        await device.async_update_settings()
        await device.async_update_state()

        print(device.state.value)  # primary value, from value_int and decimal_places
        print(device.state.value_int)  # signed int from 0x0004, without the scale
        print(device.state.value_float)  # additional float from 0x0016
        print(device.settings.unit, device.settings.range_full_raw)
    finally:
        await connection.close()


asyncio.run(main())
```

`QidianSensorDevice` owns nothing except the passed unit. The caller owns the connection and
chooses how often to call `async_update_state()` and `async_update_settings()`.

## Exposed values

### State

| Attribute | Source | Meaning |
|---|---|---|
| `state.value` | computed | Primary float value: `value_int / 10**settings.decimal_places` |
| `state.value_int` | `0x0004` | Signed 16-bit value without applying the decimal scale |
| `state.value_float` | `0x0016–0x0017` | Additional IEEE 754 float, big-endian ABCD |

`value_int` is already processed by the device: on the tested `HF-1` it is the rounded float
at the configured resolution and is clamped to zero for negative values. `value_float` is the
additional, more precise reading and keeps its sign. `state.value` follows `value_int`, not
`value_float`, so it has the same rounding and lower clamp as the integer reading.

`state.value` uses the latest `settings.decimal_places` (register `0x0003`). It is `None`
until both the integer reading and a valid decimal scale (0–4) have been read. Accessing the
property performs no I/O.

### Settings

`settings.address`, `baud_code`, `unit`, `decimal_places`, `range_zero_raw`,
`range_full_raw`, `zero_offset_raw` and `parity` expose the documented registers.
`settings.baudrate` maps the code to bit/s. `BaudCode`, `MeasurementUnit` and `Parity` are
available from the package root. Unknown enum codes decode to `None`; `decimal_places` is a
plain integer.

The `*_raw` fields are signed-16 diagnostics. The user-facing values
`range_zero`, `range_full` and `zero_offset` are computed as `raw / 10**decimal_places`.
They are `None` until the raw register and a valid decimal scale (0–4) have been read.

Every user-facing setting has an immutable `SettingSpec`:

```python
for spec in device.settings.setting_specs():
    print(spec.name, spec.address, spec.minimum, spec.maximum, spec.writable)

for spec in device.settings.writable_fields():
    print(spec.name, spec.minimum, spec.maximum)
```

`setting_specs()` describes eight fields: `address`, `baud_code`, `unit`, `decimal_places`,
`range_zero`, `range_full`, `zero_offset` and `parity`. The scaled descriptions use the read
`decimal_places` for `minimum`, `maximum` and `step`; those three values are `None` until the
scale is known. `writable_fields()` returns only `address`, `baud_code`, `zero_offset` and
`parity`, in register order. Raw fields are not part of the metadata or write API.

All fields are `None` before their first read. State reads use exactly two FC03 requests
(`0x0004` and `0x0016–0x0017`); Settings uses four (`0x0000–0x0003`, `0x0005–0x0006`,
`0x000C`, `0x0025`). Neither reads undocumented gaps.

## Writing parameters

There is no generic string-dispatched write. The four parameters have separate typed methods:

```python
from qidian_modbus_library import BaudCode, Parity

await device.settings.async_write_zero_offset(2.5)  # scaled value, read back once
await device.settings.async_write_address(2)  # one FC06, no read-back
await device.settings.async_write_baud_code(BaudCode.BPS_19200)
await device.settings.async_write_parity(Parity.ODD)
```

The library validates type and range before sending anything. Invalid values raise
`ValueError`. Writable limits are: address 1–255, baud code 0–7, parity 0–2 and offset
-32768 / 10**d … 32767 / 10**d, where `d` is the read `decimal_places`. Units, decimal places,
range registers and raw diagnostic fields are read-only.

`async_write_zero_offset()` sends FC06 and then performs one Settings readback. Its
argument is converted to the scaled raw register value and back for verification. The Settings
read must contain the corresponding `zero_offset_raw`; otherwise `WriteVerificationError` carries
`field="zero_offset"` and the requested and stored scaled values. It does not refresh State
automatically; call `async_update_state()` when you need the new reading.

Changing the address, baud code or parity changes the live link after the response. The
library does not alter the `ModbusUnit` or reconnect. The old device object is no longer
valid for communication; create a new one with a unit configured for the new link and call
`async_update_settings()` again. No combined FC16 batch is exposed: on `HF-1` FC16 changed
the address register but left the UART at the old speed and rejected the parity register.

`await device.async_save()` sends the explicit FC06 user-area save command (`0x000F = 0`).
It is never implied by a parameter write. Persistence across a power cycle requires the save
command to be sent over the new link after the last link change.

`await device.async_reset()` sends `0x0010 = 1`, which returns factory parameters and replaces
saved user values. The old object and its caches are no longer current; reconnect and create
a new device. The library does not assume specific factory link parameters.

## Errors

`modbus-connection` errors (timeouts, connection failures and Modbus exceptions) propagate
unchanged. The library's own errors derive from `QidianError`:

| Error | When |
|---|---|
| `WriteVerificationError` | FC06 was accepted but the offset read-back differs from the request |

`ValueError` is raised for invalid types or ranges before any frame is sent.

## Device documentation

Sources, extracted documentation, live observations and the unresolved questions are kept in
the repository:

- [Device facts](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/docs/qdy30a/DEVICE-FACTS.md)
- [Research log](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/docs/qdy30a/RESEARCH-LOG.md)
- [Bench test plan](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/docs/qdy30a/BENCH-PLAN.md)
- [Manufacturer sources and checksums](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/docs/qdy30a/sources/README.md)
- [Probe scripts](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/docs/qdy30a/probes/README.md)
- [Changelog](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/CHANGELOG.md)

| QDY30A-HF | QDY30A-B |
|---|---|
| <img src="https://raw.githubusercontent.com/sergeyastakhov/qidian-modbus-library/main/docs/qdy30a/images/qdy30a-hf.png" width="360" alt="QDY30A-HF, light body and white cable"> | <img src="https://raw.githubusercontent.com/sergeyastakhov/qidian-modbus-library/main/docs/qdy30a/images/qdy30a-b.png" width="360" alt="QDY30A-B, metal body and black cable"> |

The photographs were supplied by the project owner and show the two housings; they do not
establish the wiring or firmware of a particular unit.

## Development

```bash
pip install -e ".[test]"
ruff format --check .
ruff check .
mypy src
pytest --cov=qidian_modbus_library --cov-report=term-missing
```

Tests use the in-memory backend of `modbus-connection`; no hardware or Home Assistant is
required. CI also derives the lower and latest `modbus-connection` test versions from
`pyproject.toml`.

## Author

Sergey Astakhov — [sergeyastakhov@mail.ru](mailto:sergeyastakhov@mail.ru),
[github.com/sergeyastakhov](https://github.com/sergeyastakhov).

Source and issues: <https://github.com/sergeyastakhov/qidian-modbus-library>. MIT licensed.
