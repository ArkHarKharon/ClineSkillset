---
name: drawio-diagrams
description: Строит и правит диаграммы draw.io через официальный MCP-сервер @drawio/mcp (Mermaid, XML, CSV) — блок-схемы, архитектура, ER и sequence, оргструктуры. Проверяет XML валидатором до открытия, собирает .drawio, рендерит Mermaid в PNG с контролем кегля на странице. Использовать при любом запросе «нарисуй схему/диаграмму».
---

# drawio-diagrams — диаграммы через draw.io MCP

Строит и правит диаграммы draw.io из текстового описания: схемы процессов,
архитектуру, ER и sequence-диаграммы, оргструктуры. Работает через официальный
draw.io MCP-сервер `@drawio/mcp` (v1.13.1) — XML, Mermaid, CSV; диаграмма
открывается в редакторе draw.io в браузере.

Навык состоит из трёх частей:

1. **Правила генерации** — какой формат выбрать, как писать XML, как раскладывать.
2. **Проверка до открытия** — `scripts/drawio_xml.py check` ловит дефекты, из-за
   которых draw.io показывает пустой холст или обрезанные подписи.
3. **Файлы** — `pack` собирает `.drawio` для сдачи/коммита, `pages/get-page/set-page`
   правят существующие страницы.

## Быстрый старт

Если MCP-сервер подключён к Cline — вызывай инструменты напрямую:
`open_drawio_mermaid`, `open_drawio_xml`, `search_shapes`, …

Если не подключён (или нужен скрипт/CI) — тот же сервер запускается из навыка:

```powershell
$S = "$env:USERPROFILE\.cline\skills\drawio-diagrams\scripts"

# Mermaid: быстро и почти всегда достаточно
python "$S\drawio_mcp.py" open-mermaid schema.mmd --post-layout

# XML: точная раскладка, свои стили, контейнеры
python "$S\drawio_mcp.py" open-xml schema.xml --routing

# Сохранить рядом .drawio для сдачи
python "$S\drawio_xml.py" pack schema.xml schema.drawio --name "Схема 1"

# Картинка для документа (Mermaid → PNG, Chrome/Edge)
python "$S\render_mermaid_png.py" schema.mmd --scale 3
```

Требуется Node.js >= 18 (`npx`). Первый вызов скачивает пакет в кеш npm
(несколько секунд), последующие запускаются заметно быстрее.

## Подключение MCP в Cline (Windows)

Файл `%USERPROFILE%\.cline\data\settings\cline_mcp_settings.json`:

```json
{
  "mcpServers": {
    "drawio": {
      "command": "cmd",
      "args": ["/c", "npx", "-y", "@drawio/mcp"],
      "disabled": false,
      "autoApprove": [
        "open_drawio_mermaid",
        "open_drawio_xml",
        "open_drawio_csv",
        "get_drawio_reference",
        "search_shapes",
        "list_pages",
        "get_page"
      ]
    }
  }
}
```

Почему `cmd /c`: Cline запускает команду напрямую, без shell, а в Windows `npx`
— это `npx.cmd`; без обёртки получается `spawn npx ENOENT`. `set_page` в
`autoApprove` не добавлен намеренно: он перезаписывает файл.

После правки файла — перезагрузить окно Cline (MCP-серверы подхватываются при
старте). Проверка: `python "$S\drawio_mcp.py" tools` печатает 8 инструментов.

## Инструменты сервера (v1.13.1)

| Инструмент | Параметры | Что делает |
|---|---|---|
| `open_drawio_mermaid` | `content*`, `postLayout`=`elk`, `lightbox`, `dark` | Mermaid → редактируемая диаграмма draw.io. Основной путь для типовых схем |
| `open_drawio_xml` | `content*`, `postLayout`=`elk`, `direction`=`vertical`/`horizontal`, `routing`=`libavoid`, `lightbox`, `dark` | Открывает mxGraphModel: точная раскладка, стили, контейнеры, стенсилы |
| `open_drawio_csv` | `content*`, `lightbox`, `dark` | Диаграмма из таблицы (оргструктуры, деревья) |
| `get_drawio_reference` | `format`=`xml`/`mermaid` | Полный справочник: раскладка, слои, теги, метаданные, таблицы, C4 |
| `search_shapes` | `query*`, `limit` (≤50) | ~10 000 стенсилов: AWS, Azure, GCP, Cisco, Kubernetes, P&ID, BPMN |
| `list_pages` | `path*` | Страницы локального `.drawio` (index, id, name, размер) |
| `get_page` | `path*`, `page*` | XML одной страницы, с распаковкой |
| `set_page` | `path*`, `page*`, `content*` | Заменяет одну страницу, остальные не трогает |

