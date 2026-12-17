#!/usr/bin/env python3
"""
Hlídač error fares / business akcí do Japonska -> push notifikace na Android (ntfy).

Jen standardní knihovna Pythonu (žádné pip install).

Použití:
  python hlidac.py              # normální běh (pošle notifikace na nové shody)
  python hlidac.py --dry-run    # jen vypíše, co by poslal (nic neposílá, neukládá stav)
  python hlidac.py --test       # pošle testovací notifikaci na telefon
  python hlidac.py --all        # dry-run přes všechny položky ve feedech (i staré) - ladění filtrů

Nastavení přes proměnné prostředí:
  NTFY_TOPIC   (povinné)  tajný název kanálu v ntfy, např. lukas-letenky-8f3k2x9q
  NTFY_SERVER  (volitelné) výchozí https://ntfy.sh
  STATE_FILE   (volitelné) výchozí seen.json
"""
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

# ---------------------------------------------------------------------------
# KONFIGURACE
# ---------------------------------------------------------------------------

# local=True -> web je zaměřený na odlety z ČR/SK/okolí, odlet se nemusí kontrolovat
FEEDS = [
    {"name": "Pelipecky.cz",   "url": "https://www.pelipecky.cz/feed/",   "local": True},
    {"name": "Pelipecky.sk",   "url": "https://www.pelipecky.sk/feed/",   "local": True},
    {"name": "Cestujlevne",    "url": "https://www.cestujlevne.com/feed", "local": True},
    {"name": "Zaletsi.cz",     "url": "https://zaletsi.cz/feed/",         "local": True},
    {"name": "Fly4free.com",   "url": "https://www.fly4free.com/feed/",   "local": False},
    {"name": "Fly4free.pl",    "url": "https://www.fly4free.pl/feed/",    "local": False},
    {"name": "Premium-flights","url": "https://www.premium-flights.com/feed/", "local": False},
    {"name": "Travel-Dealz.eu","url": "https://www.travel-dealz.eu/feed", "local": False},
    {"name": "Travel-Dealz.de","url": "https://www.travel-dealz.de/feed/","local": False},
    {"name": "Urlaubspiraten", "url": "https://www.urlaubspiraten.de/feed","local": False},
]

# Klíčová slova se porovnávají bez diakritiky a malými písmeny (podřetězce).
JAPAN = [
    "japan", "japonsk", "japonia", "japonii", "japonsko", "japonska",
    "tokyo", "tokio", "tokia", "tokiu", "osaka", "osaky", "osace", "osaku",
    "kyoto", "kjoto", "kjota", "nagoya", "nagoja", "sapporo",
    "fukuoka", "okinawa", "haneda", "narita", "kansai", "hiroshima", "hirosim",
]
# letištní kódy - hledají se jako samostatná slova VELKÝMI písmeny
JAPAN_CODES = ["TYO", "NRT", "HND", "KIX", "ITM", "NGO", "CTS", "FUK", "OKA", "HIJ", "OSA"]

BUSINESS = [
    "business", "biznes", "byznys", "first class", "prvni trid", "first-class",
    "lie-flat", "lie flat", "flat bed", "qsuite", "premium economy",
]

ERROR = [
    "error fare", "mistake fare", "error-fare", "fare error", "price error",
    "chybn", "chybov", "chyba v cen", "chybu v cen", "chybka",
    "blad taryf", "bledna taryf", "blednej cen", "pomylka",
    "fehlerpreis", "preisfehler", "fehlertarif",
    "glitch", "fuel dump", "bug fare",
]

# Odlety, které nás zajímají (pro mezinárodní feedy)
ORIGIN = [
    "prague", "praha", "prahy", "praze", "z ceska", "czech republic", "czechia",
    "vienna", "viden", "vidne", "wien ", "wien,", "rakousk",
    "munich", "mnichov", "munchen", "nuremberg", "norimberk", "nurnberg",
    "frankfurt", "berlin", "dresden", "drazdan", "leipzig", "lipsk",
    "warsaw", "varsav", "warszaw", "krakow", "katowic", "wroclaw", "vratislav", "poland", "polsk",
    "budapest", "budapes", "bratislav", "kosic", "slovakia", "slovensk",
    "linz", "salzburg", "graz",
]

