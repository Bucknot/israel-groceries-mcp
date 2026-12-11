#!/usr/bin/env python3
"""Deterministic Israeli supermarket price comparator (barcode-matched across 31 chains):
1. Resolves canonical barcode via Rami Levy catalog (or PriceIL fallback) for exact apples-to-apples matching.
2. Fetches live Shufersal Online + PriceIL (31 chains incl. Tiv Taam, Wolt Market, local city branches) in parallel.
"""
import argparse, concurrent.futures, json, os, urllib.parse, urllib.request
from pathlib import Path

UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
LIST_FILE = Path(os.environ.get('GROCERIES_LIST_FILE', Path.home() / '.local/state/groceries-mcp/groceries.json')).expanduser()
DEFAULT_CITY = os.environ.get('GROCERIES_DEFAULT_CITY', 'תל אביב')

PREFERRED_CHAINS = [
    ('שופרסל', ['שופרסל']),
    ('רמי לוי', ['רמי לוי']),
    ('טיב טעם', ['טיב טעם']),
    ('וולט מרקט', ['וולט מרקט', 'wolt']),
]

def _get_json(url, data=None, headers=None, timeout=8):
    h = {'User-Agent': UA, 'Accept': 'application/json'}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))

def search_ramilevy(query, limit=3):
    try:
        data = _get_json(
            'https://www.rami-levy.co.il/api/catalog',
            data=json.dumps({'q': query, 'store': '331', 'aggs': 1}).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
        )
        out = []
        for item in data.get('data', [])[:limit]:
            p = item.get('price', {})
            price = p.get('price') if isinstance(p, dict) else None
            if price is None:
                continue
            out.append({
                'name': (item.get('name') or '').strip(),
                'price': float(price),
                'barcode': str(item.get('barcode') or '').strip(),
            })
        return out
    except Exception:
        return []

def search_shufersal(query, barcode=''):
    # Prefer exact barcode lookup; fall back to text search
    for q in ([barcode, query] if barcode else [query]):
        if not q:
            continue
        try:
            url = f'https://www.shufersal.co.il/online/he/search/results?q={urllib.parse.quote(q)}&limit=3'
            data = _get_json(url)
            results = data.get('results', [])
            if results:
                item = results[0]
                price = item.get('price', {}).get('value')
                if price is not None:
                    ppu = item.get('pricePerUnit', {}).get('formattedValue', '')
                    brand = item.get('brandName') or ''
                    name = item.get('name', '').strip()
                    return {
                        'name': f'{name} ({brand})'.strip() if brand and brand not in name else name,
                        'price': float(price),
                        'ppu': ppu,
                        'exact': (q == barcode and bool(barcode)),
                    }
        except Exception:
            continue
    return None

def search_priceil_by_barcode(barcode, query=''):
    try:
        bc = barcode
        product_name = ''
        if not bc:
            res = _get_json(f'https://api.priceil.dev/products?q={urllib.parse.quote(query)}&limit=3')
            d = res.get('data') or {}
            best = d.get('bestMatch') or (d.get('allOthers') or [None])[0]
            if not best:
                return None
            bc = best.get('itemCode')
            product_name = best.get('itemName', '')
        pr_res = _get_json(f'https://api.priceil.dev/products/{bc}/prices', timeout=10)
        d2 = pr_res.get('data') or {}
        if not product_name:
            product_name = (d2.get('product') or {}).get('itemName', query)
        prices = d2.get('prices') or []
        if not prices:
            return None

        by_chain = {}
        local_city = []
        for p in prices:
            try:
                val = float(p['price'])
            except Exception:
                continue
            if val <= 0:
                continue
            chain = (p.get('chain') or '').strip()
            sname = (p.get('storeName') or '').strip()
            city = (p.get('city') or '').strip()
            if not chain:
                if any(k in sname for k in ('שלי', 'דיל', 'אקספרס', 'שופרסל', 'BE')):
                    chain = 'שופרסל'
                else:
                    continue  # skip unnamed/unknown chain noise
            if chain not in by_chain or val < by_chain[chain]['price']:
                by_chain[chain] = {'chain': chain, 'price': val, 'store': sname, 'city': city}
            if DEFAULT_CITY and (DEFAULT_CITY in city or DEFAULT_CITY in sname):
                local_city.append({'chain': chain, 'price': val, 'store': sname})

        preferred = {}
        for label, keys in PREFERRED_CHAINS:
            matches = [v for k, v in by_chain.items() if any(kw in k.lower() for kw in keys)]
            if matches:
                preferred[label] = min(matches, key=lambda x: x['price'])

        all_sorted = sorted(by_chain.values(), key=lambda x: x['price'])
        local_city.sort(key=lambda x: x['price'])
        return {
            'barcode': bc,
            'name': product_name,
            'chain_count': len(by_chain),
            'preferred': preferred,
            'cheapest_all': all_sorted[:3],
            'local_city': local_city[:2],
        }
    except Exception:
        return None

