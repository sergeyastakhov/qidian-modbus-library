# qidian-modbus-registers Specification

## Purpose

Документированная карта Qidian QDY30A в терминах типизированных полей библиотеки: какие
значения читаются и как декодируются, какие четыре пользовательских параметра можно писать,
как проверяются их границы и чем подтверждается запись.

## Requirements

### Requirement: Settings читаются из явно заданных регистров

`Settings` SHALL читать `0x0000` (`address`), `0x0001` (`baud_code`), `0x0002` (`unit`),
`0x0003` (`decimal_places`), `0x0005` (`range_zero_raw`), `0x0006` (`range_full_raw`),
`0x000C` (`zero_offset_raw`) и `0x0025` (`parity`). Других полей Settings и чтений адресов
вне этой карты быть не должно.

#### Scenario: Значения Settings после чтения

- **WHEN** регистры содержат адрес 1, код скорости 3, единицу 17, запятую 1, границы 0 и
  5000, смещение 0 и чётность 0
- **THEN** `settings.address` = 1, `settings.baudrate` = 9600, `settings.unit` =
  `MeasurementUnit.CM`, `settings.decimal_places` = 1, `settings.range_zero_raw` = 0,
  `settings.range_full_raw` = 5000, `settings.zero_offset_raw` = 0, `settings.parity` = `Parity.NONE`

#### Scenario: Промежутки не входят в Settings

- **WHEN** вызывающая сторона запрашивает обновление Settings
- **THEN** библиотека не читает `0x0004`, `0x0007–0x000B`, `0x000D–0x0015` и `0x0018–0x0024`

### Requirement: State хранит отдельные value_int и value_float

`State.value_int` SHALL декодировать `0x0004` как signed int16 без применения масштаба.
`State.value_float` SHALL декодировать `0x0016–0x0017` как big-endian IEEE 754 float. `NaN`
во float даёт `None`, ноль остаётся числом. Оба поля MUST сохраняться отдельно; значение из
`0x0016` является дополнительным и MUST NOT использоваться для `State.value`.

#### Scenario: Целочисленное представление

- **WHEN** `0x0004` равно `0x0011`
- **THEN** `state.value_int` равно 17, а не 1.7; масштаб к этому полю не применяется

#### Scenario: Дополнительный big-endian float

- **WHEN** `0x0016–0x0017` содержат байты `3E C1 4B 66`
- **THEN** `state.value_float` приблизительно равно 0.377528

#### Scenario: Отрицательный float сохраняется отдельно

- **WHEN** `0x0016–0x0017` содержат `BF 1F 5A 4D`
- **THEN** `state.value_float` приблизительно равно −0.622472 и не заменяется на `None`

### Requirement: Основное value вычисляется из value_int и масштаба

`State.value` SHALL быть вычисляемым свойством: при доступе оно равно
`value_int / 10**settings.decimal_places` и возвращает float. Если `value_int` или
`settings.decimal_places` равно `None` либо масштаб вне 0–4, свойство MUST быть `None`.
`State.value` MUST NOT использовать `value_float` или выполнять запросы к шине.

#### Scenario: Основное значение из целого

- **WHEN** `value_int` равен 4, `settings.decimal_places` = 1, а
  `value_float` приблизительно равен 0.377528
- **THEN** `state.value` равно 0.4, а не 0.377528

#### Scenario: Другой масштаб

- **WHEN** `value_int` равен 1234, а `settings.decimal_places` = 2
- **THEN** `state.value` равно 12.34

#### Scenario: Нулевая запятая

- **WHEN** `value_int` равен 17, а `settings.decimal_places` = 0
- **THEN** `state.value` равно 17.0, а не `None`

#### Scenario: Отрицательный float не меняет основное значение

- **WHEN** `value_int` равен 0, `settings.decimal_places` = 1, а
  `value_float` приблизительно равен −0.622472
- **THEN** `state.value` равно 0.0, а `state.value_float` остаётся −0.622472

#### Scenario: Масштаб ещё неизвестен

- **WHEN** State прочитан, но Settings ещё не обновлялись
- **THEN** `state.value_int` уже имеет значение, а `state.value` равно `None`

### Requirement: Масштабированные параметры считаются из raw-регистров

`Settings.range_zero`, `range_full` и `zero_offset` SHALL быть вычисляемыми свойствами
`raw / 10**settings.decimal_places` и возвращать float. Если raw-слово или допустимый масштаб
0–4 не прочитаны, свойство MUST быть `None`. Диагностические `range_zero_raw`,
`range_full_raw`, `zero_offset_raw` SHALL оставаться доступными как signed int16 и MUST NOT
быть записываемыми.

#### Scenario: Масштабированные значения

- **WHEN** прочитаны `decimal_places = 2`, `range_zero_raw = 1234`, `range_full_raw = 5678`
  и `zero_offset_raw = -25`
- **THEN** `settings.range_zero` приблизительно равно 12.34, `settings.range_full` — 56.78,
  `settings.zero_offset` — −0.25; сырые поля сохраняют 1234, 5678 и −25

