"""Produce cumulative sports-only results and editorial feed; no WordPress writes."""
import argparse
import hashlib
import html
import json
import os
import re
import time
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from . import cuply, kluby, plt, pzt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'wyniki_news'
CUTOFF = date(2026, 7, 1)  # User requested strictly AFTER July 1.
ADAPTERS = {
    'PLT': plt.fetch,
    'Cuply': cuply.fetch,
    'Kluby.org': kluby.fetch,
    'PZT TOP': pzt.fetch,
}

MONTHS_PL = {
    1: 'stycznia', 2: 'lutego', 3: 'marca', 4: 'kwietnia', 5: 'maja', 6: 'czerwca',
    7: 'lipca', 8: 'sierpnia', 9: 'września', 10: 'października', 11: 'listopada', 12: 'grudnia',
}

# Static fallback for historical PLT records, which store a city but no voivodeship.
# The list covers every distinct PLT city present after 2026-07-01 in the 2026 archive.
PLT_CITY_VOIVODESHIP = {
    'barlinek': 'zachodniopomorskie',
    'chelmek k oswiecimia': 'małopolskie',
    'gdansk': 'pomorskie',
    'gorzow wielkopolski': 'lubuskie',
    'kamien': 'wielkopolskie',
    'kielce': 'świętokrzyskie',
    'koszalin': 'zachodniopomorskie',
    'kolobrzeg': 'zachodniopomorskie',
    'krakow': 'małopolskie',
    'legnica': 'dolnośląskie',
    'leszno': 'wielkopolskie',
    'lezajsk': 'podkarpackie',
    'lublin': 'lubelskie',
    'myslenice': 'małopolskie',
    'oborniki': 'wielkopolskie',
    'olesnica': 'dolnośląskie',
    'otwock': 'mazowieckie',
    'olawa': 'dolnośląskie',
    'piaseczno': 'mazowieckie',
    'piekary slaskie': 'śląskie',
    'poznan': 'wielkopolskie',
    'rzeszow': 'podkarpackie',
    'sanok': 'podkarpackie',
    'sieradz': 'łódzkie',
    'sobota k poznania': 'wielkopolskie',
    'szamotuly': 'wielkopolskie',
    'szczecin': 'zachodniopomorskie',
    'sztum': 'pomorskie',
    'slupsk': 'pomorskie',
    'tarnow': 'małopolskie',
    'trzcianka': 'wielkopolskie',
    'warszawa': 'mazowieckie',
    'wloclawek': 'kujawsko-pomorskie',
    'lodz': 'łódzkie',
    'swidnica': 'dolnośląskie',
}


def load(path, default):
    return json.loads(path.read_text('utf-8')) if path.exists() else default


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', 'utf-8')
    os.replace(temp, path)


def eligible(item, today):
    try:
        end = date.fromisoformat(item.get('data_do') or item['data_od'])
        return CUTOFF < end < today
    except (ValueError, KeyError, TypeError):
        return False


def eligible_news_result(result):
    """Do not leak older GP Tour RAW into WordPress's post-July news feed."""
    try:
        end = date.fromisoformat(result.get('data_do') or result['data_od'])
    except (TypeError, ValueError, KeyError):
        return False
    return end > CUTOFF