Поведение, которое важно знать:

- `open_*` **открывает вкладку браузера** и возвращает `Draw.io Editor URL: …`.
  Ничего не сохраняет на диск — файл делает только `drawio_xml.py pack`.
- Файловые инструменты работают **только с существующим** `.drawio`/`.xml`:
  создать файл ими нельзя (нет `create`), поэтому сначала `pack`, потом `set_page`.
- `set_page` меняет страницу «на месте», сохраняя её сжатие; безопасный способ
  править готовую диаграмму без потери остальных листов.
- Ответ `open_*` содержит указание не пересказывать содержимое диаграммы:
  пользователь её видит сам. Правильный ответ — ссылка + 1–2 предложения о том,
  что предположено или изменено.

## Выбор формата

| Что нужно | Формат | Почему |
|---|---|---|
| Блок-схема, процесс, алгоритм | **Mermaid** `flowchart TD/LR` | Авто-раскладка, рёбра сами находят фигуры |
| Sequence, классы, состояния, ER, gantt, mindmap, timeline, C4 | **Mermaid** | 28 типов из коробки, draw.io конвертирует в редактируемые фигуры |
| Архитектура (AWS/Azure/GCP/K8s/Cisco), сеть, P&ID | **XML** | Нужны стенсилы: `icon=aws lambda` или стиль из `search_shapes` |
| Swimlanes, контейнеры, точные координаты, «как в ГОСТ» | **XML** + ручная сетка | Mermaid не управляет положением |
| Оргструктура или дерево из таблицы | **CSV** | Данные уже табличные |
| Диаграмма для пояснительной записки, нужен повторяемый файл | **XML** → `pack` → `.drawio` | Результат воспроизводим и лежит в репозитории |
| Слоистая архитектура, «как в ГОСТ», точные координаты | **не Mermaid**: `.drawio` (экспорт из браузера) либо Matplotlib/Visio | Mermaid не управляет положением слоёв и игнорирует `direction` подграфа: схема выходит узкой и высокой (замер: 784×1542 px → при полосе 165 мм это 325 мм по высоте, на страницу не влезает) |

Правило: **сначала Mermaid**. Если после конвертации раскладка «поехала» или
нужны стенсилы — переходи на XML, сохранив ту же структуру связей. Если схема
идёт в документ и важна геометрия (слои, колонки, «как в ГОСТ») — не тратить
время на подгонку Mermaid: рисовать XML или Matplotlib.

## Mermaid: проверенные ловушки (и как их обойти)

Всё ниже воспроизведено на `render_mermaid_png.py`, размеры — из реальных прогонов.

| Симптом | Причина | Как лечить |
|---|---|---|
| Подграф-«ряд» выстроился столбцом, PNG 784×1542 px вместо широкого | Mermaid **игнорирует `direction` подграфа**, если через его границу проходят рёбра к внешним узлам | не делать «ряд» подграфом: слой — один узел с `<br/>`; либо задавать направление всему `flowchart` |
| Подпись рвётся посередине («component_db ·» / «add_dialogs») | `flowchart.wrappingWidth` по умолчанию 200 px | `--wrapping-width 420…560` или ручные `<br/>` |
| Кегль на странице мельче 8 pt | рисунок слишком широкий для полосы набора | поднять `--font-size`, сократить подписи, разбить схему (формула ниже) |
| В PNG вместо ✓/✗ — пустые квадраты | глифа нет в Times New Roman / DejaVu Serif | писать словами («да» / «нет») или `--font-family "Segoe UI Symbol"` и проверять глазами |
| `--font-size` не действует | в `.mmd` есть `%%{init: …}%%` — директива приоритетнее конфига, который mmdc получает через `-c` | убрать `fontSize` из директивы; скрипт печатает `NOTE`, если директива и флаг встретились вместе |
| `--mermaid-config '{…}'` падает с ошибкой JSON | Windows PowerShell срезает кавычки у аргумента | передать файл: `--mermaid-config templates\official.json` (понимает и `@путь`) |
| PNG не влезает в страницу по высоте | `высота_мм = ширина_полосы · h_px / w_px`, предел ≈ 190 мм | ≤ 8 уровней вниз; иначе альбомная вставка или другой тип схемы |
| У class-диаграммы члены рвутся («+float» / «cost_byn»), схема 285 мм по высоте | нет `direction`, кегль 24 px, формат `+тип имя` | `direction LR` в `.mmd`, `--font-size 18`, писать `+имя: тип` (проверено: 1568×842 px = 165×89 мм) |

