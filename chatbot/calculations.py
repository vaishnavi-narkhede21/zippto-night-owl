
import pandas as pd
import json
from pathlib import Path

# Project paths
BASE = Path(__file__).resolve().parent.parent
RAW = BASE / "data" / "raw"
PROCESSED = BASE / "data" / "processed"

# Load datasets
orders = pd.read_csv(PROCESSED / "orders_clean.csv")
dedup = pd.read_csv(PROCESSED / "orders_deduplicated.csv")
raw_orders = pd.read_csv(RAW / "orders.csv")
stores = pd.read_csv(RAW / "stores.csv")
rider_costs = pd.read_csv(RAW / "cost_rider_by_hour.csv")
experiment = pd.read_csv(RAW / "experiment_assignment.csv")

# Convert timestamps to IST
orders["created_at_ist"] = pd.to_datetime(
    orders["created_at_ist"]
)
dedup["created_at_ist"] = pd.to_datetime(
    dedup["created_at_ist"]
)

# Business definitions
LAUNCH_DATE = pd.Timestamp("2026-09-28 00:00:00+05:30")
NIGHT_START = 0
NIGHT_END = 4

# Load cost rules
with open(RAW / "cost_sheet.json", "r") as file:
    cost_sheet = json.load(file)

GROSS_MARGIN = cost_sheet["gross_margin_on_goods"]
PACKAGING_COST = cost_sheet["packaging_cost_per_order"]
NIGHT_STORE_COST = cost_sheet[
    "night_store_cost_per_store_per_night_inr"
]

# Prepare cleaned orders since launch
since_launch = orders[
    orders["created_at_ist"] >= LAUNCH_DATE
].copy()

since_launch["hour"] = since_launch[
    "created_at_ist"
].dt.hour

since_launch["period"] = since_launch["hour"].apply(
    lambda hour: "Night" if NIGHT_START <= hour < NIGHT_END else "Day"
)

print("Datasets loaded successfully!")
print("Clean delivered orders:", len(orders))
print("Delivered orders since launch:", len(since_launch))
print("Night orders since launch:",
      (since_launch["period"] == "Night").sum())
print("Day orders since launch:",
      (since_launch["period"] == "Day").sum())



# ==========================================
# QUESTIONS 1 TO 5
# ==========================================

answers = {}

# Q1. Total cleaned delivered orders
answers[1] = len(orders)


# Q2. Net GMV by city since launch
# Refunds are matched using the original order ID.

delivered_city = since_launch.groupby("city_clean")["gmv"].sum()

refunds = dedup[dedup["status"] == "REFUNDED"].copy()

refunds["original_order_id"] = refunds["order_id"].str.replace(
    r"-R$", "", regex=True
)

# Match refunds to original delivered orders
refunds = refunds.merge(
    since_launch[["order_id", "city_clean"]],
    left_on="original_order_id",
    right_on="order_id",
    how="inner"
)

refund_city = refunds.groupby("city_clean")["gmv"].sum()

net_gmv_city = (
    delivered_city.add(refund_city, fill_value=0)
).sort_values(ascending=False)

answers[2] = net_gmv_city


# Q3. Percentage of night orders

night_count = (since_launch["period"] == "Night").sum()
total_count = len(since_launch)

answers[3] = night_count / total_count * 100


# Q4. Average order value: Night vs Day

answers[4] = since_launch.groupby("period")["gmv"].mean()


# Q5. On-time delivery percentage: Night vs Day

valid_delivery = since_launch.dropna(
    subset=["delivered_minutes", "promised_minutes"]
).copy()

valid_delivery["on_time"] = (
    valid_delivery["delivered_minutes"]
    <= valid_delivery["promised_minutes"]
)

answers[5] = (
    valid_delivery.groupby("period")["on_time"].mean() * 100
)


# Display results
print("\n========== QUESTION 1 ==========")
print("Clean delivered orders:", f"{answers[1]:,}")

print("\n========== QUESTION 2 ==========")
print("Net GMV by city:")
print(answers[2].round(2))

print("\n========== QUESTION 3 ==========")
print(f"Night order share: {answers[3]:.2f}%")

print("\n========== QUESTION 4 ==========")
print("Average order value:")
print(answers[4].round(2))

