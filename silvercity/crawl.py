#!/usr/bin/env python3
"""
Silver City Games -> one JSON file of Magic singles in stock (name, set, number, price, stock), for ManaVault.

Polite by design:
  * follows https://silvercitygames.ca/robots.txt (reads only allowed pages; never /api/, /account, /cart, /checkout);
  * one request at a time, PAUSE seconds apart, identifies itself honestly (no browser disguise);
  * reads the set pages (48 cards each, ~700 pages for the whole store) once a day, and a capped number of single
    card pages a day for exact foil / non-foil prices, oldest first.
Output: silvercity/prices.json (see README) and silvercity/history/YYYY-MM.csv (only prices that changed).
Python 3 standard library only.
"""
import gzip, io, json, math, os, re, sys, time, unicodedata, urllib.error, urllib.request, urllib.robotparser
from datetime import datetime, timezone

BASE = "https://silvercitygames.ca"
UA = "ManaVault-price-check/1.0 (+https://github.com/kroniklyimmortal/manavault-agent)"
PAUSE = float(os.environ.get("SCG_PAUSE", "2.5"))          # seconds between requests
DETAIL_CAP = int(os.environ.get("SCG_DETAIL_CAP", "1500"))   # single-card pages per run
DETAIL_MAX_AGE_DAYS = 14
MAX_GROUPS = int(os.environ.get("SCG_MAX_GROUPS", "0"))      # 0 = all (a small number for testing)
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "prices.json")
HIST = os.path.join(HERE, "history")

robots = urllib.robotparser.RobotFileParser(BASE + "/robots.txt")
_last = [0.0]


def get(url, tries=4):
    if not robots.can_fetch(UA, url):
        raise PermissionError("robots.txt disallows " + url)
    for attempt in range(tries):
        wait = PAUSE - (time.time() - _last[0])
        if wait > 0: time.sleep(wait)
        _last[0] = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
                if r.headers.get("Content-Encoding") == "gzip": data = gzip.decompress(data)
                return data.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            if e.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                back = int(e.headers.get("Retry-After") or 0) or 30 * (attempt + 1)
                print(f"  {e.code} on {url}: waiting {back}s", flush=True); time.sleep(min(back, 600)); continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < tries - 1: time.sleep(20 * (attempt + 1)); continue
            raise


def rsc_text(page):
    """The page's embedded Next.js data as one string."""
    parts = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', page, re.S)
    return "".join(json.loads('"' + p + '"') for p in parts)


