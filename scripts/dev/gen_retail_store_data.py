"""A second, different-shaped demo dataset (retail store chain) to check the dashboard
redesign generalizes to a new project/dataset. Deterministic (fixed seed).
"""
import csv
import random
from datetime import date, timedelta

random.seed(23)

STORES = [
    ("Downtown", "Chicago"), ("Riverside", "Austin"), ("Lakeside", "Seattle"),
    ("Harborview", "Boston"), ("Hillcrest", "Denver"), ("Sunset", "Los Angeles"),
    ("Midtown", "New York"), ("Greenway", "Atlanta"),
]
CATEGORIES = {
    "Grocery": [("Bread", 1.5, 3.2), ("Milk", 1.0, 2.8), ("Eggs", 1.2, 3.0), ("Rice (bag)", 3.0, 7.5)],
    "Electronics": [("Headphones", 15, 45), ("Phone Case", 3, 15), ("Charger", 5, 20)],
    "Apparel": [("T-Shirt", 4, 18), ("Jeans", 12, 45), ("Jacket", 25, 90)],
    "Home": [("Towel Set", 6, 22), ("Candle", 2, 10), ("Cookware Set", 20, 70)],
}
CASHIERS = ["Nora P.", "Liam G.", "Priya S.", "Owen T.", "Maya R.", "Ethan K."]

START = date(2023, 6, 1)
END = date(2024, 12, 31)
ROWS_PER_DAY = 70

OUT = "C:/Users/HP/insightiq/data/retail_stores.csv"


def main():
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "sale_id", "sale_date", "store_name", "city", "category", "product",
            "units_sold", "unit_price", "unit_cost", "revenue", "profit", "cashier",
        ])
        d = START
        sale_id = 500000
        n = 0
        while d <= END:
            for _ in range(ROWS_PER_DAY):
                sale_id += 1
                store, city = random.choice(STORES)
                category = random.choice(list(CATEGORIES))
                name, cost_base, price_base = random.choice(CATEGORIES[category])
                units = random.randint(1, 12)
                price = round(price_base * random.uniform(0.92, 1.08), 2)
                cost = round(cost_base * random.uniform(0.92, 1.08), 2)
                revenue = round(units * price, 2)
                profit = round(revenue - units * cost, 2)
                w.writerow([
                    sale_id, d.isoformat(), store, city, category, name, units, price, cost,
                    revenue, profit, random.choice(CASHIERS),
                ])
                n += 1
            d += timedelta(days=1)
    print(f"wrote {n} rows to {OUT}")


if __name__ == "__main__":
    main()
