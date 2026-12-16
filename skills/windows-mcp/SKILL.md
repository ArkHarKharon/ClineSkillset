---
name: windows-mcp
description: Управляет Windows через GUI — скриншоты, UI-дерево, клики, ввод, контекстные меню, окна, приложения, буфер обмена. Использовать, когда задачу нельзя решить встроенными файлами и терминалом Cline: нажать кнопку, пройти мастер, проверить интерфейс, создать файл через контекстное меню, выполнить сценарий в стороннем приложении.
---

> **Среда.** Навык общий для Cline и DSH; источник — `ClineSkillset/skills/windows-mcp`.
> В DSH каталог доступен как `~/.agents/skills/windows-mcp`, в Cline — `~/.cline/skills/windows-mcp`
> (если установлена ссылка). Ниже пути к `.exe` даны для Windows и Python 3.14 из python.org.

# windows-mcp — управление Windows через GUI

Windows-MCP — MCP-сервер, который даёт агенту управление рабочим столом Windows:
скриншоты, UI-дерево, клики, клавиатура, окна и приложения, буфер обмена,
а также PowerShell, файлы, процессы, реестр и уведомления.

**Когда использовать:** задача требует именно GUI — нажать кнопку, выбрать пункт
меню, заполнить форму, пройти мастер, проверить, как выглядит окно, создать объект
через контекстное меню, поработать в приложении без CLI/API.

**Когда не использовать:** чтение/запись файлов, поиск по коду, запуск команд и тестов
делаются встроенными инструментами Cline (`read_files`, `editor`, `run_commands`,
`search_codebase`) — это быстрее и безопаснее. Инструменты Windows-MCP `PowerShell`,
`FileSystem`, `Registry` — только когда GUI-сценарий без них не выполнить.

## Установка и подключение

Требования: Windows 10/11, Python 3.14+ (windows-mcp 0.9.1), `pip`.

```powershell
python -m pip install windows-mcp
$exe = "$env:APPDATA\Python\Python314\Scripts\windows-mcp.exe"
& $exe --help        # команды: serve, install, uninstall, auth
& $exe serve --help  # транспорт, политика управления, фильтры инструментов
```

`Scripts` пользовательского Python часто **не в PATH** — в MCP-конфиге указывай
абсолютный путь к `windows-mcp.exe`.

Пример записи в `cline_mcp_settings.json`:

```json
{
  "mcpServers": {
    "windows-mcp": {
      "command": "C:\\Users\\<user>\\AppData\\Roaming\\Python\\Python314\\Scripts\\windows-mcp.exe",
      "args": ["serve", "--transport", "stdio"],
      "env": {
        "ANONYMIZED_TELEMETRY": "false",
        "PYTHONIOENCODING": "utf-8"
      },
      "timeout": 120,
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

- `autoApprove` оставляй **пустым**: каждое действие с GUI требует подтверждения.
- Телеметрия отключается `ANONYMIZED_TELEMETRY=false`.
- После правки конфига перезапусти окно/приложение Cline.
- Проверка: сервер отвечает на MCP `initialize` и `tools/list`; в windows-mcp 0.9.1 — 21 инструмент.

Полезные флаги `serve` (через `args`):

| Флаг | Зачем |
|---|---|
| `--transport stdio` | основной режим для Cline |
| `--control` / `--no-control` | защита ввода и индикатор управления (по умолчанию `--control`) |
| `--control-policy relaxed\|balanced\|strict` | насколько строго гейтить действия |
| `--tools Click,Type,Screenshot,Snapshot` | оставить только нужные инструменты |
| `--exclude-tools PowerShell,Registry` | убрать опасные инструменты |
| `--language auto` | описания и подсказки на языке Windows (по умолчанию `en`) |

## Инвентарь инструментов (0.9.1)

| Группа | Инструменты | Назначение |
|---|---|---|
| Диагностика | `ControlStatus`, `DisplayInventory` | готовность/политика управления; экраны, DPI, bounds, work_area |
| Наблюдение | `Screenshot`, `Snapshot`, `WaitFor`, `Scrape` | быстрый скриншот; скриншот + UI-дерево; ожидание условия; чтение веб-страницы |
| Ввод | `Click`, `Type`, `Scroll`, `Move`, `Shortcut`, `MultiSelect`, `MultiEdit`, `Clipboard` | клики, ввод, прокрутка, перетаскивание, горячие клавиши, массовые действия, буфер |
| Окна и приложения | `App`, `Process`, `Notification` | запуск/фокус/размер окна; список и завершение процессов; тосты |
| Система | `PowerShell`, `FileSystem`, `Registry` | команды, файлы, реестр (использовать только при необходимости) |
| Пауза | `Wait` | явная задержка, если `WaitFor` не подходит |

## Наблюдение за экраном

1. `ControlStatus` → `state: ready`, `policy`, `ui_busy`. Если идёт чужая работа с UI — подожди.
2. `DisplayInventory` → координаты и `work_area`. На 1920×1080 скриншот обычно 1:1,
   но при масштабировании проверяй `scale`/`bounds`.
3. Для быстрого взгляда — `Screenshot`; он **не строит UI-дерево** и работает быстрее.
4. Для поиска элементов и координат — `Snapshot` (UI-дерево с `[#N]`, координатами,
   `[action: click]`, `[focused]`, `[selected]`).
