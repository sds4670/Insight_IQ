"""BIG-DATA-1: a large, fully-defined sales/profit/revenue CSV (Superstore-style) for a
richer PowerBI-like demo dashboard. Deterministic (fixed seed) so repeat runs produce the
same file.
"""
import csv
import random
from datetime import date, timedelta

random.seed(11)

REGIONS = {
    "North America": ["USA", "Canada", "Mexico"],
    "Europe": ["United Kingdom", "Germany", "France", "Spain", "Italy", "Netherlands"],
    "Asia Pacific": ["Australia", "India", "Japan", "Singapore"],
    "Latin America": ["Brazil", "Argentina", "Chile"],
    "Middle East": ["United Arab Emirates", "Saudi Arabia"],
}
SEGMENTS = ["Consumer", "Corporate", "Home Office"]
PRODUCTS = {
    "Technology": [
        ("Laptop", 1, 3, 650, 1800), ("Monitor", 1, 4, 140, 420),
        ("Printer", 1, 2, 90, 350), ("Webcam", 1, 5, 25, 90),
        ("Router", 1, 3, 35, 150), ("Tablet", 1, 3, 180, 600),
    ],
    "Furniture": [
        ("Office Chair", 1, 2, 70, 320), ("Desk", 1, 2, 120, 500),
        ("Bookcase", 1, 2, 60, 260), ("Filing Cabinet", 1, 2, 80, 220),
        ("Sofa", 1, 1, 300, 900),
    ],
    "Office Supplies": [
        ("Paper (ream)", 1, 20, 3, 8), ("Stapler", 1, 10, 4, 15),
        ("Binder", 1, 15, 2, 10), ("Pen Set", 1, 20, 3, 12),
        ("Envelope (box)", 1, 25, 2, 6),
    ],
}
SALES_REPS = [
    "Alex Carter", "Jamie Lee", "Morgan Diaz", "Taylor Kim", "Jordan Patel",
    "Casey Wong", "Riley Santos", "Drew Nguyen", "Sam Walker", "Avery Brooks",
]
CUSTOMERS = [f"Customer {i}" for i in range(1, 301)]
DISCOUNTS = [0.0, 0.0, 0.0, 0.05, 0.1, 0.15, 0.2]

START = date(2022, 1, 1)
END = date(2024, 12, 31)
ROWS_PER_DAY = 100

OUT = "C:/Users/HP/insightiq/data/business_sales.csv"


def main():
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "order_id", "order_date", "region", "country", "customer_name", "segment",
            "category", "product", "quantity", "unit_price", "unit_cost", "discount_pct",
            "revenue", "profit", "sales_rep",
        ])
        d = START
        order_id = 100000
        n = 0
        while d <= END:
            for _ in range(ROWS_PER_DAY):
                order_id += 1
                region = random.choice(list(REGIONS))
                country = random.choice(REGIONS[region])
                category = random.choice(list(PRODUCTS))
                name, qmin, qmax, cost_base, price_base = random.choice(PRODUCTS[category])
                qty = random.randint(qmin, qmax)
                price = round(price_base * random.uniform(0.9, 1.1), 2)
                cost = round(cost_base * random.uniform(0.9, 1.1), 2)
                discount = random.choice(DISCOUNTS)
                revenue = round(qty * price * (1 - discount), 2)
                profit = round(revenue - qty * cost, 2)
                w.writerow([
                    order_id, d.isoformat(), region, country, random.choice(CUSTOMERS),
                    random.choice(SEGMENTS), category, name, qty, price, cost, discount,
                    revenue, profit, random.choice(SALES_REPS),
                ])
                n += 1
            d += timedelta(days=1)
    print(f"wrote {n} rows to {OUT}")


if __name__ == "__main__":
    main()