def project_result_catalog(state):
    """Compact calendar projection, including tournaments WITHOUT any results.

    Uses existing discover/known and links matched result IDs to calendar items.
    No player names, matches or private profile data leave the RAW archive.
    """
    known = state.get("known", {})
    results = state.get("results", {})
    attempts = state.get("attempts", {})
    discovered = {}
    if not isinstance(known, dict) or not isinstance(results, dict):
        return {"schema_version": 1, "items": []}
    # A result URL need not equal its calendar URL (e.g. /wyniki pages).
    for result in results.values():
        if not isinstance(result, dict) or not result.get("mecze"):
            continue
        meta = metadata_for_result(result, known)
        url = meta.get("url") or result.get("url")
        if isinstance(url, str):
            discovered[url] = max(discovered.get(url, 0), len(result["mecze"]))
    items = []
    for url, item in known.items():
        if not isinstance(url, str) or not isinstance(item, dict):
            continue
        if item.get("zrodlo") not in ADAPTERS:
            continue
        name = item.get("nazwa")
        if not isinstance(name, str) or not name.strip():
            continue
        try:
            start = date.fromisoformat(item["data_od"])
            end = date.fromisoformat(item.get("data_do") or item["data_od"])
        except (TypeError, ValueError, KeyError):
            continue
        if start < date(2026, 1, 1) or end < start:
            continue
        attempt = attempts.get(url, {}) if isinstance(attempts, dict) else {}
        if not isinstance(attempt, dict):
            attempt = {}
        status = attempt.get("status")
        if status not in {"FETCHED", "NO_RESULTS", "PARTIAL", "ERROR"}:
            status = "UNCHECKED"
        if url in discovered:
            status = "FETCHED"
        category = item.get("kategoria_zrodla") or item.get("kategoria")
        if item["zrodlo"] == "PLT" and plt.rank_number(category):
            name = f"{category} - {name}"
        items.append({
            "url": url,
            "source": item["zrodlo"],
            "name": name.strip()[:255],
            "start": start.isoformat(),
            "end": end.isoformat(),
            "city": str(item.get("miasto") or "")[:150],
            "status": status,
            "matches_count": discovered.get(url, int(attempt.get("matches_count") or 0)),
            "checked_at": str(attempt.get("checked_at") or attempt.get("date") or "")[:40],
        })
    items.sort(key=lambda x: (x["end"], x["name"], x["url"]), reverse=True)
    return {"schema_version": 1, "items": items}



def label(side, separator=', '):
    return separator.join(p['nazwa'] for p in side['zawodnicy']) if side else 'Nieustalony uczestnik'


def fold_text(value):
    text = str(value or '').casefold().replace('ł', 'l')
    return unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')


def city_key(value):
    return ' '.join(fold_text(value).replace('.', ' ').split())


def display_tournament_name(t):
    name = str(t.get('nazwa') or '').strip()
    if t.get('zrodlo') == 'PLT':
        name = re.sub(r'^\s*(?:1\.?\s*LIGA|2\.?\s*LIGA)\.?\s*', '', name, flags=re.I)
    return name.strip()


def display_cycle(t, cycle):
    if t.get('zrodlo') == 'PLT' and fold_text(cycle) == 'plt':
        return 'Polska Liga Tenisa'
    return cycle


def voivodeship_for(t, meta):
    direct = str(meta.get('wojewodztwo') or '').strip()
    if direct:
        return direct
    if t.get('zrodlo') == 'PLT':
        city = meta.get('miasto') or t.get('miasto') or ''
        return PLT_CITY_VOIVODESHIP.get(city_key(city), '')
    return ''


def date_phrase(start, end):
    try:
        a = date.fromisoformat(start)
        b = date.fromisoformat(end or start)
    except (TypeError, ValueError):
        return str(start), 'W dniu'
    if a == b:
        return f'{a.day} {MONTHS_PL[a.month]} {a.year}', 'W dniu'
    if a.year == b.year and a.month == b.month:
        return f'{a.day}–{b.day} {MONTHS_PL[a.month]} {a.year}', 'W dniach'
    if a.year == b.year:
        return f'{a.day} {MONTHS_PL[a.month]} – {b.day} {MONTHS_PL[b.month]} {a.year}', 'W dniach'
    return f'{a.day} {MONTHS_PL[a.month]} {a.year} – {b.day} {MONTHS_PL[b.month]} {b.year}', 'W dniach'


