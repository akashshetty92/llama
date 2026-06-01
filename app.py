from flask import Flask, render_template, jsonify, request
import requests
import random

app = Flask(__name__)

# CarGurus entity ID for Alfa Romeo Stelvio (from URL: /nl_New-Alfa-Romeo-Stelvio-d2365.html)
STELVIO_ENTITY_ID = "d2365"

TRIMS = [
    {"name": "Sprint",        "base_price": 24_500, "weight": 15},
    {"name": "Ti",            "base_price": 29_000, "weight": 30},
    {"name": "Ti Sport",      "base_price": 34_000, "weight": 25},
    {"name": "Veloce",        "base_price": 40_000, "weight": 18},
    {"name": "Quadrifoglio",  "base_price": 58_000, "weight": 12},
]

COLORS = [
    ("Vulcano Black",           22),
    ("Alfa White",              14),
    ("Grigio Trofeo",           14),
    ("Misano Blue Metallic",    12),
    ("Rosso Competizione",      11),
    ("Rosso Alfa",               9),
    ("Verde Montreal Metallic",  6),
    ("Bianco Trofeo",            6),
    ("Etna Orange",              6),
]

YEARS = list(range(2018, 2025))
YEAR_WEIGHTS = [5, 8, 15, 20, 20, 18, 14]

DEALERS = [
    ("Alfa Romeo of Manhattan",     "New York",     "NY",   5),
    ("Alfa Romeo of Princeton",     "Princeton",    "NJ",  50),
    ("Herb Chambers Alfa Romeo",    "Newton",       "MA", 220),
    ("Napleton Alfa Romeo",         "Chicago",      "IL", 720),
    ("Alfa Romeo of Nashville",     "Nashville",    "TN", 960),
    ("Walser Alfa Romeo",           "Minneapolis",  "MN", 1200),
    ("Elite Auto Group",            "Miami",        "FL", 1280),
    ("Alfa Romeo of Austin",        "Austin",       "TX", 1500),
    ("Park Place Alfa Romeo",       "Dallas",       "TX", 1560),
    ("Alfa Romeo of Houston",       "Houston",      "TX", 1640),
    ("Maserati of Denver",          "Denver",       "CO", 1770),
    ("Alfa Romeo of Phoenix",       "Scottsdale",   "AZ", 2400),
    ("Alfa Romeo of Beverly Hills", "Beverly Hills","CA", 2800),
    ("Alfa Romeo of Seattle",       "Seattle",      "WA", 2800),
    ("Alfa Romeo of San Francisco", "San Francisco","CA", 2900),
]

DEAL_THRESHOLDS = [(-10, "great"), (-4, "good"), (4, "fair"), (10, "high")]

_cache: dict = {}


def _deal_label(diff_pct: float) -> str:
    for threshold, label in DEAL_THRESHOLDS:
        if diff_pct < threshold:
            return label
    return "overpriced"


