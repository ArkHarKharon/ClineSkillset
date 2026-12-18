# ClineSkillset — правила и навыки Cline в одном репозитории

Переносимый комплект настроек Cline: **глобальные правила** и **навыки (skills)**.
Один `git pull` — и любое устройство получает те же правила и навыки, без ручного
копирования `.md` файлов по папкам. Правки, сделанные в интерфейсе Cline, сразу
попадают в рабочую копию репозитория и коммитятся обычным `git commit`.

## Что внутри

| Путь | Что это | Куда попадает на устройстве |
|---|---|---|
| `rules/01-memory-bank.md` | Правила ведения Memory Bank: поэтапное чтение, структура `index.md`, обновление | `<Documents>\Cline\Rules\` |
| `rules/02-modes-and-reports.md` | Режимы Plan / Act / Debug / Report, шаблон финального отчёта | `<Documents>\Cline\Rules\` |
| `rules/03-file-operations.md` | Запрет записи файлов через PowerShell, работа с `editor`, анти-фрагментация больших файлов | `<Documents>\Cline\Rules\` |
| `rules/04-skills-repo.md` | Комплект живёт в GitHub-репозитории ClineSkillset: где источник истины, порядок правки правила, добавление навыка, синхронизация и откат | `<Documents>\Cline\Rules\` |
| `skills/md-to-docx/` | Навык «Markdown → DOCX по методичке БНТУ»: конвертер, финализация, проверка | `~/.cline/skills/md-to-docx` |
| `skills/drawio-diagrams/` | Навык «диаграммы draw.io через MCP»: генератор XML, валидатор, MCP-клиент, рендер PNG | `~/.cline/skills/drawio-diagrams` |
| `skills/windows-mcp/` | Навык «GUI-управление Windows через Windows-MCP»: скриншоты, клики, ввод, окна, контекстные меню, безопасность и диагностика | `~/.cline/skills/windows-mcp` |
| `skills/cline-session-titles/` | Навык «имена сессий Cline Desktop»: аудит истории, схема `Проект · Тема`, массовое переименование штатной командой `cline history update`, бэкап и откат | `~/.cline/skills/cline-session-titles` |
| `templates/memory-bank/` | Стартовые `index.md`, `activeContext.md`, `plan.md` для нового проекта | копируются в проект вручную |
| `scripts/install.ps1` | Установка на Windows: связывает папки (junction) или копирует файлы | — |
| `scripts/install.sh` | То же для macOS / Linux (symlink или копирование) | — |

Правила Cline — это обычные Markdown-файлы, они читаются по алфавиту (числовые
префиксы задают порядок). Навыки — каталоги с обязательным `SKILL.md`, у которого
в YAML-frontmatter есть `name` (совпадает с именем каталога) и `description`
(по нему Cline решает, когда навык включать).

## Структура репозитория

```text
ClineSkillset/
├── README.md
├── .gitattributes
├── .gitignore
├── rules/
│   ├── 01-memory-bank.md
│   ├── 02-modes-and-reports.md
│   ├── 03-file-operations.md
│   └── 04-skills-repo.md
├── skills/
│   ├── md-to-docx/
│   │   ├── SKILL.md
│   │   └── scripts/
│   │       ├── convert_md_to_docx.py
│   │       ├── md_to_docx.py
│   │       ├── docx_finalize.py
│   │       ├── verify_docx.py
│   │       └── requirements.txt
│   ├── drawio-diagrams/
│   │   ├── SKILL.md
│   │   ├── examples/
│   │   │   ├── flowchart.xml
│   │   │   └── architecture.xml
│   │   └── scripts/
│   │       ├── drawio_xml.py
│   │       ├── drawio_mcp.py
│   │       └── render_mermaid_png.py
│   ├── windows-mcp/
│   │   └── SKILL.md
│   └── cline-session-titles/
│       ├── SKILL.md
│       └── scripts/
│           ├── session_audit.py
│           └── apply_titles.py
├── templates/
│   └── memory-bank/
│       ├── index.md
│       ├── activeContext.md
│       └── plan.md
└── scripts/
    ├── install.ps1
    └── install.sh
```

## Как работает синхронизация

Ключевая идея: **папки Cline — это ссылки на репозиторий**, а не копии.

| Режим | Что делает `install.ps1` | Когда выбирать |
|---|---|---|
| `Junction` (по умолчанию) | Папки `Documents\Cline\Rules` и `~\.cline\skills\<навык>` становятся junction-ссылками на каталог репозитория | Обычная работа: правка в Cline = правка в git |
| `Copy` | Файлы копируются в папки Cline; расхождения видно через `-Check` | Если ссылки не подходят (сетевая папка, бэкап-софт, политика ОС) |

Junction в Windows не требует прав администратора и прозрачно работает для Cline:
приложение видит обычные файлы. Симлинки на macOS/Linux — то же самое.

Итог: на каждом устройстве одна и та же схема:

```text
<Documents>\Cline\Rules  ──►  ClineSkillset\rules
~/.cline/skills/md-to-docx  ──►  ClineSkillset\skills\md-to-docx
~/.cline/skills/drawio-diagrams ──► ClineSkillset\skills\drawio-diagrams
```

Изменения идут в обе стороны: `git pull` обновляет правила на устройстве, а новая
правка правила в Cline сразу видна в `git status` → коммит и `git push`.


## Установка на новом устройстве

### 1. Клонировать репозиторий

Путь выбирайте постоянный — на него будут смотреть ссылки:

```powershell
cd "$env:USERPROFILE\Desktop\Code"      # или любой другой каталог
git clone git@github.com:ArkHarKharon/ClineSkillset.git
# без SSH-ключа: git clone https://github.com/ArkHarKharon/ClineSkillset.git
```

### 2. Прогнать установщик (Windows)

```powershell
# 1) Сначала посмотреть, что будет сделано, ничего не меняя:
powershell -ExecutionPolicy Bypass -File .\ClineSkillset\scripts\install.ps1 -Check

