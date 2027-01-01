"""Reads the newest 'Exchange Rate' AIP Supplement from TCAA and writes rate.json."""
import datetime as dt, io, json, re, sys
from html import unescape
from urllib.parse import quote, unquote, urljoin
import requests
from pypdf import PdfReader

PAGE = "https://www.tcaa.go.tz/publications/aip-supplement"

def get(url):
    r = requests.get(url, timeout=60, headers={"User-Agent": "Mozilla/5.0 rate-check"})
    r.raise_for_status()
    return r

def links(html):
    for href in re.findall(r'href\s*=\s*["\']([^"\']+?\.pdf)["\']', html, re.I):
        url = unescape(href).strip()
        if re.search(r"exchange[\s_-]*rate", unquote(url), re.I):
            yield quote(unquote(urljoin(PAGE, url)), safe=":/?&=")

def parse(text):
    t = re.sub(r"\s+", " ", text)
    t = re.sub(r"(\d)\s*(st|nd|rd|th)\b", r"\1", t)
    rate = re.search(r"TZS\s*([\d,]+(?:\.\d+)?)\s*to\s*1\s*USD", t, re.I)
    period = re.search(r"from (\d{1,2} [A-Za-z]+ \d{4}) to (\d{1,2} [A-Za-z]+ \d{4})", t, re.I)
    if not (rate and period):
        return None
    start, end = (dt.datetime.strptime(d, "%d %B %Y").date().isoformat() for d in period.groups())
    value = float(rate[1].replace(",", ""))
    return {"rate": value, "from": start, "to": end} if 1000 < value < 10000 else None

def main():
    found = []
    for n in (1, 2, 3):
        try:
            page = get(f"{PAGE}?page={n}").text
        except requests.RequestException as e:
            if n == 1:
                raise
            print(f"Skipped listing page {n}: {e}")
            continue
        for url in links(page):
            try:
                info = parse(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(get(url).content)).pages))
            except Exception as e:  # one broken PDF must not stop the update
                print(f"Skipped {url}: {e}")
                continue
            if info:
                name = unquote(url).rsplit("/", 1)[-1]
                info["file"] = re.sub(r"^en-\d+-|\.pdf$", "", name)
                info["url"] = url
                found.append(info)
    if not found:
        sys.exit("No readable Exchange Rate supplement found; rate.json left unchanged.")
    try:
        with open("rate.json") as f:
            old = json.load(f)
        found += [r for r in (old, old.pop("next", None)) if r and r["from"] not in {x["from"] for x in found}]
    except (OSError, ValueError):
        pass
    today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)).date().isoformat()
    key = lambda f: (f["from"], f["to"])
    started = [f for f in found if f["from"] <= today]
    upcoming = [f for f in found if f["from"] > today]
    if not started:
        sys.exit("No rate in force yet; rate.json left unchanged.")
    best = dict(max(started, key=key))
    if upcoming:
        # published early, so the page can switch over at midnight on the start date
        best["next"] = min(upcoming, key=key)
    with open("rate.json", "w") as out:
        json.dump(best, out, indent=2)
    print(best)

if __name__ == "__main__":
    main()