def suggested_tags(t, meta):
    tags = []
    source_tag = {
        'PZT TOP': 'Tenis Open Polska PZT',
        'PLT': 'Polska Liga Tenisa',
        'Cuply': 'Cuply',
    }.get(t.get('zrodlo'))
    if source_tag:
        tags.append(source_tag)

    folded = fold_text(meta.get('cykl') or '')
    for needle, tag in (
        ('grand prix mazowsza', 'Grand Prix Mazowsza'),
        ('grand prix wybrzeza', 'Grand Prix Wybrzeża'),
        ('grand prix podlasia i mazur', 'Grand Prix Podlasia i Mazur'),
    ):
        if needle in folded and tag not in tags:
            tags.append(tag)
    return tags


def singles_gender(category):
    value = fold_text(category)
    if any(token in value for token in ('kobiet', 'panie', 'women', 'damsk')):
        return 'female'
    if any(token in value for token in ('mezczy', 'panowie', 'men', 'mesk')):
        return 'male'
    return None


def article(t, meta=None):
    meta = meta or {}
    esc = lambda x: html.escape(str(x), quote=True)
    finished = [m for m in t['mecze'] if m['zakonczony']]
    final = next((m for m in finished if m['id'] == t['final_id']), None)

    category = str(meta.get('kategorie') or meta.get('kategoria_zrodla') or t.get('kategoria') or '')
    cycle = str(meta.get('cykl') or '')
    cycle_name = display_cycle(t, cycle)
    display_name = display_tournament_name(t)
    venue = str(meta.get('miejsce') or '')
    city = str(meta.get('miasto') or t.get('miasto') or '')
    voivodeship = voivodeship_for(t, meta)
    date_text, date_intro = date_phrase(t['data_od'], t['data_do'])

    if venue and city:
        location = f' na obiekcie {esc(venue)} ({esc(city)})'
    elif venue:
        location = f' na obiekcie {esc(venue)}'
    elif city:
        location = f' w miejscowości {esc(city)}'
    else:
        location = ''

    intro = f'{date_intro} {esc(date_text)}{location} rozegrano turniej <em>„{esc(display_name)}”</em>'
    if category:
        intro += f' w kategorii {esc(category)}'
    intro += '.'
    if cycle_name and fold_text(cycle_name) not in {'brak', 'none'}:
        intro += f' Zawody były częścią cyklu {esc(cycle_name)}.'

    winner = None
    if final and final.get('zwyciezca') in {'a', 'b'}:
        winner = final['strona_' + final['zwyciezca']]
        winner_label = '<strong>' + esc(label(winner)) + '</strong>'
        if len(winner.get('zawodnicy', [])) == 2:
            intro += f' W turnieju triumfuje para {winner_label}.'
        else:
            intro += f' W turnieju triumfuje {winner_label}.'
    intro += ' Poniżej szczegółowe wyniki.'

    parts = ['<p>' + intro + '</p>']
    if not t['gotowy']:
        parts.append('<p><strong>Wyniki wymagają sprawdzenia; zestawienie może być niepełne.</strong></p>')

    shown_categories = set()
    pzt_draws = t.get('zrodlo') == 'PZT TOP' and any(
        m.get('drabinka') for m in t['mecze']
    )
    previous_draw = None
    for gid in dict.fromkeys(m['grupa_id'] for m in t['mecze']):
        group = [m for m in t['mecze'] if m['grupa_id'] == gid]
        source_category = group[0].get('kategoria_zrodlowa') or ''
        if pzt_draws:
            draw = group[0].get('drabinka', 'nieustalona')
            if draw != previous_draw:
                previous_draw = draw
                shown_categories.clear()
                if draw == 'glowna':
                    parts.append('<h2>Turniej główny</h2>')
                elif draw == 'pocieszenia':
                    parts.append('<h2>Turniej pocieszenia — wyniki dodatkowe</h2>')
                    parts.append('<p>Mecze pocieszenia nie są zaliczane do punktacji GP Tour.</p>')
                else:
                    parts.append('<h2>Drabinka nieustalona — do sprawdzenia</h2>')
            if source_category and source_category not in shown_categories:
                parts.append('<h3>' + esc(source_category) + '</h3>')
                shown_categories.add(source_category)
            heading = 'h4' if source_category else 'h3'
        elif source_category and source_category != t.get('kategoria') and source_category not in shown_categories:
            parts.append('<h2>' + esc(source_category) + '</h2>')
            shown_categories.add(source_category)
            heading = 'h3'
        else:
            heading = 'h3' if source_category and source_category in shown_categories else 'h2'
        parts.append(f'<{heading}>' + esc(group[0]['faza']) + f'</{heading}>')
        lines = []
        for match in group:
            result = match['wynik'] if match['zakonczony'] else 'Brak potwierdzonego wyniku'
            left = esc(label(match['strona_a']))
            right = esc(label(match['strona_b']))
            if match.get('zwyciezca') == 'a':
                left = '<strong>' + left + '</strong>'
            elif match.get('zwyciezca') == 'b':
                right = '<strong>' + right + '</strong>'
            lines.append(left + ' – ' + right + ' ' + esc(result))
        parts.append('<p>' + '<br>\n'.join(lines) + '</p>')

    parts.append('<p>Źródło: <a href="' + esc(t['url']) + '">' + esc(t['zrodlo']) + ' — wyniki turnieju</a>.</p>')

    if final and winner:
        prefix = (city + ': ') if city else ''
        verb = 'triumfują' if len(winner.get('zawodnicy', [])) == 2 else 'triumfuje'
        title = prefix + label(winner) + f' {verb} w turnieju ' + display_name
    else:
        title = display_name + ' — wyniki (' + t['data_od'] + ')'

    if t.get('zrodlo') == 'PLT':
        label_plt = t.get('kategoria') or meta.get('kategoria_zrodla')
        if plt.rank_number(label_plt) and label_plt.casefold() not in title.casefold():
            title += ' (' + label_plt + ')'
    body = '\n'.join(parts)
    return {
        'id': t['id'],
        'title': title,
        'content': body,
        'source_url': t['url'],
        'source': t['zrodlo'],
        'date_start': t['data_od'],
        'date_end': t['data_do'],
        'ready': t['gotowy'],
        'issues': t['uwagi'],
        'voivodeship': voivodeship,
        'cycle': cycle,
        'tags': suggested_tags(t, meta),
        'fingerprint': hashlib.sha256((title + '\n' + body).encode()).hexdigest(),
    }