def generate_demo_listings(zip_code: str = "10001", radius: int = 500) -> list:
    """Generate 220 realistic Alfa Romeo Stelvio listings seeded by ZIP."""
    seed = sum(ord(c) * i for i, c in enumerate(zip_code)) if zip_code else 42
    rng = random.Random(seed)

    trim_names   = [t["name"]       for t in TRIMS]
    trim_weights = [t["weight"]     for t in TRIMS]
    trim_bases   = {t["name"]: t["base_price"] for t in TRIMS}
    color_names  = [c[0] for c in COLORS]
    color_weights= [c[1] for c in COLORS]

    listings = []
    for i in range(220):
        trim  = rng.choices(trim_names,  weights=trim_weights)[0]
        year  = rng.choices(YEARS,       weights=YEAR_WEIGHTS)[0]
        color = rng.choices(color_names, weights=color_weights)[0]
        dealer = rng.choice(DEALERS)

        age        = 2025 - year
        base_miles = age * 11_500
        mileage    = max(500, int(rng.gauss(base_miles, max(base_miles * 0.35, 3000))))
        mileage    = min(mileage, 115_000)
        mileage    = round(mileage / 500) * 500

        base_price = trim_bases[trim]
        year_premium = (year - 2018) * 1_800
        mileage_discount = mileage * 0.10
        expected = base_price + year_premium - mileage_discount

        price = max(13_000, expected * rng.gauss(1.0, 0.07))
        price = round(price / 250) * 250

        distance = min(abs(rng.gauss(dealer[3], 45)), radius)
        diff_pct = (price - expected) / expected * 100

        listings.append({
            "id":         f"demo_{i:04d}",
            "year":       year,
            "trim":       trim,
            "color":      color,
            "price":      int(price),
            "mileage":    int(mileage),
            "distance":   round(distance, 1),
            "dealer":     dealer[0],
            "city":       dealer[1],
            "state":      dealer[2],
            "deal":       _deal_label(diff_pct),
            "source":     rng.choice(["CarGurus", "AutoTrader", "Cars.com"]),
            "url":        "#",
            "days_listed":rng.randint(1, 90),
        })

    return listings


def _parse_cargurus_item(item: dict) -> dict | None:
    try:
        price   = int(item.get("price") or item.get("listingPrice") or 0)
        mileage = int(item.get("mileage") or item.get("miles") or 0)
        if price < 8_000:
            return None
        return {
            "id":          str(item.get("id", "")),
            "year":        item.get("carYear", item.get("year", 0)),
            "trim":        item.get("trimName", item.get("trim", "Unknown")),
            "color":       item.get("exteriorColorName", item.get("color", "Unknown")),
            "price":       price,
            "mileage":     mileage,
            "distance":    float(item.get("distance") or item.get("dealerDistance") or 0),
            "dealer":      item.get("dealerName", "Unknown"),
            "city":        item.get("dealerCity", ""),
            "state":       item.get("dealerState", ""),
            "deal":        (item.get("priceRating") or "fair").lower(),
            "source":      "CarGurus",
            "url":         f"https://www.cargurus.com/Cars/detailListingView.action?listing={item.get('id','')}",
            "days_listed": item.get("daysOnMarket", 0),
        }
    except Exception:
        return None


def fetch_cargurus(zip_code: str, radius: int) -> list | None:
    try:
        resp = requests.get(
            "https://www.cargurus.com/Cars/searchResults.action",
            params={
                "zip": zip_code,
                "entitySelectingHelper.selectedEntity": STELVIO_ENTITY_ID,
                "distance":           min(radius, 500),
                "numResultsPerPage":  100,
                "sortDir":            "ASC",
                "sortType":           "PRICE",
                "filtersModified":    "true",
                "nonShippable":       "false",
            },
            headers={
                "User-Agent":       "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                "Accept":           "application/json, text/javascript, */*; q=0.01",
                "Accept-Language":  "en-US,en;q=0.9",
                "X-Requested-With": "XMLHttpRequest",
                "Referer":          "https://www.cargurus.com/",
            },
            timeout=12,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        raw = data.get("results") or data.get("listings") or []
        if not raw:
            return None
        parsed = [_parse_cargurus_item(it) for it in raw]
        listings = [l for l in parsed if l]
        return listings if len(listings) >= 5 else None
    except Exception:
        return None


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/listings")
def api_listings():
    zip_code = request.args.get("zip", "10001").strip() or "10001"
    radius   = max(50, min(int(request.args.get("radius", 500)), 1000))

    cache_key = f"{zip_code}_{radius}"
    if cache_key in _cache:
        return jsonify(_cache[cache_key])

    live = fetch_cargurus(zip_code, radius)
    if live:
        result = {"listings": live, "source": "live", "count": len(live)}
    else:
        demo = generate_demo_listings(zip_code, radius)
        result = {"listings": demo, "source": "demo", "count": len(demo)}

    _cache[cache_key] = result
    return jsonify(result)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
