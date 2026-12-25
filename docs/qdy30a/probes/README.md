# Скрипты исследования Qidian QDY30A

## `qidian_ro_probe.py`

Независимый read-only опросчик Modbus RTU для первого стендового исследования. Не импортирует
Home Assistant или `modbus-connection`; работает через pyserial.

В коде разрешены только функции `0x03` (read holding) и `0x04` (read input). Запись, reset,
broadcast и сканирование адресов/скоростей отсутствуют. Скрипт не знает, где на шине другие
устройства, поэтому перед запуском нужно убедиться, что COM-порт свободен и на шине один
мастер.

Запуск (из корня рабочей области):

```powershell
python libraries\qidian-modbus-library\docs\qdy30a\probes\qidian_ro_probe.py single `
  --port COM6 --slave 1 --baud 9600 --parity N --timeout 0.5 `
  --fc 3 --register 0x0000 --count 1 --session check --log-dir .scratch\qidian-live
```

Полный снимок документированных регистров одной функцией:

```powershell
python libraries\qidian-modbus-library\docs\qdy30a\probes\qidian_ro_probe.py snapshot `
  --port COM6 --slave 1 --baud 9600 --parity N --fc 3 `
  --session snapshot-fc03 --log-dir .scratch\qidian-live
```

Серия чтений одного регистра:

```powershell
python libraries\qidian-modbus-library\docs\qdy30a\probes\qidian_ro_probe.py sample `
  --port COM6 --slave 1 --baud 9600 --parity N --fc 3 `
  --register 0x0004 --count 1 --samples 20 --interval-ms 200 `
  --session pv-20 --log-dir .scratch\qidian-live
```

Каждый запуск создаёт `*.meta.json` и `*.jsonl` в `--log-dir`. В JSONL пишется кадр запроса и
ответа hex, время ответа, CRC/адрес/длина и разобранные слова. Для `0x0016` дополнительно
показываются варианты float ABCD/CDAB/DCBA: это диагностические кандидаты, а не выбор формата.

Результаты первых сеансов 2026-12-25 — в [`../RESEARCH-LOG.md`](../RESEARCH-LOG.md), сырые
журналы — в [`captures/`](captures/). Негативные опыты `FC01` и незанятого адреса выполнялись
одноразовыми скриптами и в этот read-only инструмент не входят.

## `qidian_write_probe.py`

Одна запись `FC06` в пользовательский регистр. **Инструмент меняет работающий прибор.** Он
разрешает только `0x0000` (адрес), `0x0001` (скорость), `0x0025` (чётность) и `0x000C`
(смещение нуля); запись калибровки, `0x000F`, `0x0010` и broadcast отклоняются. Скрипт не
восстанавливает настройки автоматически: перед изменением адреса/скорости/чётности нужно
заранее знать новое значение, уметь открыть порт с ним и вернуть исходное значение, иначе
связь можно потерять до перезапуска питания.

```powershell
python libraries\qidian-modbus-library\docs\qdy30a\probes\qidian_write_probe.py `
  --port COM6 --slave 1 --baud 9600 --parity N `
  --register 0x000C --value 10 `
  --session offset-10 --log-dir .scratch\qidian-write
```

Успешный `FC06` в этом приборе возвращает точное эхо запроса. Для смены скорости или чётности
после эха нужно открыть порт с новым значением; для смены адреса — обращаться к новому адресу.
Скрипт пишет в JSONL запрос, ответ, проверку CRC, эха и времени.

Примеры и результаты контролируемых записей — в `captures/2026-12-25-hf-1-control/` и
[`../RESEARCH-LOG.md`](../RESEARCH-LOG.md), раздел 3.

## `qidian_save_probe.py`

Отправляет только команду сохранения пользовательской области: `FC06`, регистр `0x000F`,
значение `0`. Требует явного запуска; сам ничего не сохраняет автоматически.

```powershell
python libraries\qidian-modbus-library\docs\qdy30a\probes\qidian_save_probe.py `
  --port COM6 --slave 2 --baud 19200 --parity O `
  --session save-after-change --log-dir .scratch\qidian-save
```

Сохранение нужно отправлять уже с теми адресом/скоростью/чётностью, которые должны остаться
после перезапуска питания. Проверено: без этой команды изменения четырёх пользовательских
параметров теряются после выключения питания; после неё — сохраняются.

## `qidian_reset_probe.py`

Отправляет только команду возврата заводских параметров: `FC06`, регистр `0x0010`,
значение `1`. **Команда стирает сохранённую пользовательскую конфигурацию.**

```powershell
python libraries\qidian-modbus-library\docs\qdy30a\probes\qidian_reset_probe.py `
  --port COM6 --slave 1 --baud 9600 --parity N `
  --session reset-to-factory --log-dir .scratch\qidian-reset
```

После сброса нужно заново определить параметры связи: они возвращаются к заводским. На
проверенном `HF-1` это адрес 1, 9600, N, смещение 0. Результаты всех перезапусков питания —
в `captures/2026-12-25-hf-1-save-reset/` и [`../RESEARCH-LOG.md`](../RESEARCH-LOG.md), раздел 4.

## `qidian_fc16_probe.py`

Исследовательский зонд `FC16` (`0x10`) для параметров линии. Разрешены только диапазоны
`0x0000` (адрес отдельно или вместе с кодом скорости), `0x0001` (код скорости отдельно) и
`0x0025` (чётность отдельно); запись промежутков, калибровки, `0x000F` и `0x0010` отклоняется.
**Инструмент не восстанавливает настройки автоматически и не является рекомендуемой записью.**
После изменения адреса или скорости проверку выполняйте через новое соединение.

```powershell
python libraries\qidian-modbus-library\docs\qdy30a\probes\qidian_fc16_probe.py `
  --port COM6 --slave 1 --baud 9600 --parity N `
  --start 0x0000 --values 1 3 `
  --session fc16-noop --log-dir .scratch\qidian-fc16
```

Проверка на `HF-1` 2026-12-26: запись адреса и кода скорости одним `FC16` принята, но
переключила только адрес; регистр кода скорости читался как 4, а фактическая скорость UART
осталась 9600. Запись чётности через `FC16` дважды получила восьмибайтный ответ `0x90` и не
изменила регистр. Поэтому пакетный метод в библиотеку не добавлен. Подробности и сырые кадры — в
[`../RESEARCH-LOG.md`](../RESEARCH-LOG.md), раздел 5, и
[`captures/2026-12-26-hf-1-fc16/`](captures/2026-12-26-hf-1-fc16/).
