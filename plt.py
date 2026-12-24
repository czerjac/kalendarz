"""Public PLT calendar since season 2027. Publish only complete page walks."""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from wyniki_news.plt import results_url, rank_number

START_URL = "https://polskaligatenisa.pl/turnieje/lista"
OUTPUT_FILE = Path("data/turnieje_plt.json")
CARD = "article.tc-card"
READ_CARDS = """cards => cards.map(c => {
    const field = s => c.querySelector(s)?.textContent.trim() || '';
    const box = c.querySelector('.tc-datebox');
    return {
        url: c.querySelector('h3 a')?.href,
        title: field('h3 a'),
        city: field('.tc-card__where'),
        place: field('.tc-card__place'),
        rank: c.querySelector('.tc-card__rank')?.getAttribute('aria-label') || '',
        months: [...box.classList],
        days: [...box.querySelectorAll('.tc-datebox__day')].map(e => e.textContent)
    };
})"""


def parse_card(row, year):
    url = results_url(row["url"]).removesuffix("/wyniki")
    label = " ".join(row["rank"].split())
    points = rank_number(label)
    if points:
        label = f"PLT {points}"
    elif label.casefold() == "deble i miksty" or "/deble-miksty/" in url:
        label = "Deble i Miksty"
    elif label.casefold() == "puchar plt" or "/puchar-plt/" in url:
        label = "Puchar PLT"
    elif not label:
        raise ValueError(f"PLT: brak oznaczenia na karcie {url}")
    months = {key: int(value) for token in row["months"]
              for key, _, value in [token.partition("--")]
              if key in ("tc-month", "tc-month2") and value.isdigit()}
    month = months["tc-month"]
    last = months.get("tc-month2", month)
    days = re.findall(r"[0-9]+", " ".join(row["days"]))
    if not 1 <= len(days) <= 2 or (month != last and len(days) != 2):
        raise ValueError(f"PLT: nieczytelny termin {url}")
    start = date(year, month, int(days[0]))
    end = date(year + int(last < month), last, int(days[-1]))
    if end < start or not row["title"] or not row["city"]:
        raise ValueError(f"PLT: niepełna karta {url}")
    return dict(zrodlo="PLT", nazwa=row["title"], miasto=row["city"],
                miejsce=row["place"].partition("·")[2].strip(), url=url,
                kategoria=label, ranga=str(points or ""),
                data_od=start.isoformat(), data_do=end.isoformat())


def collect(page):
    notice = page.locator("app-rodo").get_by_text("Przejdź do serwisu", exact=True)
    page.add_locator_handler(notice, lambda: notice.click())
    page.goto(START_URL, wait_until="domcontentloaded", timeout=45000)
    page.locator(CARD + " h3 a").first.wait_for(timeout=30000)
    season = page.locator(".tc-season__label").inner_text()
    year = int(re.fullmatch(r"Sezon\s+(\d{4})", season.strip())[1])
    if year < 2027:
        raise ValueError("PLT: wybrano sezon archiwalny")
    unique = {}
    visited = set()
    while True:
        rows = page.locator(CARD).evaluate_all(READ_CARDS)
        signature = tuple(r["url"] for r in rows)
        if not rows or signature in visited:
            raise RuntimeError("PLT: niepełna paginacja")
        visited.add(signature)
        for row in rows:
            item = parse_card(row, year)
            key = item["url"].rsplit("-", 1)[1]
            if key in unique and item != unique[key]:
                raise ValueError(f"PLT: konflikt danych dla ID {key}")
            unique[key] = item
        nxt = page.locator('nav.tc-pagination a[aria-label="Next"]')
        if not nxt.count() or nxt.get_attribute("aria-disabled") == "true":
            break
        nxt.click()
        page.wait_for_function("""old => {
            const link = document.querySelector('article.tc-card h3 a');
            return link && link.href !== old;
        }""", arg=signature[0], timeout=30000)
    print(f"PLT: {year}, strony: {len(visited)}, karty: {len(unique)}")
    return unique


def main():
    from playwright.sync_api import sync_playwright

    today = datetime.now(ZoneInfo("Europe/Warsaw")).date().isoformat()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(locale="pl-PL")
        try:
            records = collect(page)
        except Exception as exc:
            print(f"PLT: ponawiam pełny odczyt po błędzie: {exc}")
            records = collect(page)
        finally:
            browser.close()
    # Najbliższe no longer lists tournaments in progress. Keep these until end.
    if OUTPUT_FILE.exists():
        for item in json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))["turnieje"]:
            if item["data_od"] <= today <= item["data_do"]:
                key = results_url(item["url"]).split("/")[-2].rsplit("-", 1)[1]
                records.setdefault(key, item)
    items = sorted((i for i in records.values() if i["data_do"] >= today),
                   key=lambda i: (i["data_od"], i["miasto"], i["nazwa"], i["url"]))
    if not items:
        raise RuntimeError("PLT: pusty odczyt, zachowano poprzedni plik")
    counts = Counter(i["kategoria"] for i in items)
    payload = dict(zrodlo="PLT", adres_startowy=START_URL,
                   pobrano_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   liczba_turniejow=len(items), turnieje=items, ostrzezenia=[], bledy=[],
                   kategorie_sprawdzone=[dict(kategoria=k, url=START_URL, liczba=v)
                                         for k, v in sorted(counts.items())])
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUTPUT_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(OUTPUT_FILE)
    print(dict(counts))


if __name__ == "__main__":
    main()