**Кегль на странице** — главное число, когда схема идёт в документ:

```text
кегль_pt = ширина_полосы_мм · font_px / ширина_png_px / 0,3528
```

`--scale` это отношение не меняет (растёт только разрешение), поэтому «поставить
`--scale 4` и станет читаемо» — неверно: кегль задаёт `--font-size` относительно
ширины рисунка. Скрипт считает всё сам, если передать ширину полосы:

```powershell
$S = "$env:USERPROFILE\.cline\skills\drawio-diagrams\scripts"
$T = "$env:USERPROFILE\.cline\skills\drawio-diagrams\templates\official.json"

python "$S\render_mermaid_png.py" схема.mmd --font-size 24 --wrapping-width 520 `
    --curve step --page-width 165 --min-pt 8 -o fig.png --mermaid-config "$T"
# written: fig.png (…, 1452x1360 px)
# на странице 165 мм: 165×155 мм, кегль ≈ 15.5 pt
```

**Шаблон слоистой схемы для документа** (белые блоки, чёрные линии, `step`-связи,
Times New Roman — см. `templates/official.json`):

```text
flowchart TB
    UI["<b>UI layer</b><br/>main_window · math_view · component_db<br/>ui/forms.py · ui/math_text.py"]
    OPT["<b>optimization/</b><br/>fitness.py · problem.py · solver.py"]
    MOD["<b>models/</b><br/>sensor.py · battery.py"]
    UI -->|"uses"| OPT
    OPT -->|"reads"| MOD
```

`direction LR` внутри «слоя» не нужен: слой — это один узел с переносами, а не
набор блоков, которые Mermaid всё равно поставит в столбец.

## Workflow

1. **Уточни структуру, а не картинку.** Выпиши узлы (5–15), связи и 1–3 решения.
   Если узлов больше 20 — разбей на две диаграммы или на уровни.
2. **Выбери формат** по таблице выше.
3. **Первый заход в разговоре** — вызови `get_drawio_reference`:
   `format="mermaid"` перед первой Mermaid-схемой, `format="xml"` — когда нужны
   слои, теги, метаданные, таблицы, cross-functional сетки, тёмная тема.
4. **Mermaid**: пиши `flowchart TD` (вертикально) или `LR` (горизонтально).
   Ставь `postLayout: elk`, если узлов ≥ ~20, ромбов ≥ 3, есть обратные связи
   или ≥ 3 конечных узла — иначе draw.io сожмёт схему.
5. **XML**: собери модель по правилам ниже, проверь локально
   (`drawio_xml.py check`), исправь ошибки, и только потом открывай.
6. **Раскладка**: `postLayout: elk` — для процессов/деревьев (двигает узлы),
   `routing: libavoid` — для ручной раскладки (двигает только рёбра).
   **Никогда оба сразу.**
7. **Открой** (`open_drawio_xml` / `open_drawio_mermaid`) и покажи пользователю
   ссылку, которую вернул инструмент. Не пересказывай, что нарисовано: он это
   видит. Достаточно 1–2 предложений о принятых допущениях.
8. **Сохрани артефакт**, если диаграмма идёт в документ/репозиторий:
   `drawio_xml.py pack draft.xml out.drawio`.
9. **Правки** — по XML: `pages` → `get-page` → правка → `check` → `set-page`.
   Не пересобирай файл целиком, если меняешь одну страницу из многих.

## Правила XML (обязательные)

Скелет — служебные ячейки `id="0"` и `id="1" parent="0"` есть всегда:

```xml
<mxGraphModel adaptiveColors="auto">
  <root>
    <mxCell id="0" />
    <mxCell id="1" parent="0" />
  </root>
