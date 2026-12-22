#!/usr/bin/env python3
"""
MEX Fare Radar - the robot.

What it does, in plain words:
1. Reads the public RSS feeds of flight-deal websites (the same feeds
   feed-reader apps use - no scraping, no logins).
2. Keeps only deals that mention Mexico City / MEX / Ciudad de Mexico,
   and throws away anything about NLU / Felipe Angeles / Toluca
   (Dan flies from MEX only).
3. Saves every MEX deal it finds to data/deals.json (the website reads
   that file), newest first, max 100.
4. If a NEW deal looks crazy - a mistake/error fare, or priced at
   roughly US$300 per person or less - it buzzes Dan's phone through
   ntfy (https://ntfy.sh/<NTFY_TOPIC>).

Alert rule (kept simple on purpose):
- Mistake/error-fare keyword in the title  -> always buzz.
- Price found and <= ~300 USD equivalent  -> buzz.
  (Rough guide: <=$80 domestic, <=$200 US/Canada, <=$300 international.
   We can't reliably tell the destination region from a headline, so
   one $300 line is used; the website shows everything either way.)
- No price in the headline and no mistake keyword -> saved to the
  website, no buzz.

Prices in deal headlines are per person, roundtrip, unless stated
otherwise by the source. Always verify on the booking page - crazy
fares can vanish in minutes.

Stdlib only. Feed failures are logged and skipped; the script exits 0
so one broken feed never kills the robot.

Usage:
    python3 scripts/check_deals.py           # normal check
    python3 scripts/check_deals.py --test    # send one test ntfy buzz
"""

import hashlib
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEALS_FILE = ROOT / "data" / "deals.json"
SEEN_FILE = ROOT / "data" / "seen.json"
BEST5_FILE = ROOT / "data" / "best5.json"

FEEDS = [
    ("Fly4Free", "https://www.fly4free.com/feed/"),
    ("The Flight Deal", "https://www.theflightdeal.com/feed/"),
    ("Thrifty Traveler", "https://www.thriftytraveler.com/feed/"),
    ("Fare Deal Alert", "https://www.faredealalert.com/feed/"),
    ("Travel Pirates", "https://www.travelpirates.com/feed/"),
    # Secret Flying blocks bots with 403; included anyway, fails gracefully.
    ("Secret Flying", "https://www.secretflying.com/feed/"),
]

# Origin-ish Mexico City mention.
MEX_RE = re.compile(r"mexico city|ciudad de m[eé]xico|\bMEX\b", re.IGNORECASE)
# Airports Dan does NOT want.
EXCLUDE_RE = re.compile(r"\bNLU\b|felipe [aá]ngeles|toluca|\bTLC\b", re.IGNORECASE)
MISTAKE_RE = re.compile(
    r"error fare|mistake fare|pricing error|glitch fare|error price",
    re.IGNORECASE,
)

# Price in a headline: $199, €149, MX$2,999, 199 USD, etc.
PRICE_RE = re.compile(
    r"(MX\$|US\$|\$|€|£)\s?([0-9]{1,3}(?:[,\.][0-9]{3})*(?:\.[0-9]{1,2})?|[0-9]+)"
    r"|([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\s?(USD|EUR|MXN|dollars|euros)",
    re.IGNORECASE,
)

# Very rough conversion to USD, just for the <=300 alert line.
TO_USD = {"$": 1.0, "US$": 1.0, "USD": 1.0, "DOLLARS": 1.0,
          "€": 1.08, "EUR": 1.08, "EUROS": 1.08,
          "£": 1.27, "MX$": 0.058, "MXN": 0.058}

ALERT_MAX_USD = 300
MAX_DEALS = 100
MAX_BUZZ_PER_RUN = 3  # first run / busy feed: never flood the phone

# Direction check. Feeds also post deals TO Mexico City (e.g. "Flights to
# Mexico City from $99") - those must not buzz as if they depart MEX.
# Only a clear Mexico City origin buzzes; ambiguous mentions are saved to
# the website only, and clear inbound deals are dropped entirely.
_CITY = r"(?:mexico city|ciudad de m[eé]xico|\bMEX\b)"
ORIGIN_RE = re.compile(
    r"\b(?:from|desde)\s+" + _CITY +
    r"|" + _CITY + r"(?:,\s*mexico)?\s+(?:to|a|-|–|—|→)\s" +
    r"|\bdepart(?:ing|ures?)?\s+(?:from\s+)?" + _CITY +
    r"|\bsaliendo de\s+" + _CITY,
    re.IGNORECASE,
)
DESTINATION_RE = re.compile(
    r"\bto\s+" + _CITY + r"\b|\bvisit\s+" + _CITY +
    r"|\bflights?\s+to\s+" + _CITY,
    re.IGNORECASE,
)


