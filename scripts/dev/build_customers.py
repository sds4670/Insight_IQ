"""Dev-only (pandas, outside the app): build an HONEST per-customer table from the
verified data/online_retail.csv for the P5a prediction demo (P5a.1).

Features describe ONLY the customer's FIRST order, so they cannot be a deterministic
function of the targets (which depend on later behaviour):
    first_order_value    = sum(Quantity*UnitPrice) in the first invoice (2 dp, GBP)
    first_order_items     = distinct StockCode in the first invoice
    first_order_country   = Country of the first invoice
    first_order_month     = YYYY-MM of the first invoice
Targets:
    is_repeat            = 1 if total distinct invoices >= 2 else 0
    future_spend         = total_spend - first_order_value (GBP, 2 dp): spend after the
                           first order (0 for single-order customers)

Keep only non-null CustomerID and non-cancelled lines (InvoiceNo not starting 'C').
The first invoice is the one with the earliest InvoiceDate.

Usage:  python build_customers.py <online_retail_csv> <out_customers_csv>
"""
import sys

import pandas as pd


def main() -> int:
    src, dst = sys.argv[1], sys.argv[2]
    df = pd.read_csv(src, dtype=str, keep_default_na=False, encoding="utf-8")
    inv = df["InvoiceNo"].astype(str)
    cust = df["CustomerID"].astype(str).str.strip()
    qty = pd.to_numeric(df["Quantity"], errors="coerce")
    price = pd.to_numeric(df["UnitPrice"], errors="coerce")
    dt = pd.to_datetime(df["InvoiceDate"], errors="coerce")
    keep = (cust != "") & (~inv.str.startswith("C"))
    d = pd.DataFrame({
        "cust": cust, "inv": inv, "stock": df["StockCode"].astype(str),
        "rev": qty * price, "dt": dt, "country": df["Country"].astype(str),
    })[keep]

    # Overall totals per customer.
    overall = d.groupby("cust").agg(orders=("inv", "nunique"), total_spend=("rev", "sum"))

    # First invoice per customer = the invoice of the earliest-dated line.
    order_by_date = d.sort_values(["cust", "dt"])
    first_inv = order_by_date.groupby("cust")["inv"].first()
    fo = d.merge(first_inv.rename("first_inv"), left_on="cust", right_index=True)
    fo = fo[fo["inv"] == fo["first_inv"]]
    first = fo.groupby("cust").agg(
        first_order_value=("rev", "sum"),
        first_order_items=("stock", "nunique"),
        first_order_country=("country", lambda s: s.mode().iat[0] if not s.mode().empty else s.iloc[0]),
        first_dt=("dt", "min"),
    )
    first["first_order_month"] = first["first_dt"].dt.strftime("%Y-%m")

    out = overall.join(first)
    out["is_repeat"] = (out["orders"] >= 2).astype(int)
    out["future_spend"] = (out["total_spend"] - out["first_order_value"]).round(2)
    out["first_order_value"] = out["first_order_value"].round(2)
    out = out.reset_index().rename(columns={"cust": "CustomerID"})

    cols = ["CustomerID", "first_order_value", "first_order_items", "first_order_country",
            "first_order_month", "is_repeat", "future_spend"]
    out[cols].to_csv(dst, index=False, encoding="utf-8")
    print(f"wrote {len(out)} customers to {dst}")
    print("is_repeat mean:", round(out['is_repeat'].mean(), 4),
          "| future_spend median:", round(out['future_spend'].median(), 2),
          "| future_spend sum:", round(out['future_spend'].sum(), 2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