</mxGraphModel>
```

Фигура и ребро:

```xml
<mxCell id="a" value="Проверить данные" style="rounded=1;whiteSpace=wrap;html=1;" vertex="1" parent="1">
  <mxGeometry x="40" y="40" width="140" height="60" as="geometry" />
</mxCell>

<mxCell id="e1" value="да" style="edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=block;" edge="1" source="a" target="b" parent="1">
  <mxGeometry relative="1" as="geometry" />
</mxCell>
```

| Правило | Следствие при нарушении |
|---|---|
| `id` уникальны, латиница/цифры | Ячейка молча исчезает или затирает другую |
| В стиле **каждой** фигуры и ребра есть `html=1` | `<br>` и `<b>` печатаются как текст |
| Перенос строки — `&lt;br&gt;`, не `\n` | Подпись обрезается по первой строке |
| Спецсимволы экранированы: `&lt;`, `&amp;`, `&quot;` | draw.io не разбирает XML → пустой холст |
| Ребро **никогда** не самозакрытое: есть дочерний `<mxGeometry relative="1"/>` | Ребро есть в модели, но не рисуется |
| Нет XML-комментариев `<!-- -->` | draw.io их выбрасывает, а diff в git шумит |
| `parent` указывает на существующую ячейку | Фигура пропадает вместе с «сиротским» родителем |
| Один узел — одна ячейка | Две подписи в одной фигуре = склейка текста |

**Формы** (`style`):

| Форма | Стиль |
|---|---|
| Процесс | `rounded=1;whiteSpace=wrap;html=1;` |
| Решение | `rhombus;whiteSpace=wrap;html=1;` |
| Начало/конец | `ellipse;whiteSpace=wrap;html=1;` |
| База данных | `shape=cylinder3;boundedLbl=1;whiteSpace=wrap;html=1;size=12;` |
| Документ | `shape=document;whiteSpace=wrap;html=1;boundedLbl=1;` |
| Заметка | `shape=note;whiteSpace=wrap;html=1;backgroundOutline=1;` |
| Свободный текст | `text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;` |
| Контейнер с заголовком | `swimlane;startSize=24;whiteSpace=wrap;html=1;verticalAlign=top;` |
| Невидимая группа | `group;` |
| Иконка стенсила | `icon=aws lambda;` или стиль из `search_shapes` |

**Рёбра**: `edgeStyle=orthogonalEdgeStyle` (по умолчанию), `entityRelationEdgeStyle`
для ER, `endArrow=block` / `none`, `dashed=1` для «другого смысла» (питание,
асинхронность) — и тогда обязательна легенда текстовой ячейкой.

## Раскладка: сетка вместо расчётов «на глаз»

Официальное правило draw.io MCP — позиции по формуле, не «примерно посередине»:

```text
x = col * 180 + 40      блок 140×60, ромб 140×80, эллипс 120×60
y = row * 120 + 40      шаг по вертикали 120 = 60 высоты + 60 зазора
```

| Приём | Как | Когда |
|---|---|---|
| `postLayout: "elk"` | Сервер сам расставляет узлы и рёбра; размеры узлов сохраняются, контейнеры подстраиваются | Процессы, деревья, пайплайны — всё, где смысл в порядке, а не в координатах |
| `direction: "horizontal"` | ELK слева направо | Конвейеры, последовательности этапов |
| `routing: "libavoid"` | Позиции остаются, рёбра обходят фигуры | Архитектура, сеть, UML, ручная раскладка |
| Ручная сетка | Формула выше + `check` на пересечения | Swimlanes, ГОСТ-подобные схемы, титульные листы |

**Контейнеры.** Ребёнок получает `parent="<id контейнера>"`, координаты — от
левого верхнего угла контейнера (заголовок `startSize=24` входит в высоту).
Ребро между фигурами из разных контейнеров имеет `parent="1"`; внутри одного
контейнера — `parent` этого контейнера.

**Дорожки (swimlane по горизонтали):**

```text
swimlane;horizontal=0;startSize=110;   x=0, y=lane*150, height=150
узлы внутри:                            x=120+col*180, y=45
```

**Палитра** — светлая заливка + тёмный контур:

| Смысл | fillColor | strokeColor |
|---|---|---|
| Основной поток | `#dae8fc` | `#6c8ebf` |
| Успех / начало-конец | `#d5e8d4` | `#82b366` |
| Решение / внимание | `#fff2cc` | `#d6b656` |
| Ошибка / отказ | `#f8cecc` | `#b85450` |
| Вспомогательное | `#e1d5e7` | `#9673a6` |
| Инфраструктура | `#ffe6cc` | `#d79b00` |
| Нейтральное | `#f5f5f5` | `#666666` |

