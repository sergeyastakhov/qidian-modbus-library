# Qidian Modbus Library

Work-in-progress Python library for the **Qidian QDY30A-HF** and **QDY30A-B**
submersible liquid-level sensors over Modbus RTU / RS485.

> **Status: repository skeleton.** The protocol API is not implemented yet and
> the package has not been released. This repository currently contains the
> device research, package metadata and CI scaffold.

## Documented hardware

| Model | Construction | Supply |
|---|---|---|
| QDY30A-HF | Anti-corrosion probe, PP body, PTFE cable | DC 10–32 V |
| QDY30A-B | Stainless-steel probe, 316L diaphragm | DC 12–32 V |

| QDY30A-HF | QDY30A-B |
|---|---|
| ![QDY30A-HF, light body and white cable](https://raw.githubusercontent.com/sergeyastakhov/qidian-modbus-library/main/docs/qdy30a/images/qdy30a-hf.png) | ![QDY30A-B, metal body and black cable](https://raw.githubusercontent.com/sergeyastakhov/qidian-modbus-library/main/docs/qdy30a/images/qdy30a-b.png) |

The photographs were supplied by the project owner and illustrate the two
housings. They do not establish the wiring or firmware of a particular unit.
Configuration details, register behaviour and unresolved questions are in the
device documentation linked below.

## Device documentation

- [Device facts](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/docs/qdy30a/DEVICE-FACTS.md)
- [Research log](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/docs/qdy30a/RESEARCH-LOG.md)
- [Bench test plan](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/docs/qdy30a/BENCH-PLAN.md)
- [Manufacturer sources and checksums](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/docs/qdy30a/sources/README.md)
- [Probe scripts](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/docs/qdy30a/probes/README.md)

## Planned scope

The first protocol contract is not written yet. The intended library will:

- accept a caller-owned `modbus-connection` unit and not open transport itself;
- remain independent of Home Assistant;
- expose typed readings and user-settable parameters through a documented API;
- be tested against the `modbus-connection` mock backend without physical devices.

The dependency selection, public API and first protocol specification will be
introduced together with the OpenSpec change for the implementation.

## Development

```bash
pip install -e ".[test]"
ruff format --check .
ruff check .
mypy src
pytest
```

The repository uses the `src/qidian_modbus_library` layout and Python 3.14+.

## Author

Sergey Astakhov — [sergeyastakhov@mail.ru](mailto:sergeyastakhov@mail.ru),
[github.com/sergeyastakhov](https://github.com/sergeyastakhov).

Source and issues: <https://github.com/sergeyastakhov/qidian-modbus-library>.
[MIT License](https://github.com/sergeyastakhov/qidian-modbus-library/blob/main/LICENSE).
