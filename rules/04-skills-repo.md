# Комплект правил и навыков: репозиторий ClineSkillset

## 1. Источник истины

- Репозиторий: `https://github.com/ArkHarKharon/ClineSkillset`
  (SSH: `git@github.com:ArkHarKharon/ClineSkillset.git`).
- Рабочий клон: `C:\Users\ArkHarKharon\Desktop\Code\ClineSkillset`.
- Папки, которые читает Cline, — **ссылки (junction) на клон**:
  - `<Documents>\Cline\Rules` → `ClineSkillset\rules`;
  - `%USERPROFILE%\.cline\skills\<навык>` → `ClineSkillset\skills\<навык>`.

Следствия, которые нельзя игнорировать:

1. Отдельных копий правил и навыков не существует — правка файла в Cline и правка в клоне это одно и то же действие.
2. Любая правка правила или навыка **заканчивается коммитом и push**. Незакоммиченная правка на другом устройстве не появится.
3. Файл, созданный «рядом» (`~/.cline/skills/my-skill` без репозитория), при следующем `install.ps1` уйдёт в `*.bak-<дата>` и выпадет из комплекта.

## 2. Что лежит в репозитории

| Путь | Назначение |
|---|---|
| `rules/01-memory-bank.md` … `rules/04-skills-repo.md` | Глобальные правила Cline |
| `skills/<имя>/SKILL.md` + `scripts/` | Навыки; `name` во frontmatter совпадает с именем каталога |
| `templates/memory-bank/` | Шаблоны `index.md`, `activeContext.md`, `plan.md` для нового проекта |
| `scripts/install.ps1`, `scripts/install.sh` | Установка ссылок / копирование / проверка / откат |

## 3. Порядок правки правила

1. Править файл `rules/NN-*.md` в клоне репозитория.
2. Нумерованный префикс задаёт порядок чтения — не переименовывать без причины.
3. `git add -A`, `git commit -m "..."`, `git push`.
4. Перезапустить окно Cline, если менялась формулировка, на которую опираются решения.

Новое правило: файл `rules/NN-название.md`, затем `install.ps1 -Mode Copy` (в режиме ссылок новый файл виден сразу, без переустановки).

## 4. Порядок правки и добавления навыка

1. Каталог `skills\<имя>\` в клоне; обязателен `SKILL.md` с frontmatter:

   ```markdown
   ---
   name: <имя, точно как каталог>
   description: Что делает навык и когда его включать (до 1024 символов).
   ---
   ```

2. Вспомогательные файлы — только в подкаталогах `scripts/`, `docs/`, `templates/`; ссылаться на них относительными путями.
3. `install.ps1` — создаёт ссылку для нового каталога; проверить `install.ps1 -Check` (все `OK`).
4. Коммит и push; перезапустить окно Cline, чтобы навык появился в списке.

Навыки, использующие внешние инструменты, документируют их в `SKILL.md`: `md-to-docx` — `python-docx`, `drawio-diagrams` — Node.js ≥ 18 (`npx`) и Chrome/Edge для PNG, `cline-session-titles` — `cline-cli.exe` из Cline Desktop.

## 5. Другое устройство

1. `git clone git@github.com:ArkHarKharon/ClineSkillset.git`.
2. `powershell -ExecutionPolicy Bypass -File .\ClineSkillset\scripts\install.ps1` — ссылки на месте, старые папки уходят в бэкап.
3. Зависимости навыков — по таблице из `README.md`.
4. Дальше только `git pull` / `git push`.

## 6. Ограничения и откат

- **Не коммитить**: токены, `~/.cline/data/settings/*.json` с ключами, `.env`, сессии, `__pycache__`.
- Перед переустановкой ссылок проверять `install.ps1 -Check`, а не запускать установку «на всякий случай».
- Откат: `install.ps1 -Uninstall` — удаляет ссылки и возвращает последний `*.bak-<дата>`.

## 7. Диагностика

| Симптом | Что проверить |
|---|---|
| Правило не действует | Файл в `ClineSkillset\rules`? Окно Cline перезапущено? `install.ps1 -Check` |
| Навык не появился в списке | `SKILL.md` на месте, frontmatter валиден, `name` = имя каталога |
| `git status` чистый, а правка «пропала» | Правка сделана в бэкапе `*.bak-*`, а не в клоне |
| `-Check` показывает `STALE` | Ссылка ведёт на старый путь клона — `install.ps1` пересоздаст её |
| Правки на двух устройствах разошлись | `git pull --rebase`, конфликты решать в пользу репозитория |