Правила читаемости: один акцентный цвет на «главный путь»; подписи 1–3 слова
(12–13 pt), длиннее — `&lt;br&gt;` на две строки; в ряду не больше 5–7 узлов;
уровней не больше 5; любое цветовое или штриховое кодирование — с легендой
(`text`-ячейка).

## Проверка перед открытием

```powershell
python "$S\drawio_xml.py" check draft.xml           # текст
python "$S\drawio_xml.py" check draft.xml --json    # для скриптов
python "$S\drawio_xml.py" check draft.xml --verbose # + замечания info
```

| Код | Уровень | Что значит |
|---|---|---|
| `xml-comment` | error | комментарии `<!-- -->` — draw.io их не сохраняет |
| `duplicate-id` | error | два узла с одним `id` — один затрёт другой |
| `root-cells` | error | нет служебных ячеек `0` / `1` |
| `dangling-parent` / `dangling-edge` | error | ссылка на несуществующую ячейку |
| `self-closing-edge` | error | ребро без `<mxGeometry relative="1"/>` — не нарисуется |
| `edge-no-geometry` / `vertex-no-geometry` | error | нет геометрии |
| `zero-size` | error | ширина или высота ≤ 0 |
| `literal-newline` | error | `\n` в подписи вместо `&lt;br&gt;` |
| `vertex-html` / `edge-html` | warning | нет `html=1` — разметка не сработает |
| `newline-in-label` | warning | реальный перевод строки в подписи |
| `overlap` | warning | фигуры одного уровня перекрываются |
| `outside-container` | warning | ребёнок вылез за границы контейнера |
| `text-overflow` | warning | подпись не влезает в блок (оценка по ширине/высоте) |
| `empty-label` | warning | фигура без подписи (кроме `text`) |
| `negative-coords` | warning | отрицательные координаты |
| `off-grid` | info | координаты не кратны 10 |

Код возврата: `0` — можно открывать, `1` — есть ошибки. `open-xml` в
`drawio_mcp.py` прогоняет ту же проверку и отказывается открывать битый XML
(обходится `--force`).

## Файлы: `.drawio`, правка и многолистовые схемы

```powershell
$S = "$env:USERPROFILE\.cline\skills\drawio-diagrams\scripts"

python "$S\drawio_xml.py" pack draft.xml out.drawio --name "Схема 1"   # XML → .drawio
python "$S\drawio_xml.py" unpack out.drawio --out draft.xml            # .drawio → XML
python "$S\drawio_mcp.py" pages out.drawio                             # список страниц
python "$S\drawio_mcp.py" get-page out.drawio "Схема 1" --out page.xml # страница → XML
python "$S\drawio_mcp.py" set-page out.drawio "Схема 1" page.xml       # XML → страница
```

- `pack` пишет **несжатую** страницу — её читают и draw.io, и MCP-сервер; при
  сохранении из draw.io файл пересожмётся сам, это нормально.
- `unpack`, `get-page` и `check` понимают **сжатые** страницы (так draw.io
  сохраняет по умолчанию) и распаковывают их прозрачно.
- `page` в `get-page`/`set-page` — индекс (`0`), точное имя (`"Схема 1"`) или `id`
  из `pages`. Имя с пробелами — в кавычках.
- Если страниц несколько, `set-page` меняет только одну; остальные не трогаются.
  Это предпочтительный способ править большую диаграмму.
- Новую страницу в существующем файле добавляй правкой `<mxfile>` (ещё один
  `<diagram>` с уникальным `id`) или через draw.io (**Extras → Edit Diagram**).

## Экспорт PNG/SVG/PDF

| Источник | Как получить картинку |
|---|---|
| Mermaid `.mmd` | `python "$S\render_mermaid_png.py" schema.mmd --scale 3` — mermaid-cli в установленном Chrome/Edge, Chromium не скачивается |
| Mermaid `.mmd` | `--theme dark`, `--background transparent`, `-o out.svg` — те же флаги `mmdc` |
| `.drawio` | браузер: **File → Export as → PNG/SVG/PDF** |
| `.drawio` | draw.io Desktop CLI: `drawio --export --format png --output out.png out.drawio` (в этом окружении Desktop **не установлен**) |
| `.drawio` в CI | сервер `drawio-mcp-server` (lgazo), инструмент `export-diagram` — нужна вкладка draw.io с расширением |