def compare_one(query):
    rl_list = search_ramilevy(query, 2)
    rl = rl_list[0] if rl_list else None
    bc = rl['barcode'] if rl and rl.get('barcode') else ''
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f_sh = ex.submit(search_shufersal, query, bc)
        f_pi = ex.submit(search_priceil_by_barcode, bc, query)
        sh = f_sh.result()
        pi = f_pi.result()
    return sh, rl, pi

def cmd_compare(args):
    q = ' '.join(args.query).strip()
    sh, rl, pi = compare_one(q)
    title = (pi['name'] if pi and pi.get('name') else (rl['name'] if rl else q))
    lines = [f'🏷️ **השוואת מחירים: {title}**']

    lines.append('\n**הרשתות שלכם:**')
    candidates = []
    if sh and (sh.get('exact') or not (pi and 'שופרסל' in pi['preferred'])):
        ppu = f' ({sh["ppu"]})' if sh.get('ppu') else ''
        lines.append(f'• **שופרסל אונליין:** ₪{sh["price"]:.2f}{ppu}')
        candidates.append(('שופרסל', sh['price']))
    elif pi and 'שופרסל' in pi['preferred']:
        hit = pi['preferred']['שופרסל']
        lines.append(f'• **שופרסל:** ₪{hit["price"]:.2f} ({hit["store"]})')
        candidates.append(('שופרסל', hit['price']))

    if rl:
        lines.append(f'• **רמי לוי אונליין:** ₪{rl["price"]:.2f}')
        candidates.append(('רמי לוי', rl['price']))
    elif pi and 'רמי לוי' in pi['preferred']:
        hit = pi['preferred']['רמי לוי']
        lines.append(f'• **רמי לוי:** ₪{hit["price"]:.2f} ({hit["store"]})')
        candidates.append(('רמי לוי', hit['price']))

    if pi:
        for label in ('טיב טעם', 'וולט מרקט'):
            hit = pi['preferred'].get(label)
            if hit:
                lines.append(f'• **{label}:** ₪{hit["price"]:.2f} ({hit["store"]})')
                candidates.append((label, hit['price']))

        lines.append(f'\n**הכי זול מבין {pi["chain_count"]} רשתות:**')
        for c in pi['cheapest_all']:
            lines.append(f'• {c["chain"]}: **₪{c["price"]:.2f}**')
        if pi['local_city']:
            g0 = pi['local_city'][0]
            lines.append(f'📍 **ב{DEFAULT_CITY}:** {g0["chain"]} ({g0["store"]}) — **₪{g0["price"]:.2f}**')

    if len(candidates) >= 2:
        best = min(candidates, key=lambda x: x[1])
        worst = max(candidates, key=lambda x: x[1])
        diff = worst[1] - best[1]
        if diff >= 0.1:
            lines.append(f'\n💡 הכי זול אצלכם: **{best[0]}** (חיסכון של ₪{diff:.2f} מול {worst[0]})')

    print('\n'.join(lines))

def cmd_basket(_args):
    if not LIST_FILE.exists():
        print('רשימת הקניות ריקה.')
        return
    items = [i for i in json.loads(LIST_FILE.read_text(encoding='utf-8')) if not i.get('done')]
    if not items:
        print('אין פריטים פעילים ברשימה.')
        return

    totals = {'שופרסל': 0.0, 'רמי לוי': 0.0, 'טיב טעם': 0.0, 'וולט מרקט': 0.0}
    counts = {k: 0 for k in totals}
    lines = [f'🧮 **השוואת סל קניות ({len(items)} פריטים)**']

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [(it['name'], ex.submit(compare_one, it['name'])) for it in items[:25]]
        for name, fut in futs:
            sh, rl, pi = fut.result()
            row = {}
            if sh and (sh.get('exact') or not (pi and 'שופרסל' in pi['preferred'])): row['שופרסל'] = sh['price']
            if rl: row['רמי לוי'] = rl['price']
            if pi:
                for k in ('טיב טעם', 'וולט מרקט', 'שופרסל', 'רמי לוי'):
                    if k not in row and k in pi['preferred']:
                        row[k] = pi['preferred'][k]['price']
            parts = []
            for k in ('שופרסל', 'רמי לוי', 'טיב טעם', 'וולט מרקט'):
                if k in row:
                    totals[k] += row[k]
                    counts[k] += 1
                    parts.append(f'{k} ₪{row[k]:.2f}')
            lines.append(f'• **{name}:** ' + (' | '.join(parts) if parts else 'לא נמצא'))

    lines.append('\n**סיכום לפי רשת:**')
    ranked = [(k, totals[k], counts[k]) for k in totals if counts[k] > 0]
    ranked.sort(key=lambda x: (-x[2], x[1]))
    for k, tot, cnt in ranked:
        lines.append(f'• **{k}:** ₪{tot:.2f} ({cnt}/{len(items)} פריטים)')
    print('\n'.join(lines))

def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='cmd', required=True)
    pc = sub.add_parser('compare')
    pc.add_argument('query', nargs='+')
    pc.set_defaults(fn=cmd_compare)
    sub.add_parser('basket').set_defaults(fn=cmd_basket)
    args = p.parse_args()
    args.fn(args)

if __name__ == '__main__':
    main()
