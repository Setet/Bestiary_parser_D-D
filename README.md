# Bestiary D&D.su

A Python script that crawls the D&D.su bestiary, extracts stat blocks from each monster page, and saves them as ready-to-use Markdown files. The result is a folder of `.md` files (one per monster) plus a ZIP archive — handy for importing into VTTs, wikis, or note-taking apps.

## Features

- **Crawl by bestiary URL** — no CSV table required; the script opens `https://dnd.su/bestiary/` with Selenium, waits for the monster cards to load, and collects every monster link
- **HTML → Markdown** — parses `ul.params` from each page and converts to clean Markdown: creature type, AC/HP/Speed, ability table, saves, senses, languages, challenge rating, and all subsections (Actions, Reactions, Legendary Actions, etc.)
- **Speed, saves, senses** — reads values split across `<li>` boundaries and unwraps `.skill-bonus-roll` / `.tooltip` so numbers like `+5`, `60 футов`, `10` are not lost
- **Deduplication** — repeated labels with the same value are collapsed; a `label` prefix inside `value` is trimmed
- **Resume support** — if a `.md` file already exists and is non-empty, the page is skipped, so an interrupted run can be restarted
- **Error log** — failed pages are written to `errors.txt`; monsters whose stat block was not recognized go to `warnings.txt`
- **Auto-archive** — at the end the `monsters_md/` folder is packed into a timestamped `.zip`

## Demo

There is no hosted demo — the script runs locally. Example output for one monster (Взрослый красный дракон):

- Дворянин дроу [Drow Noble]OTA, Средний Гуманоид (эльф), нейтрально-злой

- **Класс Доспеха** 15 (кираса)
- **Хиты** 9 (2к8)
- **Скорость** 30 футов

| Сил | Лов | Тел | Инт | Мдр | Хар |
| --- | --- | --- | --- | --- | --- |
| 11  |  12  |  11  |  12  |  14  |  16  |

- **Навыки** Восприятие +4, Обман +5, Проницательность +4, Убеждение +5
- **Чувства** тёмное зрение 120 футов, пассивное Восприятие 12
- **Языки** Знает Эльфийский и ещё 2 языка на выбор.
- **Опасность** 1/8 (25 опыта)
- **Бонус мастерства +2**

**_Наследие фей_.** Дворянин дроу совершает с преимуществом спасброски от очарования и его нельзя магически усыпить.

**_Врождённое колдовство._** Базовой характеристикой для врождённых заклинаний дворянина дроу является Харизма (Сл спасброска от заклинания 13). Он может накладывать следующие заклинания, не нуждаясь в материальных компонентах:

- **Неограниченно**: пляшущие огоньки [dancing lights]
- **1/день** **каждое**: огонь фей [faerie fire], тьма [darkness]

**Чувствительность к солнечному свету.** Находясь на солнечном свете, дворянин дроу совершает броски атаки с помехой, а также в проверках Мудрости (Восприятия), которые зависят от зрения.

### Действия
**_Рапира_.** Рукопашная атака оружием: +3 к попаданию, досягаемость 5 фт., Одна цель. _Попадание_: колющий урон 5 (1d8 + 1).

### Реакции
**_Парирование_.** Дворянин дроу добавляет 2 к своему КД против одной попавшей по нему рукопашной атаки. Для этого дворянин дроу должен видеть нападающего и держать рукопашное оружие.


## Getting Started

### Prerequisites

- Python 3.10+
- Google Chrome (Selenium 4+ downloads the driver automatically; if not, install `chromedriver` manually)
- pip

### Installation

Clone the repository, enter the folder, and install dependencies:

- `git clone https://github.com/<your-username>/bestiary-dndsu-md.git`
- `cd bestiary-dndsu-md`
- `pip install requests beautifulsoup4 selenium tqdm`

If `lxml` is available, set `PARSER = "lxml"` in the script for faster parsing; otherwise the built-in `html.parser` is used and no extra install is required.

### Run

Run the script from the project root:

- `python bestiary_to_md.py`

The script will:

1. open `https://dnd.su/bestiary/` in a headless Chrome,
2. collect all monster links,
3. download and convert each page to Markdown,
4. save files to `monsters_md/`,
5. write `errors.txt` / `warnings.txt` if needed,
6. create `monsters_md_<YYYYMMDD-HHMMSS>.zip`,
7. deletes folder `monsters_md`.

To change the source URL, output folder, or request delay, edit the constants at the top of the script:

- `BESTIARY_URL = "https://dnd.su/bestiary/"`
- `OUTPUT_DIR   = "monsters_md"`
- `DELAY        = 0.5`
- `DELETE_DIR_AFTER_ZIP = True`

## Usage

1. Make sure Chrome is installed (the script uses headless Chrome via Selenium to load the bestiary page, because monster cards are rendered dynamically).
2. Run `python bestiary_to_md.py`.
3. Wait for the progress bar to finish — the crawl takes ~7–10 minutes for ~800 monsters at `DELAY = 0.5`.
4. Open `monsters_md/` — each file is a self-contained Markdown stat block.
5. If `warnings.txt` is non-empty, the listed files did not contain a recognizable stat block — check them manually.
6. If `errors.txt` is non-empty, re-run the script: existing `.md` files are skipped, so only failed pages will be retried.
7. Grab `monsters_md_<timestamp>.zip` if you need a single archive.

The generated Markdown is compatible with **Obsidian(my target)**, Logseq, Foundry VTT journal entries (after import), and any static-site generator.

## Tech Stack

- Python 3.10+
- requests — HTTP client for monster pages
- BeautifulSoup4 — HTML parsing
- Selenium — headless Chrome to load the dynamic bestiary page and collect links
- tqdm — progress bar

## License

MIT