```powershell
$S = "$env:USERPROFILE\.cline\skills\drawio-diagrams\scripts"

python "$S\render_mermaid_png.py" schema.mmd                       # schema.png, scale 2
python "$S\render_mermaid_png.py" schema.mmd --scale 3 --theme dark -o fig_4_1.png
```

`render_mermaid_png.py` сам находит `chrome.exe`/`msedge.exe` (или путь в
`MMDC_BROWSER`), пишет puppeteer-конфиг во временный каталог и печатает размер
готового PNG. Первый запуск ставит `@mermaid-js/mermaid-cli` в кеш npm
(десятки секунд), дальше — секунды. Ограничение: работает только с Mermaid —
для `.drawio` PNG по-прежнему нужен браузер или Desktop.

Кроме флагов самого `mmdc`, скрипт умеет настраивать раскладку и проверять
результат — это то, что чаще всего нужно для картинки в документе:

| Флаг | Что делает |
|---|---|
| `--font-size N` | кегль подписей, px (у Mermaid 16); главный рычаг читаемости |
| `--font-family "Times New Roman"` | шрифт подписей; кириллица есть в TNR, Segoe UI, DejaVu |
| `--wrapping-width N` | ширина переноса подписи, px (по умолчанию 200 — рвёт слова) |
| `--curve basis\|linear\|step` | форма связей; `step` — ортогонально, «как в ГОСТ» |
| `--mermaid-config файл.json` | произвольный конфиг (цвета, `themeCSS`, тема); флаги выше важнее |
| `--page-width 165` | после рендера печатает размеры на странице и кегль в pt |
| `--max-height-mm 190`, `--min-pt 8` | пороги для WARNING (не влезает / нечитаемо) |

Для документов с ГОСТ-оформлением: `--scale 3` (≈300 dpi) экономит только
разрешение; читаемость задаёт `--font-size` вместе с шириной рисунка —
см. формулу кегля выше.

### Пресеты оформления (`templates/*.json`)

Два пресета: строгий и мягкий. Выбираются флагом `--mermaid-config`.

| Пресет | Когда брать | Что задаёт |
|---|---|---|
| `official.json` | строгая официальная схема: записка, отчёт, приложение к ТЗ | Times New Roman, белые блоки, чёрные линии, **острые углы**, `step`-связи, без теней, серая заливка подграфа |
| `soft-palette.json` | презентация, README, внутренняя документация; несколько смысловых групп сущностей | нейтральная светлая база (`#f7f8fa` / рамка `#b9c2ce`), Segoe UI, скругления, мягкие тени, `basis`; цвета групп задаются **палитрой** (ниже) |

```powershell
$S = "$env:USERPROFILE\.cline\skills\drawio-diagrams\scripts"
$T = "$env:USERPROFILE\.cline\skills\drawio-diagrams\templates"

python "$S\render_mermaid_png.py" схема.mmd -o fig_strict.png --mermaid-config "$T\official.json"
python "$S\render_mermaid_png.py" схема.mmd -o fig_soft.png   --mermaid-config "$T\soft-palette.json"
```

**Палитра мягкого пресета** — «одинаковый цвет = общая природа сущности».
Готовые строки лежат в `templates/soft-palette.mmd`, их копируют в свою диаграмму
и заменяют имена классов:

| Смысловая группа | Заливка | Рамка | Текст |
|---|---|---|---|
| измерение / датчики | `#e7f1e9` | `#8fb095` | `#223626` |
| питание / аккумуляторы | `#f6eede` | `#c9ab7f` | `#4a3922` |
| ограничения / входные данные | `#f0e9f2` | `#ac8fb7` | `#382a40` |
| результат расчёта | `#e6eef7` | `#8fa9c4` | `#1f3348` |

```text
style Sensor          fill:#e7f1e9,stroke:#8fb095,color:#223626,stroke-width:1.2px
style Battery         fill:#f6eede,stroke:#c9ab7f,color:#4a3922,stroke-width:1.2px
style UserConstraints fill:#f0e9f2,stroke:#ac8fb7,color:#382a40,stroke-width:1.2px
style ParetoSolution  fill:#e6eef7,stroke:#8fa9c4,color:#1f3348,stroke-width:1.2px
```

