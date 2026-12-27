import pandas as pd
from pathlib import Path

base = Path(__file__).resolve().parent.parent
processed = base / "data" / "processed"

print("Available processed files:")
for file in processed.glob("*.csv"):
    print(file.name)

orders = pd.read_csv(processed / "orders_clean.csv")

print("\nOrders shape:", orders.shape)
print("\nColumn names:")
print(orders.columns.tolist())

print("\nFirst 5 rows:")
print(orders.head().to_string())

raw = base / "data" / "raw"

print("\nRAW FILES:")
for file in raw.iterdir():
    print(file.name)


import json

for filename in [
    "orders.csv",
    "stores.csv",
    "experiment_assignment.csv",
    "cost_rider_by_hour.csv"
]:
    data = pd.read_csv(raw / filename)

    print(f"\n{filename}")
    print("Shape:", data.shape)
    print("Columns:", data.columns.tolist())

raw_orders = pd.read_csv(raw / "orders.csv")

print("\nOrder statuses:")
print(raw_orders["status"].value_counts())

print("\nNegative GMV rows:")
print((raw_orders["gmv"] < 0).sum())

print("\nDuplicate order IDs:")
print(raw_orders.duplicated("order_id").sum())

with open(raw / "cost_sheet.json") as file:
    costs = json.load(file)

print("\nCost sheet:")
print(costs)

dedup = pd.read_csv(processed / "orders_deduplicated.csv")

print("\nDeduplicated shape:", dedup.shape)

print("\nExact duplicate rows in raw data:")
print(raw_orders.duplicated().sum())

print("\nRaw timestamp examples:")
print(raw_orders["created_at"].head(15).tolist())

print("\nTimestamp formats:")
print(
    raw_orders["created_at"]
    .str.endswith("Z")
    .value_counts()
)

print("\nStore night-enabled values:")
print(pd.read_csv(raw / "stores.csv")["night_enabled"].value_counts())