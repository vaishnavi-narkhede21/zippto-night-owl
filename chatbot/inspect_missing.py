
import pandas as pd
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

RAW = BASE / "data" / "raw"
PROCESSED = BASE / "data" / "processed"

# 1. Inspect stores
stores = pd.read_csv(RAW / "stores.csv")

print("\n========== STORES DATA ==========")
print("Columns:", stores.columns.tolist())
print(stores.to_string(index=False))

# 2. Inspect cost rules
with open(RAW / "cost_sheet.json", "r") as f:
    cost = json.load(f)

print("\n========== COST SHEET ==========")
print(json.dumps(cost, indent=4))

# 3. Check raw order counts
raw = pd.read_csv(RAW / "orders.csv")
dedup = pd.read_csv(
    PROCESSED / "orders_deduplicated.csv"
)

print("\n========== RAW ORDER CHECK ==========")
print("Raw rows:", len(raw))
print("Deduplicated rows:", len(dedup))
print("Rows removed:", len(raw) - len(dedup))

utc_count = raw["created_at"].astype("string").str.endswith(
    "Z", na=False
).sum()

print("UTC timestamp rows:", utc_count)

print("\n========== INSPECTION COMPLETE ==========")