Три правила, без которых пресеты «не сработают» (проверено):

1. `"theme": "base"` обязателен: в теме по умолчанию Mermaid игнорирует
   `clusterBkg` / `clusterBorder` (подграф остаётся сиреневым с малиновой рамкой),
   а class-диаграммы красит пастелью **по индексу класса** — цвета получаются
   случайные и ничего не значат.
2. Острый угол и отсутствие тени в `official` делаются только через `themeCSS`
   (`.node rect { rx: 0 }`, `filter: none`) — в `themeVariables` таких ключей нет.
3. Цвета групп в class-диаграмме — **только `style`**. `classDef`,
   `cssClass "X" стиль` и `class X:::стиль` там молча игнорируются (проверено
   на 4 классах: цвет получил лишь тот, у которого был `style`). В flowchart
   работают оба способа, поэтому в шаблоне используется `style` — он общий.


## Чек-лист перед сдачей диаграммы

1. `drawio_xml.py check` → `errors: 0`.
2. Все узлы подписаны; подписи 1–3 слова, без сокращений, которых нет в тексте.
3. Рёбра имеют направление; у ромбов подписаны ветви «да»/«нет».
4. Ни одна линия не проходит сквозь фигуру (`routing: libavoid` или ручная правка).
5. Цвета и штрихи что-то значат и объяснены легендой.
6. Диаграмма читается при 100 % масштабе: нет текста мельче 11 pt.
7. Файл сохранён: `.drawio` рядом с документом, имя = подпись рисунка
   (`Images/fig_4_1.drawio` → «Рисунок 4.1 – …»).

## Примеры

| Файл | Что показывает |
|---|---|
| `examples/flowchart.xml` | Процесс с двумя решениями, обратной связью (пунктир), палитрой и подписями ветвей |
| `examples/architecture.xml` | Два контейнера `swimlane`, дети с относительными координатами, `cylinder3`, легенда, рёбра между контейнерами |

Оба проходят проверку без замечаний — используй как шаблон:

```powershell
$E = "$env:USERPROFILE\.cline\skills\drawio-diagrams\examples"
python "$S\drawio_xml.py" check "$E\flowchart.xml"
python "$S\drawio_mcp.py" open-xml "$E\architecture.xml" --routing
```

## Диагностика

| Симптом | Причина | Решение |
|---|---|---|
| Открылся пустой холст | XML не разобрался (неэкранированный `&`, `<`) или нет `id="0"/"1"` | `check` → исправить `dangling-*`, `root-cells` |
| Рёбер нет, фигуры есть | Ребро самозакрытое или без `<mxGeometry relative="1"/>` | Добавить дочернюю геометрию |
| `&lt;b&gt;` видно как текст | В стиле нет `html=1` | Добавить `html=1` в `style` |
| Подпись обрезана после первого слова | `\n` вместо `&lt;br&gt;` | `value="Строка1&lt;br&gt;Строка2"` |
| Все фигуры в одном месте | Скопированы одинаковые координаты | Формула сетки или `postLayout: elk` |
| Схема «сжата в комок» (Mermaid) | Парсер draw.io раскладывает сам и тесно | `postLayout: "elk"` |
| Ребро проходит сквозь блок | Ручная раскладка без обхода | `routing: "libavoid"` |
| `spawn npx ENOENT` в Cline | В Windows `npx` — это `npx.cmd` | `"command": "cmd", "args": ["/c", "npx", ...]` |
| MCP-инструменты не появились | Сервер не перезапущен | Перезагрузить окно Cline, проверить JSON |
| `No connected Draw.io documents` | Подключён lgazo-сервер, а не официальный | Официальный: `npx -y @drawio/mcp` (вкладку открывает сам) |
| `set_page` не находит страницу | Неверный индекс или имя | Сначала `pages`; имя — в кавычках |
| Подграф-«ряд» стал столбцом | `direction` подграфа игнорируется, если через его границу идут рёбра | слой — один узел с `<br/>` или схема в XML |
| Подписи рвутся посередине слова | `flowchart.wrappingWidth` = 200 px | `--wrapping-width 420…560` |
| В PNG вместо ✓/✗ квадраты | глифа нет в шрифте | писать словами или задать другой `--font-family` |
| Оценка кегля не совпала с картинкой | в `.mmd` есть `%%{init}%%` — он приоритетнее `-c` | править директиву, а не флаги |
| `--mermaid-config` не разбирается | PowerShell срезал кавычки у JSON | передать файл или `@файл` |
| `.drawio` не открывается | Внутри не mxfile/mxGraphModel | `unpack` → `check` → `pack` |
| Кириллица в консоли — кракозябры | Кодовая страница Windows | `$env:PYTHONIOENCODING="utf-8"` |
| `npx` качает пакет при каждом вызове | Нет кеша npm / нет сети | Один раз `npm i -g @drawio/mcp`, затем `DRAWIO_MCP_CMD=drawio-mcp` |
| `render_mermaid_png.py`: `Не найден Chrome/Edge` | Браузер в нестандартном месте | `set MMDC_BROWSER=C:\path\chrome.exe` |
| PNG не создался, в stderr ошибка mermaid | Синтаксис Mermaid не парсится | Проверить источник: `mmdc` печатает проблемную строку |
| PNG весит < 2 КБ | Диаграмма пустая или в файле только заголовок | Исправить `.mmd`, перерендерить |
| Русский текст в PNG «квадратиками» | В браузере нет шрифта с кириллицей | Отрендерить в Chrome вместо урезанного Chromium |