#### Scenario: Масштаб ещё неизвестен или недопустим

- **WHEN** `decimal_places` равно `None` или находится вне 0–4
- **THEN** `settings.range_zero`, `range_full` и `zero_offset` равны `None`

#### Scenario: Сырое поле только для чтения

- **WHEN** вызывающая сторона пытается записать `zero_offset_raw` через `Settings.write`
- **THEN** поднимается `AttributeError`, и в шину ничего не отправляется

### Requirement: Единицы, скорость и чётность декодируются явно

`Settings.unit` SHALL использовать `MeasurementUnit` с кодами 0–23, `settings.baud_code` —
`BaudCode` с кодами 0–7, `settings.parity` — `Parity` с кодами 0–2. Неизвестный код перечисления MUST
давать `None`. `settings.decimal_places` — обычное целое число из `0x0003`. Код 17 — сантиметры, а
фактическая чётность кода 1 — O, кода 2 — E. Код 11 трактуется как `MHG` (mHg, метры
ртутного столба) по аналогии с кодом 7 `mH2O`; на `HF-1` он не наблюдался.

#### Scenario: Известные коды полей

- **WHEN** прочитаны коды 17, 4, 1 и 1 для единицы, скорости, чётности и запятой
- **THEN** `settings.unit` = `MeasurementUnit.CM`, `settings.baudrate` = 19200,
  `settings.parity` = `Parity.ODD`, `settings.decimal_places` = 1

#### Scenario: Неизвестный код

- **WHEN** поле enum содержит код вне своего диапазона, например единица 99 или скорость 8
- **THEN** соответствующее типизированное поле равно `None`, а не подставляется ближайшая единица

### Requirement: Записываются четыре пользовательских параметра

Записываемыми SHALL быть только `address`, `baud_code`, `zero_offset` и `parity`. Их пишут
отдельные типизированные методы `async_write_address`, `async_write_baud_code`,
`async_write_zero_offset`, `async_write_parity`; общего `async_write(name, value)` нет.
Диагностические raw-поля, остальные поля и скрытые регистры недоступны для записи. Команды
`0x000F`/`0x0010` не поля Settings: только `async_save()`/`async_reset()` устройства.

#### Scenario: Разрешённые имена

- **WHEN** вызывающая сторона запрашивает `settings.writable_fields()`
- **THEN** в списке ровно четыре описания в порядке адресов: `address`, `baud_code`,
  `zero_offset`, `parity`

#### Scenario: Запись только для чтения

- **WHEN** вызывающая сторона ищет способ записать `unit`, `decimal_places`, `range_zero`,
  `range_full` или `zero_offset_raw`
- **THEN** для этих полей нет методов записи, а `Settings.async_write` отсутствует

#### Scenario: Нет общей записи по имени

- **WHEN** вызывающая сторона проверяет публичный API `Settings`
- **THEN** у него нет метода `async_write`, а запись возможна только через четыре названных
  типизированных метода

### Requirement: Состав и неизменяемость метаданных

`Settings.setting_specs()` SHALL возвращать восемь неизменяемых `SettingSpec` с полями
`name`, `address`, `minimum`, `maximum`, `step`, `unit`, `raw_minimum`, `raw_maximum`,
`integer`, `writable`: `address`, `baud_code`, `unit`, `decimal_places`, `range_zero`,
`range_full`, `zero_offset`, `parity`. Диагностические raw-поля MUST NOT входить в этот
список. `writable_fields()` возвращает только описания с признаком записи.

#### Scenario: Границы address

- **WHEN** получено описание `SettingSpec` для `address`
- **THEN** его адрес 0, минимум 1, максимум 255, шаг 1, сырые границы 1 и 255,
  признак записи истинен; изменение полей описания невозможно

#### Scenario: Состав описаний

- **WHEN** вызывающая сторона сравнивает `setting_specs()` и `writable_fields()`
- **THEN** первый список содержит восемь описаний, второй — четыре: `address`, `baud_code`,
  `zero_offset`, `parity`; `zero_offset_raw`, `range_zero_raw` и `range_full_raw` отсутствуют

### Requirement: Спецификации масштабируемых параметров следуют масштабу

Для `range_zero`, `range_full` и `zero_offset` `minimum` SHALL быть
`raw_minimum / 10**decimal_places`, `maximum` — `raw_maximum / 10**decimal_places`, `step` —
`1 / 10**decimal_places`, при `raw_minimum = -32768`, `raw_maximum = 32767`, `integer = False`.
Пока `decimal_places` не прочитан или вне 0–4, эти три поля MUST быть `None`.

#### Scenario: Прочитан масштаб 1

- **WHEN** `settings.decimal_places` равно 1
- **THEN** у `range_zero`, `range_full` и `zero_offset` минимум равен −3276.8, максимум
  3276.7, шаг 0.1, сырые границы −32768 и 32767; признак записи истинен только у `zero_offset`

