# Tasks

## 1. Пакет и зависимость

- [x] 1.1 Поднять версию пакета до `0.1.0`, добавить
  `modbus-connection>=4.12.4,<5`, сохранить импортируемое имя `qidian_modbus_library` и
  проверить `python scripts/read_version.py` и сборку wheel
- [x] 1.2 Добавить в CI проверку нижней границы `modbus-connection`, извлекая её из
  `[project].dependencies` в `pyproject.toml`, и отдельную проверку последней версии в
  пределах объявленного диапазона без копирования версии в workflow; проверить, что оба
  прогона запускают unit-тесты

## 2. Регистры, перечисления и раскладки

- [x] 2.1 Описать адреса и перечисления `MeasurementUnit`, `BaudCode`, `Parity`;
  `Settings.decimal_places` оставить обычным целым числом. Тесты проверяют коды 17→cm,
  11→mHg, 4→19200, 1→O и неизвестные коды→`None`
  [spec:qidian-modbus-registers#Единицы, скорость и чётность декодируются явно]
- [x] 2.2 Реализовать `State`: `value_int` как signed int16 `0x0004`, `value_float` как
  big-endian float32 `0x0016–0x0017` и `value` как свойство
  `value_int / 10**settings.decimal_places`; тесты проверяют ABCD-байты, масштабы 0–4, ноль,
  отрицательный float, `NaN`→`None`, `value is None` без прочитанного масштаба и отсутствие
  сетевых запросов при доступе к `state.value`
  [spec:qidian-modbus-device#State и Settings обновляются раздельно]
  [spec:qidian-modbus-registers#State хранит отдельные value_int и value_float]
  [spec:qidian-modbus-registers#Основное value вычисляется из value_int и масштаба]
- [x] 2.3 Реализовать `Settings` с восемью полями, четырьмя явными диапазонами чтения и
  вычисляемыми `range_zero`, `range_full`, `zero_offset` из raw-полей и масштаба; тесты
  проверяют сырые и преобразованные значения, enum-декодирование, `decimal_places` как число и
  отсутствие чтения `0x0004`, `0x0007–0x000B`, `0x000D–0x0015`, `0x0018–0x0024`
  [spec:qidian-modbus-registers#Settings читаются из явно заданных регистров]
  [spec:qidian-modbus-registers#Масштабированные параметры считаются из raw-регистров]
- [x] 2.4 Реализовать `SettingSpec`, `setting_specs()` и `writable_fields()`; тесты проверяют
  неизменяемость, восемь пользовательских описаний, четыре записываемых имени, отсутствие
  raw-полей в metadata и пересчёт границ/шага по прочитанному `decimal_places`
  [spec:qidian-modbus-registers#Состав и неизменяемость метаданных]
  [spec:qidian-modbus-registers#Спецификации масштабируемых параметров следуют масштабу]

## 3. Объект устройства и чтение

- [x] 3.1 Реализовать `QidianSensorDevice(unit)` с `state` и `settings` без ввода-вывода в
  конструкторе; тест проверяет пустой журнал mock-юнита при создании, отсутствие импорта
  Home Assistant у пакета и отсутствие полей модели, прошивки и серийного номера
  [spec:qidian-modbus-device#Объект использует переданный ModbusUnit]
  [spec:qidian-modbus-registers#Модель и прошивка не угадываются]
- [x] 3.2 Реализовать `async_update_state()` и `async_update_settings()` через
  `Component.async_update()` без `UpdateReport`; тесты проверяют точные планы из двух и
  четырёх FC03-чтений, значения `None` до первого чтения, сохранение настоящего нуля и то, что
  Modbus-исключение выходит из вызова
  [spec:qidian-modbus-device#State и Settings обновляются раздельно]
  [spec:qidian-modbus-device#Значения отсутствуют до первого чтения]
- [x] 3.3 Реализовать публичные ошибки `QidianError` и
  `WriteVerificationError(field, requested, stored)` с наследованием; тесты подтверждают
  атрибуты ошибки, что `WriteVerificationError` ловится как `QidianError`, а таймаут и
  Modbus-исключение `modbus-connection` выходят наружу без обёртки
  [spec:qidian-modbus-device#Ошибки обмена не маскируются]
  [spec:qidian-modbus-device#Ошибки библиотеки образуют отдельную иерархию]
- [x] 3.4 Проверить унаследованный `async_read_raw(("state", "settings"))`; тест сверяет
  наличие адресов `0x0004`, `0x0016`, `0x0017`, `0x0000–0x0003`, `0x0005`, `0x0006`, `0x000C`
  и `0x0025` в снимке
  [spec:qidian-modbus-device#Сырые регистры доступны для диагностики]

## 4. Запись, сохранение и сброс

- [x] 4.1 Реализовать `Settings.async_write_zero_offset(value: float)`: проверку типа,
  масштаба и диапазона до шины, обратное преобразование в raw, запись `0x000C` через FC06 и
  одно обратное чтение Settings; тесты покрывают разные масштабы, успех,
  `WriteVerificationError(field="zero_offset", requested, stored)`, отсутствие запросов при
  неверных значениях и отсутствие общего `async_write` у `Settings`
  [spec:qidian-modbus-registers#Неверное значение не доходит до шины]
  [spec:qidian-modbus-registers#Запись смещения подтверждается чтением]
- [x] 4.2 Реализовать типизированные `async_write_address(address: int)`,
  `async_write_baud_code(code: BaudCode)` и `async_write_parity(parity: Parity)` отдельными
  FC06 без подтверждающего чтения; тесты проверяют неверные значения и типы до шины, одну
  запись на параметр, отсутствие чтений после неё, неизменность переданного `ModbusUnit` и
  чтение новых параметров через новый объект с новым юнитом
  [spec:qidian-modbus-registers#Параметры связи не подтверждаются чтением]
- [x] 4.3 Реализовать `QidianSensorDevice.async_save()` и `async_reset()`; тесты проверяют
  ровно одну запись `0x000F = 0` и `0x0010 = 1`, отсутствие любых других запросов
  (включая подтверждающие чтения), отсутствие неявного сохранения, неизменность юнита и
  проброс ошибки при неудачной записи
  [spec:qidian-modbus-device#Сохранение пользовательской области]
  [spec:qidian-modbus-device#Сброс к заводским параметрам]
- [x] 4.4 Закрепить инвариант обмена тестом: все чтения используют FC03, все записи — FC06,
  нет FC01/FC04/FC16, broadcast и обращений к недокументированным адресам
  [spec:qidian-modbus-registers#Обмен использует только FC03 и FC06]

## 5. Документация и готовность выпуска

- [x] 5.1 Заменить в README статус скелета на описание установки и публичного API с примерами
  чтения, записи смещения, смены параметров связи, сохранения и сброса; сохранить абсолютные
  ссылки, явно указать, что живьём проверен HF-1, а не QDY30A-B, и проверить
  `python scripts/check_readme_links.py`
  [spec:qidian-modbus-device#Имя дистрибутива, импорт и версия]
- [x] 5.2 Дописать `CHANGELOG.md` для 0.1.0 и убедиться, что README, `pyproject.toml` и
  `__version__` называют одну версию; проверить `python scripts/read_version.py`
- [x] 5.3 Прогнать полный набор: `ruff format --check .`, `ruff check .`, `mypy src`,
  `pytest --cov=qidian_modbus_library --cov-report=term-missing --cov-fail-under=95`,
  `python -m build --no-isolation` и импорт установленного wheel; приложить результаты
- [x] 5.4 Проверить отсутствие изменений вне библиотеки и что документация не выдаёт
  QDY30A-B за живьём проверенный и не обещает недокументированные функции; зафиксировать
  результат в отчёте задачи

## Workflow follow-up

- После утверждения и реализации отдельным решением владельца: проверить выпуск, тег и
  публикацию; архивировать change в `openspec/specs/`.
- Отдельная будущая задача вне этого change: живая проверка QDY30A-B и физического уровня.