def discover():
    # Read-only union with current calendar keeps future events after they disappear.
    merged = {}
    paths = sorted((ROOT / 'data/archiwum').glob('*/turnieje.json')) + [ROOT / 'data/turnieje.json']
    for path in paths:
        for item in load(path, {}).get('turnieje', []):
            if item.get('url'):
                merged[item['url']] = {
                    k: item[k]
                    for k in (
                        'url', 'zrodlo', 'nazwa', 'kategoria', 'kategoria_zrodla', 'kategorie',
                        'miasto', 'miejsce', 'wojewodztwo', 'cykl', 'rodzaje_gry', 'data_od', 'data_do'
                    )
                    if k in item
                }
    return merged


def metadata_for_result(t, known):
    """Find calendar metadata even when a results URL differs from the calendar URL."""
    url = str(t.get('url') or '')
    trimmed = url.rstrip('/')
    variants = [url, trimmed]
    if trimmed.endswith('/wyniki'):
        base = trimmed[:-len('/wyniki')]
        variants.extend([base, base + '/'])
    for candidate in variants:
        if candidate in known:
            return known[candidate]

    source = t.get('zrodlo')
    result_id = str(t.get('id') or '')
    suffix = result_id.split(':', 1)[1] if ':' in result_id else ''
    matches = []
    for meta in known.values():
        if meta.get('zrodlo') != source:
            continue
        meta_url = str(meta.get('url') or '')
        last_segment = meta_url.rstrip('/').split('/')[-1]
        if source == 'PLT' and suffix:
            try:
                slug = plt.results_url(meta_url).split('/')[-2]
            except ValueError:
                continue
            if slug.endswith('-' + suffix):
                matches.append(meta)
        elif source == 'Kluby.org' and suffix and f'/turnieje/{suffix}' in meta_url:
            matches.append(meta)
        elif source == 'PZT TOP' and suffix and suffix.casefold() in meta_url.casefold():
            matches.append(meta)
    if len(matches) == 1:
        return matches[0]

    target_name = fold_text(t.get('nazwa') or '')
    target_date = str(t.get('data_od') or '')
    fallback = [
        meta for meta in known.values()
        if meta.get('zrodlo') == source
        and str(meta.get('data_od') or '') == target_date
        and fold_text(meta.get('nazwa') or '') == target_name
    ]
    return fallback[0] if len(fallback) == 1 else {}