5. Если картинка не видна в чате (пришла base64-строкой), сохрани её:
   `Screenshot(save_path="C:\\...\\step.png")`, затем прочитай PNG через `read_files`.
6. `Snapshot` на загромождённом рабочем столе даёт огромное дерево — используй
   `Screenshot` для визуальной проверки или `region=[left, top, right, bottom]`,
   чтобы ограничить область.

**Координаты** — абсолютные пиксели виртуального рабочего стола. Метки `[#N]`
перенумеровываются при каждом `Snapshot`: не кэшируй их между вызовами, бери свежий
снимок перед кликом. Координата `loc=[x, y]` надёжнее, если окно не двигалось.

## Ввод и клики

- `Click(loc=[x, y], button="left"|"right"|"middle", clicks=1|2)` — клик по координатам.
- `Type(text=..., loc=[x, y], clear=true, press_enter=true, caret_position="start|end|idle")` —
  ввод текста. **`loc` или `label` обязателен**, иначе ошибка `Either loc or label must be provided`.
  `clear=true` очищает поле через Ctrl+Home, Ctrl+Shift+End, Backspace — в том числе
  скрытое расширение файла при переименовании (см. ловушку ниже).
- `Shortcut("win+d")`, `Shortcut("f2")`, `Shortcut("ctrl+s")` — горячие клавиши.
- `WaitFor(condition="text_exists|active_window|element_exists|element_enabled|focused_element", ...)` —
  ждать появления текста/окна/элемента вместо слепого `Wait`.
- После действия, меняющего UI, делай `Screenshot`/`Snapshot` или `WaitFor`, а не
  предполагай результат.

## Проверенный сценарий: создать .txt через контекстное меню

1. `Shortcut("win+d")` — показать рабочий стол. Сделай `Screenshot(save_path=...png)`
   и посмотри PNG через `read_files`, чтобы выбрать свободное место.
2. `Click(loc=[x, y], button="right")` — открыть контекстное меню.
   `Snapshot(use_vision=false, use_ui_tree=true)` → в окне `"Контекст"` найти пункт `"Создать"`.
3. `Click` по `"Создать"` → снова `Snapshot` → в подменю выбрать `"Текстовый документ"`.
   На английской Windows это `"Text Document"` / `"New Text Document"` — ориентируйся
   на UI-дерево, а не на заученные координаты.
4. `Click` по пункту → Проводник создаёт файл и сам открывает поле переименования.
5. `Type(loc=[x, y], text="windows-mcp-test.txt", clear=true, press_enter=true)`.
   Указывай **полное имя с расширением**, если в Проводнике видны расширения:
   `clear=true` выделяет и удаляет в том числе `.txt`, а ввод имени без него
   вызывает предупреждение о смене расширения.
6. Если появился диалог «переименование: После изменения расширения этот файл
   может оказаться недоступным…» — нажми **«Нет»** (`Snapshot` → кнопка `"Нет"`),
   затем `Shortcut("f2")` и снова введи полное имя с `.txt`.