def json_at(text, key):
    """The JSON value right after the first `key` in text (e.g. '"response":')."""
    i = text.find(key)
    if i < 0: return None
    j = i + len(key)
    return json.JSONDecoder().raw_decode(text, j)[0]


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def scryfall_sets():
    req = urllib.request.Request("https://api.scryfall.com/sets", headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r: data = json.load(r)["data"]
    by = {}
    for s in sorted(data, key=lambda s: (s.get("digital", False), s.get("parent_set_code") is not None)):
        if s.get("digital"): continue
        by.setdefault(norm(s["name"]), s["code"])
    # The store's names that differ from Scryfall's.
    alias = {"secret lair drop series": "sld", "secret lair drop": "sld", "the list": "plst", "mystery booster": "mb1",
             "mystery booster playtest cards": "cmb1", "commander collection black": "cc2", "commander collection green": "cc1"}
    by.update(alias)
    # Which Commander / promo / art-series set belongs to which main set (Scryfall's parent_set_code).
    by["__children__"] = {}
    for s in data:
        if s.get("digital") or not s.get("parent_set_code"): continue
        kind = "art" if "Art Series" in s["name"] else s.get("set_type")
        by["__children__"].setdefault((s["parent_set_code"], kind), s["code"])
    return by


ORDINAL = {"4th": "fourth", "5th": "fifth", "6th": "sixth", "7th": "seventh", "8th": "eighth", "9th": "ninth", "10th": "tenth"}
EXTRA = {"the list reprints": "plst", "commander": "cmd", "timeshifted": "tsb", "ravnica allegiance guild kits": "gk2",
         "guilds of ravnica guild kits": "gk1", "outlaws of thunder junction the big score": "big",
         "march of the machine multiverse legends": "mul", "the brothers war retro frame artifacts": "brr",
         "secret lair showdown": "sls", "mystery booster 2 playtest cards": "mb2"}


def set_code(name, by):
    """Scryfall set code for the store's set name ("Commander: Zendikar Rising" -> znc), or None."""
    n = norm(name)
    if n in EXTRA: return EXTRA[n]
    m = re.match(r"^(.*?)\s*\(([A-Za-z0-9]{2,5})\)$", name)        # "Magic 2013 (M13)"
    tries = [n] + ([norm(m.group(1)), m.group(2).lower()] if m else [])
    first = n.split(" ")[0]
    if first in ORDINAL: tries.append(norm(ORDINAL[first] + " " + n[len(first):]))
    if ":" in name:
        head, tail = name.split(":", 1)
        h, t = norm(head), norm(tail)
        t = re.sub(r"\s*eternal legal$", "", t)
        kids = by.get("__children__", {})
        kind = {"commander": "commander", "promo pack": "promo", "art series": "art"}.get(h)
        if kind:
            # "Commander: Streets of New Capenna" is the Commander set whose main set is Streets of New Capenna (ncc).
            parent = by.get(t) or by.get(re.sub(r"^the ", "", t))
            allcodes = {v for k, v in by.items() if k != "__children__"}
            if parent and kind == "promo" and "p" + parent in allcodes: return "p" + parent
            if parent and (parent, kind) in kids: return kids[(parent, kind)]
            if parent and kind == "commander" and (parent, "commander") not in kids:
                for (pc, kk), code in kids.items():
                    if pc == parent and kk in ("commander",): return code
            names = {"commander": [t + " commander"], "promo": [t + " promos"], "art": [t + " art series"]}[kind]
            for k in names:
                if k in by: return by[k]
            return None      # never fall back to the main set for these
        if h == "universes beyond": tries += [t, t + " commander"]
        tries += [n.replace(" eternal legal", " eternal"), t, h + " " + t, t + " eternal"]
    codes = {v for k, v in by.items() if k != "__children__"}
    for k in tries:
        if k in by: return by[k]
        if len(k) <= 5 and k in codes: return k
    return None


def sitemap():
    xml = get(BASE + "/sitemap.xml")
    locs = re.findall(r"<loc>([^<]+)</loc>", xml)
    groups = [u for u in locs if re.match(re.escape(BASE) + r"/mtg/singles/[^/]+-g\d+$", u)]
    products = {}
    for u in locs:
        m = re.match(re.escape(BASE) + r"(/mtg/singles/[^/]+/[^/]+-p(\d+))$", u)
        if m: products[m.group(2)] = m.group(1)
    return groups, products


def group_items(url):
    items, page, pages = [], 1, 1
    while page <= pages:
        html = get(url if page == 1 else f"{url}?page={page}")
        if html is None: break
        resp = json_at(rsc_text(html), '"response":')
        if not resp or not resp.get("items"): break
        items += resp["items"]
        total = resp.get("total") or len(items)
        pages = math.ceil(total / 48)
        page += 1
    return items


def variants(path):
    html = get(BASE + path)
    if html is None: return None
    vs = json_at(rsc_text(html), '"variants":')
    out = []
    for v in vs or []:
        if (v.get("availableQty") or 0) <= 0: continue
        fin = (v.get("finish") or "").lower()
        fin = "foil" if fin in ("foil", "holofoil") else "etched" if "etch" in fin else "nonfoil"
        out.append({"f": fin, "c": v.get("condition"), "l": v.get("language"), "p": v.get("price"), "q": v.get("availableQty")})
    return out


def main():
    robots.read()
    started = datetime.now(timezone.utc)
    prev = {}
    if os.path.exists(OUT):
        with open(OUT) as f: prev = {i["id"]: i for i in json.load(f).get("items", [])}
    sets = scryfall_sets()
    groups, paths = sitemap()
    if MAX_GROUPS: groups = groups[:MAX_GROUPS]
    print(f"{len(groups)} set pages, {len(paths)} product pages listed", flush=True)
    items, unmatched = {}, set()
    for n, g in enumerate(groups, 1):
        try: got = group_items(g)
        except Exception as e: print(f"  skip {g}: {e}", flush=True); continue
        for it in got:
            pid = str(it.get("productId") or it.get("inventoryId"))
            code = set_code(it.get("setName") or "", sets)
            if code is None: unmatched.add(it.get("setName"))
            items[pid] = {
                "id": pid, "name": it.get("name"), "set": code, "setName": it.get("setName"), "num": str(it.get("number") or ""),
                "min": it.get("minPrice"), "max": it.get("maxPrice"), "qty": it.get("availableQty"),
                "printings": it.get("printings") or [], "conds": it.get("conditions") or [],
                "url": paths.get(pid) or f"/products?search={urllib.request.quote(it.get('name') or '')}",
            }
        if n % 25 == 0: print(f"  {n}/{len(groups)} sets, {len(items)} cards", flush=True)
    # Exact variants: kept from the last run while the listing is unchanged and not too old; the rest, oldest first, up to the cap.
    today = started.strftime("%Y-%m-%d")
    need = []
    for pid, it in items.items():
        old = prev.get(pid)
        if old and old.get("v") is not None and old.get("min") == it["min"] and old.get("max") == it["max"] and old.get("qty") == it["qty"] \
                and (started - datetime.fromisoformat(old.get("vAt", "2000-01-01") + "T00:00:00+00:00")).days < DETAIL_MAX_AGE_DAYS:
            it["v"], it["vAt"] = old["v"], old["vAt"]
        elif len(it["printings"]) > 1 and pid in paths:
            need.append((old.get("vAt", "") if old else "", pid))
    need.sort()
    for k, (_, pid) in enumerate(need[:DETAIL_CAP], 1):
        try:
            v = variants(paths[pid])
            if v is not None: items[pid]["v"], items[pid]["vAt"] = v, today
        except Exception as e: print(f"  detail {pid}: {e}", flush=True)
        if k % 100 == 0: print(f"  {k}/{min(len(need), DETAIL_CAP)} card pages", flush=True)
    out = sorted(items.values(), key=lambda i: int(i["id"]) if i["id"].isdigit() else 0)
    with open(OUT, "w") as f:
        json.dump({"store": "Silver City Games", "base": BASE, "updated": started.strftime("%Y-%m-%dT%H:%M:%SZ"), "count": len(out),
                   "unmatchedSets": sorted(s for s in unmatched if s), "items": out}, f, separators=(",", ":"), ensure_ascii=False)
    # History: one line per card whose price or stock changed (or that appeared / sold out).
    os.makedirs(HIST, exist_ok=True)
    changed = []
    for pid, it in items.items():
        o = prev.get(pid)
        if not o or (o.get("min"), o.get("max"), o.get("qty")) != (it["min"], it["max"], it["qty"]):
            changed.append(f'{today},{pid},{it["min"]},{it["max"]},{it["qty"]}')
    changed += [f"{today},{pid},,,0" for pid in prev if pid not in items]
    with open(os.path.join(HIST, started.strftime("%Y-%m") + ".csv"), "a") as f:
        if f.tell() == 0: f.write("date,id,min_cents,max_cents,qty\n")
        f.write("".join(l + "\n" for l in changed))
    print(f"done: {len(out)} cards, {sum(1 for i in out if 'v' in i)} with exact variants, {len(changed)} changes, "
          f"{len(unmatched)} sets not matched to Scryfall, {(datetime.now(timezone.utc) - started).seconds // 60} min", flush=True)


if __name__ == "__main__":
    sys.exit(main())
