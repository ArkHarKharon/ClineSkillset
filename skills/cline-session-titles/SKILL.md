---
name: cline-session-titles
description: Наводит порядок в именах (заголовках) сессий Cline Desktop — аудит истории (дубли, шаблонные имена вроде «Прочитай memory bank», обрезка на 120 символах, @файлы), план по схеме «Проект · Тема», массовое переименование штатной командой `cline history update` с бэкапом, проверкой целостности и откатом. Использовать, когда просят переименовать/почистить названия сессий Cline, найти где хранятся заголовки, или убедиться, что массовое переименование не сломало историю.
---

> **Среда.** Навык общий для Cline и DSH; источник — `ClineSkillset/skills/cline-session-titles`.
> Пути ниже даны для DSH; в Cline тот же каталог доступен по своему корню навыков.
> Перед запуском скриптов разверни путь: `$S = "$env:USERPROFILE\.agents\skills\cline-session-titles\scripts"`.

# cline-session-titles — порядок в именах сессий Cline Desktop

Имя сессии в Cline Desktop — это `metadata.title`: клиент автоматически берёт **первый промпт**
и обрезает его до **120 символов** (часто посреди слова, вместе с `@файлами`). Отсюда типичные
проблемы: десятки сессий «Прочитай memory bank», заголовки «GUI», «План», «Читай», дубли,
обрезанные хвосты. Навык приводит имена к виду `Проект · Тема`, делая это **штатной командой
клиента**, без ручной правки JSON и SQLite.

## Где что лежит

| Что | Путь (Windows) | Заметки |
|---|---|---|
| Сессии | `%USERPROFILE%\.cline\data\sessions\<id>\<id>.json` | рядом `<id>.messages.json` (транскрипт) и иногда `<id>.compaction.json`; у старых сессий каталог может не иметь префикса `session_` |
| Заголовок | `<id>.json` → `metadata.title` | там же `status`, `started_at`, `cwd`, `prompt` |
| БД сессий | `%USERPROFILE%\.cline\data\db\sessions.db` | таблица `sessions`: `metadata_json` (там же `title`), `updated_at`, `status_lock` |
| Поисковый индекс | `%USERPROFILE%\.cline\data\db\session-search.db` | `indexed_sessions.title` и FTS `session_search.title`; догоняет сам (фоновая переиндексация по `source_revision`) |
| CLI клиента | `%LOCALAPPDATA%\Cline\cline-cli.exe` | `cline history`, `cline history update --session-id <id> --title "<...>"`, `export`, `delete` |

## Золотое правило: только `cline history update`

```powershell
& "$env:LOCALAPPDATA\Cline\cline-cli.exe" history update --session-id <session_id> --title "Проект · Тема"
```

Что делает (проверено диффом до/после):
- меняет `metadata.title` в `<id>.json` и `metadata_json.title` в `sessions.db`;
- поднимает `updated_at` и `status_lock` (`+1`) — штатная оптимистичная блокировка;
- **не трогает** `status`, `<id>.messages.json`, `<id>.compaction.json`, `started_at`, `prompt`;
- поисковый индекс обновляется не мгновенно, а фоновым индексатором (обычно секунды–минуты) — это нормально.

Чего не делать:
- не править `*.json` и `sessions.db` руками — только CLI (он пишет несколько хранилищ согласованно);
- не рассчитывать на `--data-dir` у `history update` — команда его **игнорирует** и пишет в живой профиль;
- не переименовывать сессии со `status: "running"` (включая текущую): живой процесс может перезаписать
  метаданные. Их — после завершения, повторным запуском (скрипт идемпотентен);
- не запускать массовое переименование без `--dry-run` и без бэкапа (`apply_titles.py` делает его сам).

Порядок применения: **от старых сессий к новым, с паузой ≥ 1 с**. Тогда `updated_at` растёт вместе
с датой старта, и порядок в списке не поедет, даже если UI сортирует по `updated_at`
(`cline history` сортирует по `startedAt`).

## Рабочий процесс

### 1. Аудит

```powershell
$S = "$env:USERPROFILE\.agents\skills\cline-session-titles\scripts"
python -X utf8 "$S\session_audit.py"             # таблица всех сессий
python -X utf8 "$S\session_audit.py" --generic    # только подозрительные
python -X utf8 "$S\session_audit.py" --json --out audit.json
```

Флаги «грязи»: `пусто`, `обрезан(120)`, `@файл`, `шаблон` (фраза вида «Прочитай memory bank…»,
«Читай», «План», «GUI»…), `дубль xN`.

### 2. Контекст для неинформативных имён

Заголовок «Прочитай memory bank» не говорит, о чём сессия. Тема берётся из транскрипта:

```powershell
python -X utf8 "$S\session_audit.py" --details <session_id> [<session_id> ...]
python -X utf8 "$S\session_audit.py" --generic --details
```

Скрипт печатает первый промпт, последние сообщения пользователя и первые осмысленные ответы
ассистента (служебные `<hook_context>` и обёртки вырезаются).

### 3. План