7. Проверь результат файловыми средствами:
   ```powershell
   $d = [Environment]::GetFolderPath('Desktop')
   Get-ChildItem -LiteralPath $d -Filter 'windows-mcp-test*'
   ```
   Рабочий стол может быть перенаправлен (OneDrive, политика) — не хардкодь
   `%USERPROFILE%\Desktop`.
8. Верни окна в исходное состояние: `Shortcut("win+d")`.

## Окна и приложения

- `App(mode="launch", name="...")` — запуск по имени из меню «Пуск».
- `App(mode="launch_executable", executable="C:\\...\\app.exe", args=[...], cwd="...")` —
  строгий запуск конкретного `.exe`.
- `App(mode="switch", name="...")` — переключить фокус; `App(mode="resize", ...)` —
  размер/позиция окна.
- После запуска жди `WaitFor(condition="active_window", window_name="...")`,
  затем снимай `Snapshot`.
- `Process(mode="list"|"kill")` — диагностика и остановка процессов; `kill` —
  только после явного подтверждения пользователя.
- Если после `win+d` окно не вернулось — `win+d` ещё раз или `App(mode="switch")`.

## Безопасность и гигиена

- `autoApprove: []`; не добавляй в авто-одобрение клики, ввод, `PowerShell`, `Registry`.
- Удаление файлов, завершение процессов, правка реестра, перезагрузка — только после
  явного подтверждения пользователя.
- Не вводить пароли, токены и платёжные данные в GUI без отдельной просьбы;
  не цитировать секреты в чат.
- Скриншоты могут содержать приватные данные: сохраняй в `%TEMP%`, не коммить,
  по возможности ограничивай `region`.
- Не оставляй рабочий стол в изменённом состоянии: закрой меню (`Esc`), диалоги,
  верни свёрнутые окна (`win+d`).
- Windows-MCP имеет полный доступ к системе. Сомневаешься в действии — сначала спроси.

## Диагностика

| Симптом | Причина | Решение |
|---|---|---|
| `Type: Either loc or label must be provided` | Не передана координата/метка | Передай `loc=[x, y]` или `label` из свежего `Snapshot` |
| `spawn ... ENOENT` / сервер не стартует | `windows-mcp.exe` не в PATH | Абсолютный путь в `command`; проверь `& $exe serve --help` |
| MCP-инструменты не появились в Cline | Окно не перечитало конфиг | Перезапусти Cline; проверь JSON и ключ `mcpServers.windows-mcp` |
| `Snapshot` вернул гигантский/обрезанный текст | Много окон и UI-элементов | `Screenshot` для визуала или `region=[l, t, r, b]`; сохранённый кэш читай через `read_files` диапазоном |
| Скриншот пришёл base64 и не виден | Картинка не отобразилась в чате | `save_path=...png` → `read_files` |
| Диалог «После изменения расширения…» | При переименовании стёрли `.txt` | Нажать «Нет» → `F2` → ввести полное имя с `.txt` |
| Файл создан, но не найден в `%USERPROFILE%\Desktop` | Рабочий стол перенаправлен | `[Environment]::GetFolderPath('Desktop')` |
| Клик не туда | Окно сдвинулось, метки `[#N]` перенумерованы | Свежий `Snapshot`/`Screenshot` перед кликом; `loc` вместо метки |
| UI не реагирует | `ui_busy`, строгая политика, фокус потерян | `ControlStatus`, `WaitFor`, `App switch`, `win+d` |
| Текст попал не туда | Забыли `clear=true` или нажали Enter не в том поле | Проверь `Snapshot`; `clear=true`; для длинных полей `caret_position="end"` |

## Чек-лист перед завершением GUI-задачи

1. Действие выполнено и видно в UI (`Screenshot`/`Snapshot`).
2. Результат подтверждён независимо: файл — через `FileSystem`/`PowerShell`/`read_files`,
   окно — скриншотом.
3. Меню и диалоги закрыты, окна возвращены (`win+d`).
4. Пользователю сообщены путь/имя результата и что именно изменилось на экране.