print("\n========== QUESTION 5 ==========")
print("On-time delivery percentage:")
print(answers[5].round(2))


# ==========================================
# QUESTIONS 6 TO 12
# ==========================================

# Link refunds to their original delivered orders
refunds_all = dedup[
    dedup["status"] == "REFUNDED"
].copy()

refunds_all["original_order_id"] = (
    refunds_all["order_id"].str.replace(
        r"-R$", "", regex=True
    )
)

refunds_linked = refunds_all.merge(
    orders[
        [
            "order_id",
            "created_at_ist",
            "city_clean",
            "store_id"
        ]
    ],
    left_on="original_order_id",
    right_on="order_id",
    how="inner",
    suffixes=("_refund", "_original")
)

# Keep refunds for original orders placed since launch
refunds_since_launch = refunds_linked[
    refunds_linked["created_at_ist_original"] >= LAUNCH_DATE
].copy()

# Refund amount against each original order
refund_by_order = (
    refunds_since_launch.groupby("original_order_id")["gmv"]
    .sum()
)

# Attach refunds to delivered orders
financial_orders = since_launch.copy()

financial_orders["refund_gmv"] = (
    financial_orders["order_id"]
    .map(refund_by_order)
    .fillna(0)
)

# Correct Q2 using the original order's city and date
city_net_gmv = (
    financial_orders.groupby("city_clean")["gmv"].sum()
    + financial_orders.groupby("city_clean")["order_id"].apply(
        lambda ids: ids.map(refund_by_order).fillna(0).sum()
    )
)

answers[2] = city_net_gmv.sort_values(ascending=False)


# ==========================================
# Q6. CONTRIBUTION MARGIN PER ORDER
# ==========================================

# Net revenue after discounts and refunds
financial_orders["net_revenue"] = (
    GROSS_MARGIN
    * (
        financial_orders["gmv"]
        + financial_orders["refund_gmv"]
        - financial_orders["discount"]
    )
    + financial_orders["delivery_fee"]
)

# Rider cost based on order hour
financial_orders = financial_orders.merge(
    rider_costs,
    left_on="hour",
    right_on="hour",
    how="left"
)

if financial_orders["rider_cost_per_order"].isna().any():
    raise ValueError("Some order hours have no rider cost.")

# Variable contribution before night store cost
financial_orders["variable_margin"] = (
    financial_orders["net_revenue"]
    - financial_orders["rider_cost_per_order"]
    - PACKAGING_COST
)

# Count calendar nights since launch through the latest
# recorded order date in the deduplicated dataset.
last_date = dedup["created_at_ist"].max().normalize()

number_of_nights = len(
    pd.date_range(
        start=LAUNCH_DATE.normalize(),
        end=last_date,
        freq="D"
    )
)

# Night-enabled store costs, including zero-order store-nights
night_stores = stores[
    stores["night_enabled"] == True
].copy()

total_night_store_cost = (
    len(night_stores)
    * number_of_nights
    * NIGHT_STORE_COST
)

night_mask = financial_orders["period"] == "Night"
day_mask = financial_orders["period"] == "Day"

night_variable_total = financial_orders.loc[
    night_mask, "variable_margin"
].sum()

day_variable_total = financial_orders.loc[
    day_mask, "variable_margin"
].sum()

night_order_count = night_mask.sum()
day_order_count = day_mask.sum()

night_contribution_per_order = (
    night_variable_total - total_night_store_cost
) / night_order_count

day_contribution_per_order = (
    day_variable_total / day_order_count
)

answers[6] = {
    "Night": night_contribution_per_order,
    "Day": day_contribution_per_order
}


# ==========================================
# Q7. CITY WITH MOST NEGATIVE NIGHT MARGIN
# ==========================================

night_financial = financial_orders[
    financial_orders["period"] == "Night"
].copy()

city_variable_margin = (
    night_financial.groupby("city_clean")["variable_margin"].sum()
)

city_night_orders = (
    night_financial.groupby("city_clean")["order_id"].nunique()
)

enabled_stores_by_city = (
    night_stores.groupby("city")["store_id"].nunique()
)

city_store_cost = (
    enabled_stores_by_city.reindex(
        city_variable_margin.index
    ).fillna(0)
    * number_of_nights
    * NIGHT_STORE_COST
)