# 2) Установить (существующие папки Cline уходят в бэкап <имя>.bak-<дата>):
powershell -ExecutionPolicy Bypass -File .\ClineSkillset\scripts\install.ps1

# Вариант с копированием вместо ссылок:
powershell -ExecutionPolicy Bypass -File .\ClineSkillset\scripts\install.ps1 -Mode Copy
```

Скрипт делает ровно три вещи:

1. проверяет, что путь ведёт на этот репозиторий (есть `rules\` и `skills\`);
2. при необходимости переименовывает старые папки в `*.bak-ГГГГММДД-ЧЧММСС`;
3. создаёт `Documents\Cline\Rules` и `~\.cline\skills\<навык>` как ссылки на репозиторий.

Нестандартные пути (второй профиль, тестовая песочница) задаются параметрами
`-RulesTarget <путь>` и `-SkillsRoot <путь>` — по умолчанию это `Documents\Cline\Rules`
и `%USERPROFILE%\.cline\skills`.

После установки **перезапустите окно Cline** — правила и список навыков читаются
при старте. Проверка: `/` в чате показывает навыки, панель Rules — три правила.

macOS / Linux:

```bash
git clone git@github.com:ArkHarKharon/ClineSkillset.git
cd ClineSkillset
./scripts/install.sh --check     # предпросмотр
./scripts/install.sh             # симлинки
./scripts/install.sh --copy      # или копирование
```

### 3. Зависимости навыков (по требованию)

| Навык | Что нужно | Команда |
|---|---|---|
| `md-to-docx` | Python 3.10+, `python-docx` | `python -m pip install -r "%USERPROFILE%\.cline\skills\md-to-docx\scripts\requirements.txt"` |
| `drawio-diagrams` | Node.js ≥ 18 (`npx`); для PNG — Chrome/Edge | `python "%USERPROFILE%\.cline\skills\drawio-diagrams\scripts\drawio_mcp.py" tools` (должно быть 8 инструментов) |
| `windows-mcp` | Python 3.14+, пакет `windows-mcp`; MCP-сервер в `cline_mcp_settings.json` | `python -m pip install windows-mcp`; `"%APPDATA%\Python\Python314\Scripts\windows-mcp.exe" serve --help` |
| `cline-session-titles` | Python 3.10+ (только stdlib); `cline-cli.exe` из Cline Desktop | `& "$env:LOCALAPPDATA\Cline\cline-cli.exe" history --help` (должны быть `update`, `export`, `delete`) |

## Ежедневная работа

| Задача | Что делать |
|---|---|
| Новая правка правила/навыка | Править файл как обычно (через Cline или в репозитории) → `git add -A; git commit -m "..."; git push` |
| Обновить на другом устройстве | `cd ClineSkillset; git pull` — ссылки уже ведут в рабочий каталог; для навыков лучше перезапустить окно Cline |
| Проверить, что ссылки живы | `install.ps1 -Check` — покажет `OK` / `не ссылка` / `битая ссылка` / `расхождение файлов` |
| Откатиться на прежние файлы | `install.ps1 -Uninstall` — убирает ссылки и возвращает последний бэкап |
| Добавить новое правило | Положить файл в `rules\` с числовым префиксом (`04-...md`); при режиме `Copy` — ещё раз прогнать `install.ps1 -Mode Copy` |
| Добавить новый навык | Создать каталог `skills\<имя>\SKILL.md` с frontmatter `name: <имя>` и прогнать `install.ps1` — он создаст ссылку для нового каталога |

### Как писать SKILL.md

```markdown
---
name: my-skill
description: Одно-два предложения — что делает навык и когда его включать (до 1024 символов).
---

# My Skill

Подробная инструкция. Вспомогательные файлы — в `scripts/`, `docs/`, `templates/`.
```

`name` обязан совпадать с именем каталога, иначе навык не загрузится.

## Безопасность

В репозиторий попадает только то, что безопасно публиковать:

- **не коммитьте** `~/.cline/data/settings/providers.json`, `cline_mcp_settings.json`
  с локальными путями и ключами, `.env`, токены, файлы сессий;
- репозиторий можно держать приватным — установщик работает одинаково;
- после установки `git status` должен быть чистым: ссылки на папки git не индексирует,
  сам факт junction в коммит не попадает.

## Диагностика

| Симптом | Причина | Решение |
|---|---|---|
| Правила не появились в панели Rules | Окно Cline не перезапущено либо файлы лежат не в `Documents\Cline\Rules` | Перезапустить окно; `install.ps1 -Check` |
| Навык не виден в списке | Нет `SKILL.md`, нет frontmatter или `name` ≠ имя каталога | Проверить первые строки `SKILL.md` |
| `New-Item : требуется разрешение` | Пытались создать символическую ссылку без прав | Режим по умолчанию (junction) или `-Mode Copy` |
| Папка `Rules` пропала | Старая папка ушла в бэкап, ссылка не создалась | `install.ps1 -Uninstall`, затем повторить установку |
| `git status` показывает удаление всех правил | Новая машина, ссылки не созданы | Клонировать репозиторий и прогнать `install.ps1` |
| `-Check` пишет «расхождение файлов» (режим Copy) | Файлы Cline разошлись с репозиторием | `install.ps1 -Mode Copy` перезапишет; для обратного — сравнить и закоммитить |
| В `git status` мусор `__pycache__` | Навык запускали из репозитория | Уже в `.gitignore`; проверить `git clean -Xdn` перед удалением |

