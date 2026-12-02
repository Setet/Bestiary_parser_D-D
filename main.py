import os
import re
import shutil
import time
from datetime import datetime

import requests
from bs4 import BeautifulSoup, NavigableString, Tag
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from tqdm import tqdm

BESTIARY_URL = "https://dnd.su/bestiary/"
OUTPUT_DIR = "monsters_md"
DELAY = 0.5
DELETE_DIR_AFTER_ZIP = False
PARSER = "html.parser"

os.makedirs(OUTPUT_DIR, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/122.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}

ABILITY_ORDER = ["СИЛ", "ЛОВ", "ТЕЛ", "ИНТ", "МДР", "ХАР"]
ABILITY_TITLE_MAP = {
    "сила": "СИЛ", "ловкость": "ЛОВ", "телосложение": "ТЕЛ",
    "интеллект": "ИНТ", "мудрость": "МДР", "харизма": "ХАР",
}

EMPHASIS_TAGS = ("strong", "b", "em", "i")


def strip_question_marks(text: str) -> str:
    if not text:
        return text
    t = text
    t = re.sub(r"(?<=[\d+−\-])\?", "", t)
    t = re.sub(r"\?(?=\s*[,.;:]|\s*$)", "", t)
    t = re.sub(r"(?<=\s)\?(?=\s)", "", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return t


def _next_sibling_starts_with_letter(el) -> str | None:
    """
    Если следующий sibling (текстовый узел) начинается с буквы/цифры,
    вернуть первый непробельный символ. Иначе None.
    """
    nxt = el.next_sibling
    # пропускаем пустые текстовые узлы
    while isinstance(nxt, NavigableString) and not nxt.strip():
        nxt = nxt.next_sibling
    if isinstance(nxt, NavigableString):
        s = nxt.lstrip()
        if s and s[0].isalnum():
            return s[0]
    return None


def inline_nodes_to_md(node, in_emphasis: bool = False) -> str:
    """
    Вариант А: любое выделение (strong/b, em/i, их комбинации) → ***...***.
    Маркеры ставятся ТОЛЬКО на самом внешнем теге выделения.

    Правка 1: если выделение заканчивается на букву/цифру, а следующий
    текстовый узел начинается с буквы/цифры — последний символ выносится
    за пределы ***, чтобы не разрезать слово (***Б***онусным → *** ***Бонусным).

    Правка 2: постобработка (fix_md_spacing) УБРАНА — пробел после ***
    больше не вставляется автоматически, чтобы не появлялись артефакты.
    """
    out = ""
    for ch in node.children:
        if isinstance(ch, NavigableString):
            out += str(ch).replace("\u00a0", " ")
            continue
        if not isinstance(ch, Tag):
            continue

        tag = ch.name
        inner = inline_nodes_to_md(ch, in_emphasis=(in_emphasis or tag in EMPHASIS_TAGS))

        if tag == "br":
            out += "\n"

        elif tag in EMPHASIS_TAGS:
            if in_emphasis:
                # уже внутри выделения — маркеры не добавляем
                out += inner
            else:
                inner_clean = re.sub(r"\n+", " ", inner).strip()
                # Правка 1: вынос последней буквы, если слово разрезано
                nxt_char = _next_sibling_starts_with_letter(ch)
                if (inner_clean
                        and inner_clean[-1].isalnum()
                        and nxt_char is not None):
                    last_char = inner_clean[-1]
                    inner_clean = inner_clean[:-1].rstrip()
                    out += "***" + inner_clean + "*** " + last_char
                else:
                    out += "***" + inner_clean + "*** "

        elif tag == "a":
            href = ch.get("href", "") or ""
            label = inner.strip()
            if href and re.match(r"^https?:", href) and label:
                out += f"[{label}]({href})"
            else:
                out += label

        else:
            out += inner
    return out


def block_node_to_md(node) -> str:
    if node is None:
        return ""
    if isinstance(node, NavigableString):
        t = str(node).replace("\u00a0", " ")
        return t if t.strip() else ""
    if not isinstance(node, Tag):
        return ""
    tag = node.name
    if tag == "p":
        inner = inline_nodes_to_md(node)
        return inner if inner.strip() else ""
    if tag in ("ul", "ol"):
        items = []
        for li in node.find_all("li", recursive=False):
            t = re.sub(r"\n+", " ", inline_nodes_to_md(li)).strip()
            if t:
                items.append(("1. " if tag == "ol" else "- ") + t)
        return "\n".join(items)
    if tag in ("div", "section", "article", "blockquote"):
        return block_to_md(node)
    if tag == "hr":
        return "---"
    if tag in ("h2", "h3", "h4", "h5", "h6"):
        t = inline_nodes_to_md(node).strip()
        return f"\n***{t}***\n" if t else ""
    return inline_nodes_to_md(node)


def block_to_md(container) -> str:
    if container is None:
        return ""
    parts = []
    for node in container.children:
        s = block_node_to_md(node)
        if s and s.strip():
            parts.append(s.strip())
    return "\n\n".join(parts)


def extract_name_original_source(clone: Tag) -> tuple[str, str, str]:
    ru_name = ""
    en_name = ""
    source = ""

    name_el = clone.select_one(".card-title, .name, h1, h2")
    if name_el:
        raw = inline_text(name_el)
        m = re.match(r"^([^\[]+)", raw)
        if m:
            ru_name = m.group(1).strip()
        m = re.search(r"\[([^\]]+)\]", raw)
        if m:
            en_name = m.group(1).strip()

    for sel in [".card-source", ".source", ".book-abbr",
                ".card__source", "[class*='source']"]:
        el = clone.select_one(sel)
        if el:
            txt = inline_text(el)
            abbr = re.sub(r"[^A-Za-z0-9]", "", txt)
            if 2 <= len(abbr) <= 6:
                source = abbr
                break
    if not source and name_el:
        raw = inline_text(name_el)
        m = re.search(r"\]\s*([A-Z]{2,6}\d?)\b", raw)
        if m:
            source = m.group(1)

    ru_name = strip_question_marks(ru_name).strip()
    en_name = strip_question_marks(en_name).strip()
    source = strip_question_marks(source).strip()

    return ru_name, en_name, source


def unwrap_all(soup, selectors):
    for sel in selectors:
        try:
            for el in soup.select(sel):
                el.unwrap()
        except Exception:
            pass


def decompose_all(soup, selectors):
    for sel in selectors:
        try:
            for el in soup.select(sel):
                el.decompose()
        except Exception:
            pass


def clean_soup(node: Tag) -> Tag:
    clone = BeautifulSoup(str(node), PARSER)
    for tag_name in ["script", "style", "noscript", "iframe", "form",
                     "button", "nav", "footer", "header", "aside"]:
        for t in clone.find_all(tag_name):
            t.decompose()

    decompose_all(clone, [
        ".card-menu", ".card__footer",
        'a[href^="javascript:"]', "a[onclick]",
        "sup", "[tooltip-for]",
    ])

    unwrap_all(clone, [
        ".skill-bonus-roll", ".rolled-hits", ".tooltip",
        ".tooltipstered", ".no-decor", ".icon-dice", ".svg",
    ])

    for el in reversed(clone.find_all(["p", "div", "span", "li"])):
        if el.find(["img", "table", "ul", "ol", "hr"]):
            continue
        if not el.get_text(strip=True):
            el.decompose()

    for br in clone.find_all("br"):
        prev = br.previous_sibling
        if prev is None or (isinstance(prev, Tag) and prev.name == "br") or \
                (isinstance(prev, NavigableString) and not prev.strip()):
            br.decompose()

    return clone


def md_escape(s: str) -> str:
    s = str(s).replace("\u00a0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\s*\n\s*", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def inline_text(el) -> str:
    if el is None:
        return ""
    return re.sub(r"\n+", " ", md_escape(el.get_text()))


def parse_statblock(clone: Tag) -> dict:
    result = {
        "creatureType": "", "kd": "", "hp": "", "speed": "",
        "abilities": {}, "params": [], "sections": [],
    }
    ul = clone.find("ul", class_="params")
    if not ul:
        return result

    pending_label = None

    for li in ul.find_all("li", recursive=False):
        classes = li.get("class", []) or []

        if "size-type-alignment" in classes:
            result["creatureType"] = re.sub(
                r"\s*\?\s*$", "",
                strip_question_marks(inline_text(li))
            ).strip()
            pending_label = None
            continue

        if "abilities" in classes:
            for st in li.select(".stat, [title]"):
                title = (st.get("title") or "").lower().strip()
                code = ABILITY_TITLE_MAP.get(title)
                if not code:
                    continue
                divs = st.find_all("div", recursive=False)
                value, mod = "—", ""
                if len(divs) >= 2:
                    raw = divs[1].get_text().replace("\u00a0", " ").strip()
                    m = re.match(r"^(-?\d{1,2})\s*(?:\(\s*([+\-−]\d+)\s*\))?", raw)
                    if m:
                        value = m.group(1)
                        mod = m.group(2) or ""
                if code not in result["abilities"]:
                    result["abilities"][code] = {"value": value, "mod": mod}
            pending_label = None
            continue

        if "subsection" in classes:
            h = li.select_one(".subsection-title, h2, h3, h4")
            title = inline_text(h) if h else ""
            div = li.find("div", recursive=False)
            content = block_to_md(div).strip() if div else ""
            title = strip_question_marks(title)
            content = strip_question_marks(content)
            if content or title:
                result["sections"].append({"title": title, "content": content})
            pending_label = None
            continue

        strong = li.find(["strong", "b"], recursive=False)
        label, value = "", ""
        if strong:
            label = inline_text(strong)
            li_copy = BeautifulSoup(str(li), PARSER)
            root_li = li_copy.find("li") or li_copy
            first_strong = root_li.find(["strong", "b"], recursive=False)
            if first_strong is not None:
                first_strong.decompose()
            value = inline_text(root_li)
            if value and label:
                lbl_norm = re.sub(r"\s+", " ", label).strip().lower()
                val_norm = re.sub(r"\s+", " ", value).strip()
                if val_norm.lower().startswith(lbl_norm):
                    val_norm = val_norm[len(lbl_norm):].lstrip(" :—–-")
                    value = val_norm
        else:
            text = inline_text(li)
            if not text:
                continue
            m = re.match(r"^([^:—–]+)[:—–]\s*(.+)$", text)
            if m:
                label, value = m.group(1).strip(), m.group(2).strip()
            else:
                if pending_label is not None:
                    result["params"][-1]["value"] = (
                            result["params"][-1]["value"] + " " + text
                    ).strip()
                    pending_label = None
                    continue
                label = text

        if not label:
            continue

        label = strip_question_marks(label)
        value = strip_question_marks(value)

        lc = label.lower()
        if re.search(r"класс доспеха|armor class|^кд$", lc):
            result["kd"] = value;
            pending_label = "kd";
            continue
        if re.search(r"хиты|hit points|^хп$", lc):
            result["hp"] = value;
            pending_label = "hp";
            continue
        if re.search(r"скорость|speed", lc):
            result["speed"] = value;
            pending_label = "speed";
            continue
        duplicate = any(p["label"].lower() == label.lower() and p["value"] == value
                        for p in result["params"])
        if not duplicate:
            result["params"].append({"label": label, "value": value})
        pending_label = "param"
    return result


def html_to_markdown(node: Tag) -> str:
    clone = clean_soup(node)

    ru_name, en_name, source = extract_name_original_source(clone)
    if not ru_name:
        ru_name = "Статблок"

    sb = parse_statblock(clone)

    ability_cells = [sb["abilities"].get(c, {}).get("value", "—")
                     for c in ABILITY_ORDER]

    title_parts = [ru_name]
    if en_name:
        title_parts.append(f"[{en_name}]")
    if source:
        title_parts.append(f"({source})")
    first_line = "- " + " ".join(title_parts)

    second_line = ""
    if sb["creatureType"]:
        second_line = f"- {sb['creatureType']}"

    lines = [first_line]
    if second_line:
        lines.append(second_line)
    lines.append("")

    if sb["kd"]:
        lines.append(f"- ***Класс Доспеха*** {sb['kd']}")
    if sb["hp"]:
        lines.append(f"- ***Хиты*** {sb['hp']}")
    if sb["speed"]:
        lines.append(f"- ***Скорость*** {sb['speed']}")
    if sb["kd"] or sb["hp"] or sb["speed"]:
        lines.append("")

    lines.append("| Сил | Лов | Тел | Инт | Мдр | Хар |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    lines.append(f"| {'  |  '.join(ability_cells)}  |")
    lines.append("")

    for p in sb["params"]:
        if p["value"]:
            lines.append(f"- ***{p['label']}*** {p['value']}")
        else:
            lines.append(f"- ***{p['label']}***")
    if sb["params"]:
        lines.append("")

    for sec in sb["sections"]:
        if sec["title"]:
            lines.append(f"### {sec['title']}")
        if sec["content"]:
            lines.append(sec["content"])
        lines.append("")

    md = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if (not sb["kd"] and not sb["hp"] and not sb["speed"]
            and not sb["abilities"] and not sb["sections"]):
        md = block_to_md(clone).strip()
        md = strip_question_marks(md)

    return md + "\n"


def collect_bestiary_links():
    print("Запуск браузера для сбора ссылок с бестиария...")
    options = webdriver.ChromeOptions()
    options.add_argument("--headless")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument(f"user-agent={HEADERS['User-Agent']}")
    driver = webdriver.Chrome(options=options)
    links = []
    try:
        driver.get(BESTIARY_URL)
        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, ".card-wrapper"))
        )
        time.sleep(3)
        elements = driver.find_elements(
            By.CSS_SELECTOR, ".card-wrapper a[href*='/bestiary/']"
        )
        for el in elements:
            href = el.get_attribute("href")
            if href and href not in links:
                links.append(href)
    finally:
        driver.quit()
    print(f"Собрано ссылок: {len(links)}")
    return links


