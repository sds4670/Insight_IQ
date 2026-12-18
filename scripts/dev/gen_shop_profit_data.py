"""Generates a synthetic shop-sales CSV with cost and profit, by country and customer, for
demoing the auto-dashboard's top-country/top-customer-by-profit tiles. Deterministic (fixed
seed) so repeat runs produce the same file.
"""
import csv
import random
from datetime import date, timedelta

random.seed(7)

COUNTRIES = ["United Kingdom", "Germany", "France", "Spain", "Italy", "Netherlands", "USA"]
CUSTOMERS = [f"Customer {i}" for i in range(1, 41)]
PRODUCTS = [
    ("Wireless Mouse", 10, 25), ("Mechanical Keyboard", 10, 60),
    ("USB-C Hub", 12, 35), ("27in Monitor", 2, 220), ("Webcam HD", 8, 40),
    ("Laptop Stand", 15, 30), ("Noise-Cancel Headset", 6, 90), ("Desk Lamp", 10, 22),
    ("Office Chair", 2, 150), ("Standing Desk", 1, 300),
]

START = date(2023, 1, 1)
END = date(2024, 12, 31)
ROWS_PER_DAY = 40

OUT = "C:/Users/HP/insightiq/data/shop_profit.csv"


def main():
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "order_date", "country", "customer_name", "product", "quantity",
            "unit_price", "unit_cost", "revenue", "profit",
        ])
        d = START
        n = 0
        while d <= END:
            for _ in range(ROWS_PER_DAY):
                name, qmax, price_base = random.choice(PRODUCTS)
                qty = random.randint(1, qmax)
                price = round(price_base * random.uniform(0.9, 1.1), 2)
                cost = round(price * random.uniform(0.45, 0.7), 2)
                revenue = round(qty * price, 2)
                profit = round(qty * (price - cost), 2)
                country = random.choice(COUNTRIES)
                customer = random.choice(CUSTOMERS)
                w.writerow([d.isoformat(), country, customer, name, qty, price, cost, revenue, profit])
                n += 1
            d += timedelta(days=1)
    print(f"wrote {n} rows to {OUT}")


if __name__ == "__main__":
    main()