## Файлы навыка

| Файл | Роль |
|---|---|
| `SKILL.md` | Эта инструкция |
| `scripts/drawio_xml.py` | `check` (валидатор), `pack` (XML → .drawio), `unpack` (.drawio → XML) |
| `scripts/drawio_mcp.py` | stdio-клиент MCP: `tools`, `open-xml/mermaid/csv`, `reference`, `search`, `pages`, `get-page`, `set-page`, `call` |
| `scripts/render_mermaid_png.py` | Mermaid → PNG/SVG/PDF через `@mermaid-js/mermaid-cli` и установленный Chrome/Edge; флаги кегля, переносов, кривых и проверки кегля на странице |
| `templates/official.json` | Строгий пресет Mermaid: Times New Roman, чёрные линии, острые углы, `step`, без теней |
| `templates/soft-palette.json` | Мягкий пресет: нейтральная база, Segoe UI, скругления, мягкие тени |
| `templates/soft-palette.mmd` | Палитра мягкого пресета: четыре смысловые группы (`style`-строки, цвета «одинаковый = общая природа») |
| `examples/flowchart.xml` | Шаблон процесса с решениями и обратной связью |
| `examples/architecture.xml` | Шаблон архитектуры с контейнерами и легендой |

Сторонних зависимостей нет: только Python 3.10+ (стандартная библиотека) и
Node.js >= 18 для самого MCP-сервера.

## Инструкция для Cline

1. Понял запрос → определи тип диаграммы и число узлов; если узлов > 20,
   предложи разбить на две.
2. Выбери формат (Mermaid / XML / CSV) по таблице.
3. Первая Mermaid-схема в разговоре → `get_drawio_reference` с `format="mermaid"`.
4. Для XML: собери модель, сохрани черновик в файл, прогони
   `drawio_xml.py check` и правь, пока `errors` не станет 0.
5. Открой диаграмму (`open_drawio_xml` / `open_drawio_mermaid`) и **приведи
   пользователю ссылку** из ответа инструмента; содержимое не пересказывай
   (1–2 предложения о допущениях — предел).
6. Спроси, нужно ли сохранить `.drawio` (или сохрани сразу, если диаграмма —
   часть задачи); PNG для Mermaid — `render_mermaid_png.py`, для `.drawio` —
   через браузер.
7. Если PNG идёт в документ: передай `--page-width` и `--font-size`, прочитай
   строку `на странице …` и все `WARNING`. При WARNING меняй структуру схемы
   или кегль, а не `--scale` (он влияет только на разрешение). Для «как в
   ГОСТ» добавь `--curve step` и `--mermaid-config templates/official.json`.
   Для слоистой архитектуры Mermaid не мучить — рисовать XML или Matplotlib.
8. Правки вноси в исходный XML и повторяй `check` → `open`/`set-page`;
   не редактируй `.drawio` «на ощупь».
9. В ответе укажи: формат, число узлов и связей, путь к файлу и что осталось
   на ручную правку (если осталось).