Схема по умолчанию — `Проект · Тема`:
- **Проект** — короткое читаемое имя рабочей папки сессии (`cwd`): `DP_Template`, `CP_SYS`, `chat`,
  `Вова`, `Доклад 63`, `RiPOD_Lab6`. Для папок с невнятным именем («Новая папка») — осмысленный алиас
  (например, по теме работы);
- **Тема** — что реально делали (2–5 слов из контекста), без `@файлов` и обрезков;
- разделитель — ` · ` (пробел, средняя точка, пробел); длина до ~60 символов;
- одинаковые темы различать номером: `... (1/3)`, `... (2/3)`;
- уже осмысленные имена не переписывать по смыслу — просто добавить проект.

Форматы плана, которые понимает `apply_titles.py`:

```json
{"items": [{"id": "session_1792423802402_bl5jq", "started": "2026-10-19T15:30:02.420Z", "new_title": "lab2 · Обзор кода и MemoryBank"}]}
```

или проще (порядок — как в файле):

```json
[{"id": "session_1792423802402_bl5jq", "title": "lab2 · Обзор кода и MemoryBank"}]
```

или словарь `{"<session_id>": "<новый заголовок>"}`. Рядом с планом полезно держать `plan.md` —
таблицу «# | Дата | Статус | Было | Станет» для ревью.

### 4. Применение

```powershell
python -X utf8 "$S\apply_titles.py" titles.json --dry-run     # показать, что изменится
python -X utf8 "$S\apply_titles.py" titles.json               # применить (пауза 1.1 с, бэкап)
```

Что делает `apply_titles.py`:
- пропускает сессии, у которых заголовок уже целевой (идемпотентность: повторный запуск доберёт
  только те, что были `running` или появились позже);
- пропускает `running`, если не передан `--include-running`;
- вызывает `cline history update`, после каждого вызова перечитывает JSON и проверяет, что заголовок
  применился и JSON валиден;
- пишет бэкап старых заголовков в `titles-backup-apply-<stamp>.json` рядом с планом;
- печатает `summary[apply]: updated=… skipped=… failed=…`.

Полезные опции: `--delay 1.1`, `--cli <путь к cline-cli.exe>` (или переменная `CLINE_CLI`),
`--sessions-dir <каталог>`, `--backup-dir <каталог>`.

### 5. Проверка и откат

```powershell
# все сессии на месте и видны штатному CLI
& "$env:LOCALAPPDATA\Cline\cline-cli.exe" history --json --limit 300 | Out-File -Encoding utf8 hist.json
python -X utf8 "$S\apply_titles.py" titles.json --dry-run     # должно быть: всё skipped

# откат: вернуть старые заголовки из бэкапа
python -X utf8 "$S\apply_titles.py" --restore titles-backup-apply-<stamp>.json --dry-run
python -X utf8 "$S\apply_titles.py" --restore titles-backup-apply-<stamp>.json
```

Контрольные признаки, что ничего не сломалось (после массового применения):
- число каталогов в `sessions\` не изменилось, все `*.json` парсятся;
- `status` у всех сессий прежний;
- контрольные суммы `.messages.json` и `.compaction.json` не изменились (кроме сессий, которые прямо
  сейчас пишет клиент);
- `sessions.db`: строк столько же, заголовки в `metadata_json` совпадают с JSON-файлами;
- поисковый индекс (`indexed_sessions`) в течение пары минут догоняет новые имена.

## Грабли

| Симптом | Причина / что делать |
|---|---|
| `--data-dir <tmp>` не изолирует `history update` | Команда пишет в живой профиль; не тестируйте «на копии» — используйте `--dry-run` и откат |
| Заголовок применился, но потом «откатился» | Сессия была `running`, процесс перезаписал метаданные; повторите после завершения |
| В консоли вместо кириллицы `????` | Кодировка консоли; данные целы. Смотрите файл через Python (`-X utf8`) или `Get-Content -Encoding UTF8` |
| `json.load` падает с `UnicodeDecodeError: 0xff` | Вывод перенаправлен PowerShell-ом в UTF-16; используйте `| Out-File -Encoding utf8` или читайте файл с `encoding='utf-8-sig'` |
| `PermissionError ... session-search.db` | Индексатор пишет в БД; повторите чтение/копирование через секунду |
| Поиск показывает старые имена | Индекс ещё не переиндексирован; подождите или откройте список в UI |
| В списке UI старые имена | UI держит кэш — обновите список/перезапустите окно Cline |
| `cline-cli.exe` не найден | Укажите путь: `--cli "путь\cline-cli.exe"` или переменная `CLINE_CLI` |
| Сессии со статусом `failed`, хотя вчера были `running` | Реконсилятор клиента отметил их после закрытия/падения процесса — это не связано с переименованием; можно переименовывать |

## Скрипты

- `scripts/session_audit.py` — аудит истории: таблица, подозрительные имена, детали по сессии
  (`--details`), JSON-выгрузка (`--json --out`). Только чтение.
- `scripts/apply_titles.py` — применение плана через `cline history update`: `--dry-run`, бэкап,
  пропуск `running`, самопроверка после каждого шага, `--restore`.

Зависимостей нет — только Python 3.10+ (stdlib) и `cline-cli.exe` из Cline Desktop.