#### Scenario: Прочитан масштаб 2

- **WHEN** `settings.decimal_places` равно 2
- **THEN** минимум равен −327.68, максимум 327.67, шаг 0.01

#### Scenario: Масштаб не прочитан

- **WHEN** `settings.decimal_places` равно `None` или код вне 0–4
- **THEN** минимум, максимум и шаг этих описаний равны `None`, а `integer` равно `False`

### Requirement: Неверное значение не доходит до шины

Проверка значения SHALL выполняться до `FC06`. `address` вне 1…255, `baud_code` вне 0…7,
`parity` вне 0…2, `zero_offset` вне диапазона, заданного масштабом, отсутствие допустимого
масштаба, нечисловое значение или `NaN`/бесконечность MUST приводить к `ValueError` и
отсутствию записи.

#### Scenario: Границы неверны

- **WHEN** при масштабе 1 пишутся адрес 0, адрес 256, код скорости 8, смещение −3276.9 или
  3276.8
- **THEN** поднимается `ValueError`, а среди событий mock-юнита нет ни одной записи

#### Scenario: Неверный тип

- **WHEN** вызывающая сторона передаёт строку, логическое значение, `NaN` или бесконечность
- **THEN** поднимается `ValueError`, и в mock-юнит не уходит ни одного запроса

#### Scenario: Масштаб не прочитан

- **WHEN** вызывающая сторона пишет смещение до `async_update_settings()`
- **THEN** поднимается `ValueError`, и в шину не уходит ни одного запроса

### Requirement: Запись смещения подтверждается чтением

`async_write_zero_offset(value)` SHALL принимать значение в единице измерения с масштабом
`settings.decimal_places`, приводить к шагу `10**-d` и писать в `0x000C` signed int16
`round(value × 10**d)` одной FC06. Затем следует ровно одно чтение Settings через FC03, без
повторов и пауз. При расхождении MUST подниматься `WriteVerificationError` с полем
`zero_offset` и запрошенным/фактическим значениями.

#### Scenario: Смещение сохранилось

- **WHEN** при масштабе 1 устройство принимает запись 2.5 и возвращает raw 25 при чтении
- **THEN** вызов завершается успешно, `settings.zero_offset_raw` равно 25, а
  `settings.zero_offset` равно 2.5

#### Scenario: Другой масштаб преобразуется обратно

- **WHEN** при масштабе 2 записывается 12.34
- **THEN** в `0x000C` уходит raw 1234, а `settings.zero_offset` равно 12.34

#### Scenario: Устройство вернуло другое значение

- **WHEN** после записи 2.5 при масштабе 1 чтение `0x000C` возвращает raw 24
- **THEN** поднимается `WriteVerificationError` с полем `zero_offset`, запрошенным 2.5 и
  фактическим 2.4; кеш настройки не выдаётся за подтверждённый

### Requirement: Параметры связи не подтверждаются чтением

`async_write_address(address)`, `async_write_baud_code(code)` и `async_write_parity(parity)`
SHALL отправлять ровно одну запись FC06 в свой регистр. После принятого ответа библиотека
MUST NOT читать подтверждение, менять `ModbusUnit` или отправлять дополнительные кадры. Старый
объект и его кеш MUST NOT использоваться как текущие; вызывающая сторона создаёт новый
`QidianSensorDevice` с юнитом для новых параметров связи.

#### Scenario: Смена адреса

- **WHEN** вызывается `async_write_address(2)`
- **THEN** уходит одна запись FC06 `0x0000 = 2`, других запросов после неё нет

#### Scenario: Смена скорости и чётности

- **WHEN** вызываются `async_write_baud_code(BaudCode.BPS_19200)` и
  `async_write_parity(Parity.ODD)`
- **THEN** уходят две отдельные записи FC06 в `0x0001` и `0x0025`, без чтений после них

### Requirement: Обмен использует только FC03 и FC06

Чтение документированных регистров SHALL использовать `FC03`, запись — `FC06`. Библиотека
MUST NOT отправлять `FC01`, `FC04`, `FC16` или широковещательные кадры; она MUST NOT читать
или писать регистры вне документированной карты.

#### Scenario: Чтение и запись на mock-бэкенде

- **WHEN** выполняются обновления State/Settings, запись смещения и `async_save()`
- **THEN** в журнале операций есть только чтения FC03 и записи FC06 по разрешённым адресам

### Requirement: Модель и прошивка не угадываются

Библиотека SHALL NOT предоставлять поля модели, версии прошивки или серийного номера и MUST
NOT пытаться определить модель по значениям регистров. Контракт не различает QDY30A-HF и
QDY30A-B, но выбор исполнения и применимость карты к QDY30A-B остаются на вызывающей стороне.

#### Scenario: Нет идентификаторов модели

- **WHEN** вызывающая сторона осматривает публичный объект устройства после обновлений
- **THEN** у него нет атрибутов модели, версии прошивки или серийного номера