# Příspěvky, které nejsou o letenkách (hledá se v titulku) -> ignorovat
EXCLUDE = [
    "hotel", "apartment", "apartman", "kreuzfahrt", "cruise", "plavb", "esim",
    "gutschein", "kreditkart", "credit card", "/nacht", "per night", "za noc",
    "zajezd", "all inclusive", "pauschalreise",
]

# Které typy upozornění posílat (True/False)
ALERTS = {
    "error_japan":     True,   # 🚨 error fare do Japonska (odkudkoliv)
    "business_japan":  True,   # 🔥 business do Japonska z okolí
    "error_near":      True,   # ⚠️ error fare z okolí kamkoliv
    "japan_near":      True,   # ✈️ jakákoliv akce do Japonska z okolí (i economy)
    "business_japan_far": False,  # business do Japonska z jiného odletu v Evropě
}

USER_AGENT = "Mozilla/5.0 (hlidac-letenek; osobni RSS ctecka)"

# ---------------------------------------------------------------------------


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower().replace("ł", "l")


def has_any(text_norm: str, words) -> bool:
    return any(w in text_norm for w in words)


def strip_html(s: str) -> str:
    s = (s or "").replace("<![CDATA[", "").replace("]]>", "")
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def parse_feed(raw: bytes):
    """Vrátí list dictů {id, title, link, text, published} pro RSS 2.0 i Atom."""
    items = []
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return parse_feed_loose(raw)
    ns_atom = "{http://www.w3.org/2005/Atom}"
    ns_content = "{http://purl.org/rss/1.0/modules/content/}"

    for it in root.iter("item"):
        title = strip_html(it.findtext("title") or "")
        link = (it.findtext("link") or "").strip()
        guid = (it.findtext("guid") or link).strip()
        desc = strip_html(it.findtext("description") or "")
        content = strip_html(it.findtext(f"{ns_content}encoded") or "")[:3000]
        cats = " ".join((c.text or "") for c in it.findall("category"))
        pub = it.findtext("pubDate")
        items.append({"id": guid or link, "title": title, "link": link,
                      "text": f"{title} {desc} {cats} {content}", "published": pub})

    for it in root.iter(f"{ns_atom}entry"):
        title = strip_html(it.findtext(f"{ns_atom}title") or "")
        link_el = it.find(f"{ns_atom}link")
        link = link_el.get("href") if link_el is not None else ""
        guid = (it.findtext(f"{ns_atom}id") or link).strip()
        summ = strip_html(it.findtext(f"{ns_atom}summary") or it.findtext(f"{ns_atom}content") or "")
        cats = " ".join(c.get("term", "") for c in it.findall(f"{ns_atom}category"))
        pub = it.findtext(f"{ns_atom}updated") or it.findtext(f"{ns_atom}published")
        items.append({"id": guid, "title": title, "link": link,
                      "text": f"{title} {summ} {cats}", "published": pub})
    return items


def parse_feed_loose(raw: bytes):
    """Záložní parser pro rozbité XML (regexy přes <item>)."""
    text = raw.decode("utf-8", errors="replace")
    items = []

    def tag(block, name):
        m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", block, re.S)
        if not m:
            return ""
        v = m.group(1)
        v = re.sub(r"^\s*<!\[CDATA\[(.*)\]\]>\s*$", r"\1", v, flags=re.S)
        return v

    for block in re.findall(r"<item\b.*?</item>", text, re.S):
        title = strip_html(tag(block, "title"))
        link = strip_html(tag(block, "link"))
        guid = strip_html(tag(block, "guid")) or link
        desc = strip_html(tag(block, "description"))
        cats = " ".join(strip_html(c) for c in re.findall(r"<category[^>]*>(.*?)</category>", block, re.S))
        items.append({"id": guid, "title": title, "link": link,
                      "text": f"{title} {desc} {cats}", "published": tag(block, "pubDate")})
    return items


PRICE_RE = re.compile(
    r"(€\s?\d[\d\s.,]*|\d[\d\s.,]*\s?(?:€|eur|kč|czk|zł|pln|eur)\b)", re.IGNORECASE)