def weekly_window(today):
    """Return Monday anchor and previous completed Monday–Sunday week."""
    monday = today - timedelta(days=today.weekday())
    return monday, monday - timedelta(days=7), monday - timedelta(days=1)


def skip_scheduled_snapshot(previous_feed, today):
    """Monday and Tuesday are independent passes; Wednesday is a fallback."""
    monday, _, _ = weekly_window(today)
    if previous_feed.get('run_date') != monday.isoformat():
        return False
    last_day = str(previous_feed.get('generated_at') or '')[:10]
    if last_day == today.isoformat():
        return True
    # Wednesday fallback is unnecessary once the actual Tuesday refresh succeeded.
    return today.weekday() >= 2 and last_day >= (monday + timedelta(days=1)).isoformat()


def auto_fetch_due(item, attempts, today):
    """Fetch the last completed week; retry older incomplete/failed events for 21 days."""
    _, start, end = weekly_window(today)
    finished = date.fromisoformat(item.get('data_do') or item['data_od'])
    if start <= finished <= end:
        return True
    if start - timedelta(days=14) <= finished < start:
        return not attempts.get(item['url'], {}).get('ready', False)
    return False


def overlaps_date_range(item, start, end):
    if start is None or end is None:
        return True
    try:
        item_start = date.fromisoformat(item.get('data_od') or item.get('data_do'))
        item_end = date.fromisoformat(item.get('data_do') or item.get('data_od'))
    except (TypeError, ValueError):
        return False
    return item_end >= start and item_start <= end


def unique_jobs(jobs):
    """Keep calendar keys in state, but request each PLT tournament only once."""
    seen = set()
    for item in jobs:
        if item.get('zrodlo') == 'PLT':
            try:
                key = plt.results_url(item['url']).split('/')[-2].rsplit('-', 1)[1]
            except ValueError:
                # Let fetch report the invalid URL in the normal error log.
                key = item['url']
            if key in seen:
                continue
            seen.add(key)
        yield item