def direction(title, desc):
    """'origin' (departs MEX), 'destination' (flies TO MEX), or 'unclear'."""
    if ORIGIN_RE.search(title):
        return "origin"
    if DESTINATION_RE.search(title):
        return "destination"
    if ORIGIN_RE.search(desc or ""):
        return "origin"
    if DESTINATION_RE.search(desc or ""):
        return "destination"
    return "unclear"


USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
    "Mobile/15E148 Safari/604.1"
)


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def parse_price(text):
    """Return (amount, currency_symbol, usd_estimate) or (None, None, None)."""
    m = PRICE_RE.search(text or "")
    if not m:
        return None, None, None
    if m.group(1):  # symbol first: $199
        symbol, amount_raw = m.group(1), m.group(2)
    else:           # amount first: 199 USD
        amount_raw, symbol = m.group(3), m.group(4)
    try:
        amount = float(amount_raw.replace(",", ""))
    except (ValueError, AttributeError):
        return None, None, None
    if amount <= 0:
        return None, None, None
    rate = TO_USD.get(symbol.upper(), 1.0)
    return amount, symbol, round(amount * rate, 2)


def fetch_feed(name, url):
    """Return list of (title, link, description); [] on any failure."""
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/rss+xml, application/xml, text/xml, */*",
            },
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = resp.read()
        root = ET.fromstring(data)
    except Exception as exc:
        print(f"[feed] {name}: could not read ({exc}) - skipping")
        return []
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = re.sub(r"<[^>]+>", " ", item.findtext("description") or "")
        desc = re.sub(r"\s+", " ", desc).strip()
        if title and link:
            items.append((title, link, desc))
    print(f"[feed] {name}: {len(items)} posts")
    return items


def send_ntfy(title, body, click_url=None, priority="high", tags="airplane"):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        print("[ntfy] NTFY_TOPIC is not set - skipping phone buzz.")
        print("       (On GitHub: Settings > Secrets and variables > Actions")
        print("        > New repository secret > NTFY_TOPIC)")
        return False
    headers = {
        "Title": title.encode("utf-8", "ignore").decode("latin-1", "ignore"),
        "Priority": priority,
        "Tags": tags,
    }
    if click_url:
        headers["Click"] = click_url
    req = urllib.request.Request(
        f"https://ntfy.sh/{topic}",
        data=body.encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            print(f"[ntfy] buzz sent (HTTP {resp.status}): {title}")
        return True
    except Exception as exc:
        print(f"[ntfy] could not send buzz ({exc})")
        return False


def deal_key(link, title):
    return hashlib.sha256((link or title).encode("utf-8")).hexdigest()[:16]


def is_alert_worthy(deal):
    if deal.get("direction") != "origin":
        return False  # unclear direction: website only, no buzz
    if deal["mistake"]:
        return True
    usd = deal.get("price_usd_estimate")
    return usd is not None and usd <= ALERT_MAX_USD


def main():
    if "--test" in sys.argv:
        ok = send_ntfy(
            "MEX Fare Radar test",
            "It works. This is how a crazy Mexico City (MEX) deal will buzz "
            "your phone. Prices are per person. Tap to open ntfy.",
            click_url="https://ntfy.sh",
            priority="default",
            tags="white_check_mark,airplane",
        )
        print("[test] done." if ok else "[test] no buzz sent (see above).")
        return 0

    deals = load_json(DEALS_FILE, [])
    if not isinstance(deals, list):
        deals = []
    seen = load_json(SEEN_FILE, [])
    if not isinstance(seen, list):
        seen = []
    seen_set = set(seen)

    new_deals = []
    for source, url in FEEDS:
        for title, link, desc in fetch_feed(source, url):
            text = f"{title} {desc}"
            if not MEX_RE.search(text):
                continue
            if EXCLUDE_RE.search(text):
                print(f"[skip] not MEX (NLU/Toluca): {title}")
                continue
            dirn = direction(title, desc)
            if dirn == "destination":
                print(f"[skip] flies TO Mexico City, not from MEX: {title}")
                continue
            key = deal_key(link, title)
            if key in seen_set:
                continue
            seen_set.add(key)
            amount, symbol, usd = parse_price(title)
            if amount is None:
                amount, symbol, usd = parse_price(desc)
            deal = {
                "id": key,
                "title": title,
                "link": link,
                "source": source,
                "price": amount,
                "currency": symbol,
                "price_usd_estimate": usd,
                "mistake": bool(MISTAKE_RE.search(text)),
                "direction": dirn,
                "found_at": now_iso(),
            }
            new_deals.append(deal)
            print(f"[new] {source}: {title}")

    # Buzz for the crazy ones first (mistake fares, then cheapest),
    # capped so a first run against a full feed can't flood the phone.
    buzzable = [d for d in new_deals if is_alert_worthy(d)]
    buzzable.sort(key=lambda d: (not d["mistake"],
                                 d["price_usd_estimate"] is None,
                                 d["price_usd_estimate"] or 0))
    buzz_ids = {d["id"] for d in buzzable[:MAX_BUZZ_PER_RUN]}
    for deal in new_deals:
        if deal["id"] not in buzz_ids:
            print(f"[save-only] no buzz (price/direction/cap): {deal['title']}")
            continue
        if deal["price"] is not None:
            price_line = (
                f"{deal['currency']}{deal['price']:,.0f} per person"
                if deal["currency"] in ("$", "US$", "€", "£")
                else f"{deal['price']:,.0f} {deal['currency']} per person"
            )
        else:
            price_line = "Price in the post - check fast"
        kind = "MISTAKE FARE?" if deal["mistake"] else "Crazy cheap from MEX"
        send_ntfy(
            f"{kind}: {price_line}",
            f"{deal['title']}\n"
            f"From Mexico City (MEX), price per person. "
            f"Verify and book fast - these vanish.\n{deal['link']}",
            click_url=deal["link"],
            priority="urgent" if deal["mistake"] else "high",
            tags="rotating_light,airplane" if deal["mistake"] else "fire,airplane",
        )

    if new_deals:
        deals = (new_deals + deals)[:MAX_DEALS]
        save_json(DEALS_FILE, deals)
        save_json(SEEN_FILE, sorted(seen_set))
        print(f"[done] {len(new_deals)} new MEX deal(s); "
              f"{len(deals)} total on the website.")
    else:
        # Still write seen.json if it was missing/invalid, so the repo
        # always has both files; otherwise leave files untouched so the
        # workflow's commit step correctly no-ops.
        if not SEEN_FILE.exists():
            save_json(SEEN_FILE, sorted(seen_set))
        if not DEALS_FILE.exists():
            save_json(DEALS_FILE, deals)
        print("[done] no new Mexico City deals this check.")
    try:
        update_best5()
    except Exception as e:
        print(f"[best5] failed: {e}")
    return 0


# --- Best 5 right now (extra tab data; no phone buzzes from this) ---
BEST_RE = re.compile(
    r'"destination_city":"([A-Z]{3})","destination_name":"([^"]+)",'
    r'"country":"([^"]+)","min_price":([0-9.]+),"avg_price":[0-9.]+,'
    r'"fares":[0-9]+,"discount":([0-9.]+)'
)

def update_best5():
    """Scan current MEX fares, save top 5 by % below typical to data/best5.json."""
    urls = [
        "https://flycheapclub.com/en/from-mexico-city/reports/",
        "https://flycheapclub.com/en/from-mexico-city/reports/cheapest-destinations/",
    ]
    by_code = {}
    for u in urls:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 MEXFareRadar/1.0"})
            with urllib.request.urlopen(req, timeout=25) as r:
                body = r.read().decode("utf-8", "ignore")
        except Exception as e:
            print(f"[best5] skipped {u}: {e}")
            continue
        for code, dest, country, price, disc in BEST_RE.findall(body):
            price, disc = float(price), float(disc)
            d = {"dest": dest, "code": code, "country": country,
                 "price_mxn": price, "price_usd_est": round(price / 17.0),
                 "discount_pct": round(disc),
                 "link": "https://www.google.com/travel/flights?q=" +
                         urllib.parse.quote_plus(f"flights from Mexico City MEX to {dest}")}
            if code not in by_code or disc > by_code[code]["discount_pct"]:
                by_code[code] = d
    if not by_code:
        print("[best5] no data, keeping previous best5.json")
        return
    top = sorted(by_code.values(), key=lambda d: -d["discount_pct"])[:5]
    BEST5_FILE.parent.mkdir(parents=True, exist_ok=True)
    BEST5_FILE.write_text(json.dumps(
        {"updated_at": datetime.now(timezone.utc).isoformat(), "best5": top},
        indent=2, ensure_ascii=False))
    print(f"[best5] saved top {len(top)} from {len(by_code)} destinations")


if __name__ == "__main__":
    sys.exit(main())