def find_price(title: str) -> str:
    m = PRICE_RE.search(title)
    return m.group(0).strip() if m else ""


def classify(item, local: bool):
    """Vrátí (klíč_alertu, priorita, emoji, popis) nebo None."""
    t = norm(item["text"])
    if has_any(norm(item["title"]), EXCLUDE):
        return None
    raw = item["text"]
    japan = has_any(t, JAPAN) or any(re.search(rf"\b{c}\b", raw) for c in JAPAN_CODES)
    biz = has_any(t, BUSINESS)
    err = has_any(t, ERROR)
    near = local or has_any(t, ORIGIN)

    if japan and err and ALERTS["error_japan"]:
        return "error_japan", 5, "rotating_light", "🚨 ERROR FARE – Japonsko"
    if japan and biz and near and ALERTS["business_japan"]:
        return "business_japan", 5, "fire", "🔥 Business do Japonska"
    if err and near and ALERTS["error_near"]:
        return "error_near", 4, "warning", "⚠️ Error fare z okolí"
    if japan and near and ALERTS["japan_near"]:
        return "japan_near", 3, "airplane", "✈️ Akce do Japonska"
    if japan and biz and ALERTS["business_japan_far"]:
        return "business_japan_far", 2, "airplane", "Business do Japonska (jiný odlet)"
    return None


def notify(title: str, message: str, link: str = "", priority: int = 3, tags: str = ""):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        raise SystemExit("Chybí proměnná NTFY_TOPIC.")
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    payload = {"topic": topic, "title": title[:250], "message": message[:3500],
               "priority": priority}
    if tags:
        payload["tags"] = [tags]
    if link:
        payload["click"] = link
        payload["actions"] = [{"action": "view", "label": "Otevřít", "url": link}]
    req = urllib.request.Request(server, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()


def load_state(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_state(path, state):
    state["seen"] = state["seen"][-5000:]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=0)


def main():
    args = set(sys.argv[1:])
    dry = "--dry-run" in args or "--all" in args
    state_path = os.environ.get("STATE_FILE", "seen.json")

    if "--test" in args:
        notify("✅ Hlídač letenek funguje", "Testovací notifikace z hlidac.py.",
               "https://www.fly4free.com", 3, "white_check_mark")
        print("Testovací notifikace odeslána.")
        return

    state = load_state(state_path)
    first_run = state is None
    if first_run:
        state = {"seen": []}
    seen = set(state["seen"])

    hits, errors = [], []
    for feed in FEEDS:
        try:
            items = parse_feed(fetch(feed["url"]))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{feed['name']}: {e}")
            continue
        for it in items:
            key = it["id"] or it["link"]
            is_new = key not in seen
            if is_new:
                state["seen"].append(key)
                seen.add(key)
            if not is_new and "--all" not in args:
                continue
            c = classify(it, feed["local"])
            if c:
                hits.append((c, it, feed))

    # seřadit podle priority (nejdůležitější první)
    hits.sort(key=lambda h: -h[0][1])

    for (key, prio, tag, label), it, feed in hits:
        price = find_price(it["title"])
        title = f"{label}{' · ' + price if price else ''}"
        msg = f"{it['title']}\n— {feed['name']}"
        if dry or first_run:
            print(f"[P{prio}] {title}\n    {it['title']}\n    {it['link']}  ({feed['name']})")
        else:
            try:
                notify(title, msg, it["link"], prio, tag)
                time.sleep(1)
            except Exception as e:  # noqa: BLE001
                errors.append(f"ntfy: {e}")

    for e in errors:
        print("CHYBA:", e, file=sys.stderr)

    if not dry:
        if first_run:
            notify("✅ Hlídač letenek spuštěn",
                   f"Sleduji {len(FEEDS)} webů. Stávající příspěvky ({len(seen)}) jsem jen zapsal, "
                   "upozorním na nové.", "", 2, "white_check_mark")
        save_state(state_path, state)
    print(f"Hotovo. Shod: {len(hits)}, chyb feedů: {len(errors)}, první běh: {first_run}")


if __name__ == "__main__":
    main()