city_night_margin_per_order = (
    city_variable_margin - city_store_cost
) / city_night_orders

answers[7] = city_night_margin_per_order.sort_values()


# ==========================================
# Q8. NIGHT REPEAT RATE
# ==========================================

night_customer_counts = (
    night_financial.groupby("customer_id")["order_id"].nunique()
)

repeat_customers = (
    night_customer_counts >= 2
).sum()

total_night_customers = len(night_customer_counts)

answers[8] = (
    repeat_customers / total_night_customers * 100
)


# ==========================================
# Q9. REFUND RATE: NIGHT VS DAY
# ==========================================

refund_by_period = (
    financial_orders.groupby("period")["refund_gmv"].sum().abs()
)

gmv_by_period = (
    financial_orders.groupby("period")["gmv"].sum()
)

answers[9] = (
    refund_by_period / gmv_by_period * 100
)


# ==========================================
# Q10. DUPLICATE ORDER ROWS REMOVED
# ==========================================

raw_non_test = raw_orders[
    raw_orders["is_test"] == False
]

duplicate_rows_removed = (
    len(raw_non_test) - len(dedup)
)

answers[10] = duplicate_rows_removed


# ==========================================
# Q11. RAW UTC TIMESTAMP ROWS
# ==========================================

answers[11] = (
    raw_orders["created_at"]
    .str.endswith("Z", na=False)
    .sum()
)


# ==========================================
# Q12. FREE DELIVERY EXPERIMENT
# ==========================================

experiment_orders = since_launch[
    since_launch["period"] == "Night"
].merge(
    experiment[["customer_id", "experiment_group"]],
    on="customer_id",
    how="inner"
)

# Count night orders for each assigned customer
customer_night_orders = (
    experiment_orders.groupby("customer_id")["order_id"].nunique()
)

# Include assigned customers with zero night orders
experiment_counts = experiment[
    ["customer_id", "experiment_group"]
].copy()

experiment_counts["night_orders"] = (
    experiment_counts["customer_id"]
    .map(customer_night_orders)
    .fillna(0)
)

experiment_results = (
    experiment_counts.groupby("experiment_group")
    .agg(
        assigned_users=("customer_id", "nunique"),
        night_orders=("night_orders", "sum")
    )
)

experiment_results["night_orders_per_user"] = (
    experiment_results["night_orders"]
    / experiment_results["assigned_users"]
)

free_rate = experiment_results.loc[
    "free_delivery", "night_orders_per_user"
]

control_rate = experiment_results.loc[
    "control", "night_orders_per_user"
]

answers[12] = experiment_results.copy()

answers["12_lift"] = (
    (free_rate / control_rate) - 1
) * 100


# ==========================================
# DISPLAY QUESTIONS 6 TO 12
# ==========================================

print("\n========== QUESTION 2 - UPDATED ==========")
print(answers[2].round(2))

print("\n========== QUESTION 6 ==========")
print("Number of calendar nights:", number_of_nights)
print("Total night store operating cost:",
      f"₹{total_night_store_cost:,.2f}")
print("Contribution margin per order:")
print(pd.Series(answers[6]).round(2))

print("\n========== QUESTION 7 ==========")
print("Night contribution margin per order by city:")
print(answers[7].round(2))
print("Most negative city:", answers[7].idxmin())

print("\n========== QUESTION 8 ==========")
print(f"Night repeat rate: {answers[8]:.2f}%")
print("Night customers:", total_night_customers)
print("Repeat customers:", repeat_customers)

print("\n========== QUESTION 9 ==========")
print("Refund rate (%):")
print(answers[9].round(2))

print("\n========== QUESTION 10 ==========")
print("Duplicate/non-test rows removed:",
      f"{answers[10]:,}")

print("\n========== QUESTION 11 ==========")
print("UTC timestamp rows:", f"{answers[11]:,}")

print("\n========== QUESTION 12 ==========")
print(experiment_results.round(4))
print(f"Percentage lift: {answers['12_lift']:.2f}%")


# ==========================================
# EXPORT RESULTS FOR STREAMLIT
# ==========================================

print("\nAll 12 business questions calculated successfully!")