def main():
    import requests
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--today', type=date.fromisoformat)
    ap.add_argument('--backfill', action='store_true', help='Ręcznie odśwież całe archiwum po 1 lipca; domyślnie ostatni zakończony tydzień (pn–nd) i niepełne z 21 dni')
    ap.add_argument('--skip-if-fresh', action='store_true', help='Dla zapasowego CRON: pomiń odczyt, jeśli tydzień już przygotowano')
    ap.add_argument('--date-from', dest='date_from', type=date.fromisoformat, help='Początek celowanego zakresu YYYY-MM-DD')
    ap.add_argument('--date-to', dest='date_to', type=date.fromisoformat, help='Koniec celowanego zakresu YYYY-MM-DD')
    args = ap.parse_args()
    if (args.date_from is None) != (args.date_to is None):
        ap.error('--date-from i --date-to muszą być podane razem')
    if args.date_from and args.date_from > args.date_to:
        ap.error('--date-from nie może być późniejsza niż --date-to')
    now = datetime.now(timezone.utc)
    today = args.today or datetime.now(ZoneInfo('Europe/Warsaw')).date()
    monday_anchor, _, _ = weekly_window(today)
    if args.skip_if_fresh and not args.backfill and args.date_from is None:
        previous_feed = load(OUT / 'feed.json', {})
        if skip_scheduled_snapshot(previous_feed, today):
            print('Aktualny zestaw już przygotowano; zapasowe pobieranie jest zbędne.', flush=True)
            return
    state = load(OUT / 'stan.json', {'known': {}, 'attempts': {}, 'results': {}})
    state['known'].update(discover())
    candidates = [
        x for x in state['known'].values()
        if eligible(x, today) and overlaps_date_range(x, args.date_from, args.date_to)
    ]
    pending = [x for x in candidates if x.get('zrodlo') not in ADAPTERS]
    jobs = []
    for x in candidates:
        if x.get('zrodlo') not in ADAPTERS:
            continue
        if args.backfill or args.date_from is not None or auto_fetch_due(x, state['attempts'], today):
            jobs.append(x)
    jobs = list(unique_jobs(jobs))
    jobs.sort(key=lambda x: (state['attempts'].get(x['url'], {}).get('date', ''), x['data_od'], x.get('zrodlo', '')))
    if args.limit:
        jobs = jobs[:args.limit]
    errors = []
    with requests.Session() as session:
        for index, item in enumerate(jobs):
            source = item.get('zrodlo')
            try:
                result = ADAPTERS[source](item, session)
                previous = state['results'].get(result['id'])
                # Preserve last good data on partial/regressed response; disable automatic publishing.
                if previous and (len(result['mecze']) < len(previous['mecze']) or (previous['gotowy'] and not result['gotowy'])):
                    previous['gotowy'] = False
                    previous['uwagi'] = sorted(set(previous['uwagi'] + ['Nowszy odczyt jest niepełny — zachowano poprzednie wyniki']))
                else:
                    state['results'][result['id']] = result
                state['attempts'][item['url']] = {'date': today.isoformat(), 'ready': result['gotowy']}
            except Exception as exc:
                errors.append({'url': item['url'], 'source': source, 'error': type(exc).__name__})
                if source == 'PLT' and type(exc) is ValueError:
                    errors[-1]['message'] = str(exc)[:200]
                state['attempts'][item['url']] = {'date': today.isoformat(), 'ready': False}
            print(f"{source or 'SOURCE'} {index+1}/{len(jobs)}", flush=True)
            save(OUT / 'stan.json', state)
            time.sleep(0.25)

    posts = [article(t, metadata_for_result(t, state['known']))
             for t in state['results'].values() if eligible_news_result(t)]
    posts.sort(key=lambda x: (x['date_end'], x['id']))
    # Weekly window is Friday–Monday; delayed results use backfill/manual import or retry queue.
    monday = today - timedelta(days=(today.weekday() - 0) % 7)
    weekend_start = monday - timedelta(days=3)
    feed = {
        'schema_version': 1,
        'generated_at': now.isoformat(),
        'run_date': (today if args.backfill or args.date_from is not None else monday_anchor).isoformat(),
        'cutoff_exclusive': CUTOFF.isoformat(),
        'weekend_start': weekend_start.isoformat(),
        'weekend_end': monday.isoformat(),
        'supported_sources': list(ADAPTERS),
        'posts': posts,
    }
    save(OUT / 'stan.json', state)
    save(OUT / 'selected_catalog.json', project_result_catalog(state))
    save(OUT / 'feed.json', feed)
    report = {
        'generated_at': now.isoformat(),
        'attempted': len(jobs),
        'errors': errors,
        'ready': sum(x['ready'] for x in posts),
        'needs_review': sum(not x['ready'] for x in posts),
        'awaiting_adapter': dict(Counter(x['zrodlo'] for x in pending)),
    }
    for source, key in (('PLT', 'plt'), ('Cuply', 'cuply'), ('Kluby.org', 'kluby'), ('PZT TOP', 'pzt')):
        report[f'remaining_unfetched_{key}'] = sum(
            x['url'] not in state['attempts'] for x in candidates if x.get('zrodlo') == source
        )
    save(OUT / 'raport.json', report)
    if errors:
        print('Some source requests failed; last good results preserved.', flush=True)


if __name__ == '__main__':
    main()