def discover_statblock(soup: BeautifulSoup):
    for sel in [".card-wrapper", ".stat-block", ".statblock",
                '[class*="monster-stat"]']:
        found = soup.select(sel)
        if found:
            return found[0]
    return soup.body if soup.body else soup


def safe_filename(name: str) -> str:
    name = name.strip()
    name = re.sub(r'[\\/*?:"<>|\x00-\x1f]', "_", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name[:80] or "monster"


def archive_output(folder: str):
    if not os.path.isdir(folder):
        print(f"[ZIP] Папка {folder} не найдена.")
        return None
    md_count = sum(1 for _ in os.scandir(folder) if _.name.endswith(".md"))
    if md_count == 0:
        print("[ZIP] Нет .md файлов.")
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    archive_base = f"{folder}_{stamp}"
    archive_path = shutil.make_archive(archive_base, "zip",
                                       root_dir=".", base_dir=folder)
    size_mb = os.path.getsize(archive_path) / (1024 * 1024)
    print(f"\n[ZIP] Архив: {archive_path} ({md_count} файлов, {size_mb:.2f} МБ)")
    if DELETE_DIR_AFTER_ZIP:
        shutil.rmtree(folder)
    return archive_path


def main():
    links = collect_bestiary_links()
    if not links:
        print("Не удалось собрать ссылки.")
        return

    session = requests.Session()
    session.headers.update(HEADERS)
    errors, warnings = [], []
    seen_names = {}

    for url in tqdm(links, desc="Скачивание и конвертация"):
        try:
            resp = session.get(url, timeout=30)
            resp.raise_for_status()
            resp.encoding = resp.apparent_encoding or "utf-8"

            soup = BeautifulSoup(resp.text, PARSER)
            block = discover_statblock(soup)
            md = html_to_markdown(block)

            first_line = md.split("\n", 1)[0]
            m = re.match(r"-\s*([^\[]+)", first_line)
            name = m.group(1).strip() if m else "monster"

            base = safe_filename(name)
            if base in seen_names:
                seen_names[base] += 1
                base = f"{base}-{seen_names[base]}"
            else:
                seen_names[base] = 1
            filename = os.path.join(OUTPUT_DIR, base + ".md")

            if os.path.exists(filename) and os.path.getsize(filename) > 0:
                continue

            with open(filename, "w", encoding="utf-8") as out:
                out.write(md)

            if ("***Класс Доспеха***" not in md and "***Хиты***" not in md
                    and "***Скорость***" not in md):
                warnings.append(filename)
        except Exception as e:
            errors.append((url, str(e)))
            print(f"\n[ОШИБКА] {url}: {e}")
        time.sleep(DELAY)

    print(f"\nГотово. Ошибок: {len(errors)}")
    if errors:
        with open("errors.txt", "w", encoding="utf-8") as f:
            for u, e in errors:
                f.write(f"{u}\t{e}\n")
    if warnings:
        with open("warnings.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(warnings))
        print(f"Не распознано статблоков: {len(warnings)} → warnings.txt")

    archive_output(OUTPUT_DIR)


if __name__ == "__main__":
    main()
