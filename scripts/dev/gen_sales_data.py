"""Generates a synthetic large sales CSV for demoing/testing the dashboard UI. Deterministic
(fixed seed) so repeat runs produce the same file. ~60,000 rows, 3 years of daily sales
across products/regions/channels, with a mild upward trend + yearly seasonality + noise.
"""
import csv
import random
from datetime import date, timedelta

random.seed(42)

PRODUCTS = [
    ("Wireless Mouse", 10, 25), ("Mechanical Keyboard", 10, 60),
    ("USB-C Hub", 12, 35), ("27in Monitor", 2, 220), ("Webcam HD", 8, 40),
    ("Laptop Stand", 15, 30), ("Noise-Cancel Headset", 6, 90), ("Desk Lamp", 10, 22),
    ("Office Chair", 2, 150), ("Standing Desk", 1, 300), ("Bluetooth Speaker", 8, 45),
    ("Portable SSD 1TB", 5, 75), ("Phone Case", 20, 12), ("Power Bank", 15, 28),
    ("Smart Plug", 20, 15),
]
REGIONS = ["North", "South", "East", "West", "Central"]
CHANNELS = ["Online", "Retail Store", "Wholesale"]

START = date(2022, 1, 1)
END = date(2024, 12, 31)
ROWS_PER_DAY = 55

OUT = "/c/Users/HP/insightiq/data/sales_large.csv".replace("/c/", "C:/")

def day_count(d: date) -> int:
    span = (END - START).days
    t = (d - START).days / span
    trend = 1.0 + 0.4 * t
    season = 1.0 + 0.25 * __import__("math").sin(2 * __import__("math").pi * (d.timetuple().tm_yday / 365.0))
    weekend = 1.3 if d.weekday() >= 5 else 1.0
    return max(5, int(ROWS_PER_DAY * trend * season * weekend * random.uniform(0.7, 1.3)))

def main():
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["order_date", "product", "region", "channel", "quantity", "unit_price", "revenue"])
        d = START
        n = 0
        while d <= END:
            for _ in range(day_count(d)):
                name, qmax, price_base = random.choice(PRODUCTS)
                qty = random.randint(1, qmax)
                price = round(price_base * random.uniform(0.9, 1.1), 2)
                revenue = round(qty * price, 2)
                region = random.choice(REGIONS)
                channel = random.choice(CHANNELS)
                w.writerow([d.isoformat(), name, region, channel, qty, price, revenue])
                n += 1
            d += timedelta(days=1)
    print(f"wrote {n} rows to {OUT}")

if __name__ == "__main__":
    main()
