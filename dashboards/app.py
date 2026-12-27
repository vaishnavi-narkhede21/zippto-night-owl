import json
import math
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st


# =========================================================
# 1. PAGE CONFIGURATION
# =========================================================

st.set_page_config(
    page_title="Zippto Night Owl | Business Intelligence",
    page_icon="🌙",
    layout="wide"
)

st.markdown("""
<style>
    .stApp { background-color: #f5f7fb; }
    h1 { color: #172554; font-weight: 750; }
    h2, h3 { color: #243b64; }
    [data-testid="stMetric"] {
        background: white;
        border: 1px solid #e2e8f0;
        padding: 16px;
        border-radius: 12px;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05);
    }
    [data-testid="stSidebar"] { background-color: #eaf0fa; }
    div[data-testid="stPlotlyChart"] {
        background: white;
        padding: 8px;
        border-radius: 12px;
        border: 1px solid #e2e8f0;
    }
</style>
""", unsafe_allow_html=True)

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
LAUNCH_DATE = pd.Timestamp("2026-09-28")


# =========================================================
# 2. HELPER FUNCTIONS
# =========================================================

def money(value):
    return f"₹{value:,.2f}"


def safe_percent(numerator, denominator):
    return numerator / denominator * 100 if denominator else 0.0


def normalise_processed_timestamp(series):
    """Processed created_at_ist values are already IST."""
    parsed = pd.to_datetime(series, errors="coerce")
    try:
        if parsed.dt.tz is not None:
            parsed = parsed.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    except (AttributeError, TypeError):
        pass
    return parsed


def raw_timestamp_to_ist(series):
    """Raw timestamps are interpreted as UTC, then converted to IST."""
    return (
        pd.to_datetime(series, errors="coerce", utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )


def require_columns(frame, required, filename):
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError(
            f"{filename} is missing columns: {missing}. "
            f"Available columns: {frame.columns.tolist()}"
        )


# =========================================================
# 3. LOAD AND PREPARE DATA
# =========================================================

@st.cache_data
def load_data():
    # Read project files.
    orders = pd.read_csv(PROCESSED / "orders_clean.csv")
    all_orders = pd.read_csv(PROCESSED / "orders_deduplicated.csv")
    experiment = pd.read_csv(PROCESSED / "experiment_analysis.csv")
    assignment = pd.read_csv(RAW / "experiment_assignment.csv")
    stores = pd.read_csv(RAW / "stores.csv")
    rider_costs = pd.read_csv(RAW / "cost_rider_by_hour.csv")
    raw_orders = pd.read_csv(RAW / "orders.csv")

    costs = json.loads((RAW / "cost_sheet.json").read_text(encoding="utf-8"))

    require_columns(
        orders,
        [
            "order_id", "customer_id", "store_id", "city_clean",
            "created_at_ist", "gmv", "discount", "delivery_fee",
            "promised_minutes", "delivered_minutes"
        ],
        "orders_clean.csv"
    )
    require_columns(
        all_orders,
        ["order_id", "status", "created_at_ist", "gmv"],
        "orders_deduplicated.csv"
    )
    require_columns(
        assignment,
        ["customer_id", "experiment_group"],
        "experiment_assignment.csv"
    )
    require_columns(stores, ["store_id", "night_enabled"], "stores.csv")
    require_columns(
        rider_costs,
        ["hour", "rider_cost_per_order"],
        "cost_rider_by_hour.csv"
    )
    require_columns(
        raw_orders,
        ["order_id", "created_at", "is_test"],
        "orders.csv"
    )

    # Processed timestamps are already IST. Do not shift them again.
    orders["created_at_ist"] = normalise_processed_timestamp(
        orders["created_at_ist"]
    )
    all_orders["created_at_ist"] = normalise_processed_timestamp(
        all_orders["created_at_ist"]
    )

    # Parse raw timestamps separately for data-quality checks.
    raw_orders["created_at_parsed"] = raw_timestamp_to_ist(
        raw_orders["created_at"]
    )

    orders = orders.dropna(subset=["created_at_ist"]).copy()
    all_orders = all_orders.dropna(subset=["created_at_ist"]).copy()

    # Ensure numeric columns are numeric.
    numeric_columns = [
        "gmv", "discount", "delivery_fee",
        "promised_minutes", "delivered_minutes"
    ]
    for column in numeric_columns:
        orders[column] = pd.to_numeric(orders[column], errors="coerce")

    orders[["gmv", "discount", "delivery_fee"]] = (
        orders[["gmv", "discount", "delivery_fee"]].fillna(0)
    )

    # Date and hour fields.
    orders["date"] = orders["created_at_ist"].dt.normalize()
    orders["hour"] = orders["created_at_ist"].dt.hour
    orders["week"] = orders["date"].dt.to_period("W").astype(str)
    orders["period"] = orders["hour"].apply(
        lambda hour: "Night" if 0 <= hour < 4 else "Day"
    )
    orders["on_time"] = (
        orders["delivered_minutes"].notna()
        & orders["promised_minutes"].notna()
        & (orders["delivered_minutes"] <= orders["promised_minutes"])
    )

    # Make a store-to-city lookup from the cleaned orders. This allows the
    # dashboard to work even if stores.csv has no city column.
    store_city_lookup = (
        orders[["store_id", "city_clean"]]
        .dropna()
        .drop_duplicates("store_id")
    )

    store_columns = ["store_id", "night_enabled"]
    if "city" in stores.columns:
        store_columns.append("city")

    stores = stores[store_columns].drop_duplicates("store_id").copy()
    stores["night_enabled"] = (
        stores["night_enabled"].astype(str).str.strip().str.lower()
        .isin(["true", "1", "yes", "y"])
    )

    stores = stores.merge(
        store_city_lookup,
        on="store_id",
        how="left"
    )

    if "city" in stores.columns:
        stores["city_clean"] = stores["city"].fillna(stores["city_clean"])
    stores["city_clean"] = stores["city_clean"].fillna("Unknown")

    # Rider costs.
    rider_costs["hour"] = pd.to_numeric(rider_costs["hour"], errors="coerce")
    rider_costs["rider_cost_per_order"] = pd.to_numeric(
        rider_costs["rider_cost_per_order"], errors="coerce"
    )
    rider_costs = rider_costs.dropna(subset=["hour"]).drop_duplicates("hour")

    orders = orders.merge(
        stores[["store_id", "night_enabled"]],
        on="store_id",
        how="left"
    )
    orders["night_enabled"] = orders["night_enabled"].fillna(False)

    orders = orders.merge(
        rider_costs[["hour", "rider_cost_per_order"]],
        on="hour",
        how="left"
    )

    # Experiment assignment is joined once to the delivered orders.
    assignment = (
        assignment[["customer_id", "experiment_group"]]
        .drop_duplicates("customer_id")
        .copy()
    )
    orders = orders.merge(assignment, on="customer_id", how="left")

    # Unit economics.
    gross_margin = float(costs["gross_margin_on_goods"])
    packaging_cost = float(costs["packaging_cost_per_order"])

    orders["net_revenue"] = (
        (orders["gmv"] - orders["discount"]) * gross_margin
        + orders["delivery_fee"]
    )
    orders["rider_cost"] = orders["rider_cost_per_order"].fillna(0)
    orders["variable_margin"] = (
        orders["net_revenue"] - orders["rider_cost"] - packaging_cost
    )

    # Refunds are linked to the original delivered order so their city/date/
    # day-night period are attributed to the original order.
    refunds = all_orders[
        all_orders["status"].astype(str).str.upper().eq("REFUNDED")
    ].copy()

    refunds["original_order_id"] = (
        refunds["order_id"].astype(str)
        .str.replace(r"-R$", "", regex=True)
    )

    original_lookup = orders[
        ["order_id", "date", "city_clean", "period", "week"]
    ].drop_duplicates("order_id")

    refunds = refunds.merge(
        original_lookup,
        left_on="original_order_id",
        right_on="order_id",
        how="inner",
        suffixes=("_refund", "_original")
    )

    refunds["refund_impact"] = (
        pd.to_numeric(refunds["gmv"], errors="coerce").fillna(0)
        * gross_margin
    )

    refund_daily = (
        refunds.groupby(["date", "city_clean"], as_index=False)["refund_impact"]
        .sum()
    )

    # Include every night-enabled store-night, including nights with zero orders.
    night_stores = stores[stores["night_enabled"]].copy()
    max_date = orders["date"].max()

    if pd.isna(max_date):
        raise ValueError("No valid dates were found in orders_clean.csv.")

    calendar = pd.date_range(LAUNCH_DATE, max_date, freq="D")
    store_nights = pd.MultiIndex.from_product(
        [night_stores["store_id"], calendar],
        names=["store_id", "date"]
    ).to_frame(index=False)

    store_nights = store_nights.merge(
        night_stores[["store_id", "city_clean"]],
        on="store_id",
        how="left"
    )

    store_nights["store_cost"] = float(
        costs["night_store_cost_per_store_per_night_inr"]
    )

    daily_store_cost = (
        store_nights.groupby(["date", "city_clean"], as_index=False)["store_cost"]
        .sum()
    )

    daily_costs = daily_store_cost.merge(
        refund_daily,
        on=["date", "city_clean"],
        how="outer"
    )
    daily_costs["store_cost"] = daily_costs["store_cost"].fillna(0)
    daily_costs["refund_impact"] = daily_costs["refund_impact"].fillna(0)
    daily_costs["week"] = daily_costs["date"].dt.to_period("W").astype(str)

    # Data quality checks.
    raw_test = (
        raw_orders["is_test"].astype(str).str.strip().str.lower()
        .isin(["true", "1", "yes", "y"])
    )

    quality = {
        "raw_rows": len(raw_orders),
        "clean_delivered": len(orders),
        "deduplicated_rows": len(all_orders),
        "exact_duplicates": int(raw_orders.duplicated().sum()),
        "test_orders": int(raw_test.sum()),
        "repeated_order_ids": int(raw_orders["order_id"].duplicated().sum()),
        "utc_rows": int(
            raw_orders["created_at"].astype(str).str.endswith("Z").sum()
        ),
        "refund_rows": int(
            all_orders["status"].astype(str).str.upper().eq("REFUNDED").sum()
        ),
        "cancelled_rows": int(
            all_orders["status"].astype(str).str.upper().eq("CANCELLED").sum()
        ),
    }

    return (
        orders, all_orders, refunds, experiment, assignment,
        daily_costs, quality, raw_orders
    )


try:
    (
        orders, all_orders, refunds, experiment, assignment,
        daily_costs, quality, raw_orders
    ) = load_data()
except Exception as error:
    st.error(f"Unable to load dashboard data: {error}")
    st.exception(error)
    st.stop()


# =========================================================
# 4. HEADER
# =========================================================

st.title("🌙 Zippto Night Owl")
st.subheader("Business Performance, Night Operations & Unit Economics")
st.caption("Business intelligence dashboard | India AI Open – Round 2")
st.divider()


# =========================================================
# 5. GLOBAL FILTERS
# =========================================================

st.sidebar.title("Dashboard Controls")

cities = ["All"] + sorted(orders["city_clean"].dropna().unique().tolist())
city_filter = st.sidebar.selectbox("City", cities)

period_filter = st.sidebar.selectbox("Hour Band", ["All", "Day", "Night"])

weeks = sorted(orders["week"].dropna().unique().tolist())
week_filter = st.sidebar.selectbox("Week", ["All"] + weeks)

groups = sorted(
    orders["experiment_group"].dropna().unique().tolist()
)
group_filter = st.sidebar.selectbox("Experiment Group", ["All"] + groups)

date_min = orders["date"].min().date()
date_max = orders["date"].max().date()
date_range = st.sidebar.date_input(
    "Date Range",
    value=(date_min, date_max),
    min_value=date_min,
    max_value=date_max
)

st.sidebar.divider()
if st.sidebar.button("Refresh dashboard"):
    st.cache_data.clear()
    st.rerun()


# =========================================================
# 6. APPLY FILTERS
# =========================================================

filtered = orders.copy()

if city_filter != "All":
    filtered = filtered[filtered["city_clean"] == city_filter]
if period_filter != "All":
    filtered = filtered[filtered["period"] == period_filter]
if week_filter != "All":
    filtered = filtered[filtered["week"] == week_filter]
if group_filter != "All":
    filtered = filtered[filtered["experiment_group"] == group_filter]

if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
    start_date = pd.Timestamp(date_range[0])
    end_date = pd.Timestamp(date_range[1]) + pd.Timedelta(days=1)
    filtered = filtered[
        (filtered["date"] >= start_date) & (filtered["date"] < end_date)
    ]

selected_costs = daily_costs.copy()
if city_filter != "All":
    selected_costs = selected_costs[selected_costs["city_clean"] == city_filter]
if week_filter != "All":
    selected_costs = selected_costs[selected_costs["week"] == week_filter]
if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
    selected_costs = selected_costs[
        (selected_costs["date"] >= pd.Timestamp(date_range[0]))
        & (
            selected_costs["date"]
            < pd.Timestamp(date_range[1]) + pd.Timedelta(days=1)
        )
    ]
if period_filter == "Day":
    selected_costs = selected_costs.iloc[0:0].copy()

# When one experiment group is selected, allocate shared night-store costs
# according to that group's share of night orders for each store-city/date.
if group_filter != "All" and period_filter != "Day":
    night_orders_for_share = orders[orders["period"] == "Night"].copy()

    if city_filter != "All":
        night_orders_for_share = night_orders_for_share[
            night_orders_for_share["city_clean"] == city_filter
        ]
    if week_filter != "All":
        night_orders_for_share = night_orders_for_share[
            night_orders_for_share["week"] == week_filter
        ]
    if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
        night_orders_for_share = night_orders_for_share[
            (night_orders_for_share["date"] >= pd.Timestamp(date_range[0]))
            & (
                night_orders_for_share["date"]
                < pd.Timestamp(date_range[1]) + pd.Timedelta(days=1)
            )
        ]

    group_counts = (
        night_orders_for_share.groupby(
            ["date", "city_clean", "experiment_group"]
        ).size().reset_index(name="group_orders")
    )
    total_counts = (
        night_orders_for_share.groupby(["date", "city_clean"])
        .size().reset_index(name="all_orders")
    )
    group_counts = group_counts.merge(
        total_counts, on=["date", "city_clean"], how="left"
    )
    group_counts["share"] = (
        group_counts["group_orders"] / group_counts["all_orders"]
    )
    group_counts = group_counts[
        group_counts["experiment_group"] == group_filter
    ]

    selected_costs = selected_costs.merge(
        group_counts[["date", "city_clean", "share"]],
        on=["date", "city_clean"],
        how="left"
    )
    selected_costs["share"] = selected_costs["share"].fillna(0)
    selected_costs["store_cost"] *= selected_costs["share"]


# =========================================================
# 7. KPI CALCULATIONS
# =========================================================

total_orders = len(filtered)
total_gmv = filtered["gmv"].sum()
aov = total_gmv / total_orders if total_orders else 0

customer_order_counts = filtered.groupby("customer_id")["order_id"].nunique()
repeat_rate = (
    customer_order_counts.gt(1).mean() * 100
    if not customer_order_counts.empty else 0
)

valid_delivery = filtered["on_time"].notna()
on_time_rate = (
    filtered.loc[valid_delivery, "on_time"].mean() * 100
    if valid_delivery.any() else 0
)

variable_margin_total = filtered["variable_margin"].sum()
refund_total = selected_costs["refund_impact"].sum()
store_cost_total = selected_costs["store_cost"].sum()
total_margin = variable_margin_total + refund_total - store_cost_total
margin_per_order = total_margin / total_orders if total_orders else 0


# =========================================================
# 8. DASHBOARD TABS
# =========================================================

overview_tab, unit_tab, experiment_tab, quality_tab, questions_tab, details_tab = st.tabs(
    [
        "📊 Overview", "💰 Unit Economics", "🧪 Experiment",
        "🧹 Data Quality", "❓ Business Questions", "📋 Order Details"
    ]
)


# =========================================================
# TAB 1 - OVERVIEW
# =========================================================

with overview_tab:
    st.markdown("### Key Performance Indicators")

    k1, k2, k3 = st.columns(3)
    k4, k5, k6 = st.columns(3)

    k1.metric("Total Orders", f"{total_orders:,}")
    k2.metric("GMV", money(total_gmv))
    k3.metric("Average Order Value", money(aov))
    k4.metric("Contribution Margin / Order", money(margin_per_order))
    k5.metric("Repeat Customer Rate", f"{repeat_rate:.2f}%")
    k6.metric("On-Time Delivery", f"{on_time_rate:.2f}%")

    st.divider()
    left, right = st.columns(2)

    with left:
        st.markdown("### Orders by City")
        city_data = (
            filtered.groupby("city_clean").size()
            .reset_index(name="orders")
            .sort_values("orders", ascending=False)
        )
        if not city_data.empty:
            fig = px.bar(
                city_data, x="city_clean", y="orders",
                color="city_clean", text_auto=True,
                title="Order Volume by City"
            )
            fig.update_layout(
                xaxis_title="City", yaxis_title="Orders", showlegend=False
            )
            st.plotly_chart(fig, use_container_width=True)

    with right:
        st.markdown("### Day vs Night Orders")
        period_data = (
            filtered.groupby("period").size().reset_index(name="orders")
        )
        if not period_data.empty:
            fig = px.pie(
                period_data, names="period", values="orders",
                hole=0.5, title="Order Distribution"
            )
            st.plotly_chart(fig, use_container_width=True)

    left, right = st.columns(2)
    with left:
        st.markdown("### Weekly Order Trend")
        weekly = (
            filtered.groupby("week").size()
            .reset_index(name="orders").sort_values("week")
        )
        if not weekly.empty:
            fig = px.line(
                weekly, x="week", y="orders", markers=True,
                title="Orders per Week"
            )
            st.plotly_chart(fig, use_container_width=True)

    with right:
        st.markdown("### GMV and Net Revenue by City")
        city_financial = (
            filtered.groupby("city_clean")
            .agg(GMV=("gmv", "sum"), Net_Revenue=("net_revenue", "sum"))
            .reset_index()
        )
        if not city_financial.empty:
            fig = px.bar(
                city_financial, x="city_clean",
                y=["GMV", "Net_Revenue"], barmode="group",
                title="GMV vs Net Revenue"
            )
            st.plotly_chart(fig, use_container_width=True)

    st.info(
        "Use the sidebar filters to explore performance by city, hour band, "
        "week, experiment group and date."
    )


# =========================================================
# TAB 2 - UNIT ECONOMICS
# =========================================================

with unit_tab:
    st.markdown("### Contribution Margin Analysis")
    st.caption(
        "Net revenue = 22% of (GMV - discounts) + delivery fees. "
        "Variable costs include rider and packaging costs. Night-store costs "
        "include enabled store-nights, including zero-order nights."
    )

    u1, u2, u3 = st.columns(3)
    u1.metric("Variable Margin", money(variable_margin_total))
    u2.metric("Refund Revenue Impact", money(refund_total))
    u3.metric("Night Store Costs", money(store_cost_total))
    st.metric("Total Contribution Margin", money(total_margin))

    st.divider()
    city_margin = (
        filtered.groupby("city_clean")["variable_margin"]
        .sum().reset_index()
    )
    city_refunds = (
        selected_costs.groupby("city_clean")["refund_impact"]
        .sum().reset_index()
    )
    city_stores = (
        selected_costs.groupby("city_clean")["store_cost"]
        .sum().reset_index()
    )

    city_margin = city_margin.merge(
        city_refunds, on="city_clean", how="left"
    ).merge(
        city_stores, on="city_clean", how="left"
    ).fillna(0)

    city_margin["contribution_margin"] = (
        city_margin["variable_margin"]
        + city_margin["refund_impact"]
        - city_margin["store_cost"]
    )

    left, right = st.columns(2)
    with left:
        st.markdown("### Contribution Margin by City")
        if not city_margin.empty:
            fig = px.bar(
                city_margin, x="city_clean", y="contribution_margin",
                color="contribution_margin", text_auto=".2s",
                title="Total Contribution Margin"
            )
            st.plotly_chart(fig, use_container_width=True)

    with right:
        st.markdown("### Day vs Night Margin")
        period_margin = (
            filtered.groupby("period")["variable_margin"]
            .sum().reset_index()
        )
        if not period_margin.empty:
            period_margin["store_cost"] = 0.0
            period_margin["refund_impact"] = 0.0
            period_margin.loc[
                period_margin["period"] == "Night", "store_cost"
            ] = store_cost_total
            period_margin.loc[
                period_margin["period"] == "Night", "refund_impact"
            ] = refund_total
            period_margin["contribution_margin"] = (
                period_margin["variable_margin"]
                + period_margin["refund_impact"]
                - period_margin["store_cost"]
            )
            fig = px.bar(
                period_margin, x="period", y="contribution_margin",
                color="period", title="Day vs Night Contribution Margin"
            )
            st.plotly_chart(fig, use_container_width=True)

    st.divider()
    st.markdown("### Contribution Margin by Hour")
    hourly = (
        filtered.groupby("hour")["variable_margin"]
        .sum().reset_index()
    )
    hourly["allocated_store_cost"] = 0.0
    if period_filter != "Day":
        for hour in range(4):
            hourly.loc[
                hourly["hour"] == hour, "allocated_store_cost"
            ] = store_cost_total / 4

    hourly["contribution_margin"] = (
        hourly["variable_margin"] - hourly["allocated_store_cost"]
    )
    if not hourly.empty:
        fig = px.bar(
            hourly, x="hour", y="contribution_margin",
            color="contribution_margin",
            title="Contribution Margin by Hour (IST)"
        )
        st.plotly_chart(fig, use_container_width=True)

    st.markdown("### Unit Economics by City")
    if not city_margin.empty:
        st.dataframe(city_margin, use_container_width=True, hide_index=True)

    st.caption(
        "For the hourly chart, night-store costs are divided equally across "
        "the four night hours. This is a display allocation."
    )


# =========================================================
# TAB 3 - EXPERIMENT ANALYSIS
# =========================================================

with experiment_tab:
    st.markdown("### Free Delivery Experiment")
    st.caption(
        "Assigned customers are the denominator, including assigned users "
        "who placed zero night orders."
    )

    exp_orders = orders[orders["period"] == "Night"].copy()
    exp_orders = exp_orders[
        exp_orders["experiment_group"].notna()
    ].copy()

    customer_orders = (
        exp_orders.groupby("customer_id")
        .agg(
            night_orders=("order_id", "nunique"),
            night_gmv=("gmv", "sum"),
            customer_variable_margin=("variable_margin", "sum")
        )
        .reset_index()
    )

    exp_counts = assignment.merge(
        customer_orders, on="customer_id", how="left"
    )
    fill_columns = [
        "night_orders", "night_gmv", "customer_variable_margin"
    ]
    exp_counts[fill_columns] = exp_counts[fill_columns].fillna(0)
    exp_counts["converted"] = (exp_counts["night_orders"] > 0).astype(int)

    exp_summary = (
        exp_counts.groupby("experiment_group")
        .agg(
            assigned_users=("customer_id", "nunique"),
            converted_users=("converted", "sum"),
            night_orders=("night_orders", "sum"),
            total_night_gmv=("night_gmv", "sum"),
            total_customer_margin=("customer_variable_margin", "sum"),
            average_customer_margin=("customer_variable_margin", "mean")
        )
        .reset_index()
    )

    exp_summary["conversion_rate"] = (
        exp_summary["converted_users"]
        / exp_summary["assigned_users"].replace(0, float("nan")) * 100
    )
    exp_summary["orders_per_user"] = (
        exp_summary["night_orders"]
        / exp_summary["assigned_users"].replace(0, float("nan"))
    )
    exp_summary["AOV"] = (
        exp_summary["total_night_gmv"]
        / exp_summary["night_orders"].replace(0, float("nan"))
    )

    st.markdown("#### Experiment Performance")
    st.dataframe(exp_summary, use_container_width=True, hide_index=True)

    if not exp_summary.empty:
        left, right = st.columns(2)
        with left:
            fig = px.bar(
                exp_summary, x="experiment_group", y="conversion_rate",
                color="experiment_group", title="Conversion Rate by Group",
                text_auto=".2f"
            )
            st.plotly_chart(fig, use_container_width=True)
        with right:
            fig = px.bar(
                exp_summary, x="experiment_group", y="orders_per_user",
                color="experiment_group",
                title="Night Orders per Assigned User", text_auto=".3f"
            )
            st.plotly_chart(fig, use_container_width=True)

        left, right = st.columns(2)
        with left:
            fig = px.bar(
                exp_summary, x="experiment_group", y="AOV",
                color="experiment_group", title="Average Order Value"
            )
            st.plotly_chart(fig, use_container_width=True)
        with right:
            fig = px.bar(
                exp_summary, x="experiment_group",
                y="average_customer_margin", color="experiment_group",
                title="Average Customer Variable Margin"
            )
            st.plotly_chart(fig, use_container_width=True)

    st.markdown("#### Statistical Significance: Conversion")
    control = exp_counts[exp_counts["experiment_group"] == "control"]
    treatment = exp_counts[exp_counts["experiment_group"] == "free_delivery"]

    if len(control) > 0 and len(treatment) > 0:
        n1, n2 = len(control), len(treatment)
        x1, x2 = int(control["converted"].sum()), int(treatment["converted"].sum())
        p1, p2 = x1 / n1, x2 / n2
        pooled = (x1 + x2) / (n1 + n2)
        standard_error = math.sqrt(
            pooled * (1 - pooled) * (1 / n1 + 1 / n2)
        )
        z_value = (p2 - p1) / standard_error if standard_error else 0
        p_value = math.erfc(abs(z_value) / math.sqrt(2))
        difference = p2 - p1
        ci_se = math.sqrt(
            p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2
        )
        ci_low = difference - 1.96 * ci_se
        ci_high = difference + 1.96 * ci_se

        s1, s2, s3 = st.columns(3)
        s1.metric("Conversion Difference", f"{difference * 100:.2f} pp")
        s2.metric("Z Statistic", f"{z_value:.3f}")
        s3.metric("P Value", f"{p_value:.5f}")
        st.write(
            "95% confidence interval: "
            f"{ci_low * 100:.2f} to {ci_high * 100:.2f} percentage points."
        )

        if p_value < 0.05:
            st.success("Conversion difference is statistically significant at 5%.")
        else:
            st.warning("Conversion difference is not statistically significant at 5%.")
    else:
        st.warning("Both control and free_delivery groups are needed.")

    st.divider()
    st.markdown("#### Weekly Experiment Trend")
    weekly_exp = (
        exp_orders.groupby(["week", "experiment_group"])["order_id"]
        .nunique().reset_index(name="night_orders")
    )
    if not weekly_exp.empty:
        fig = px.line(
            weekly_exp, x="week", y="night_orders",
            color="experiment_group", markers=True,
            title="Weekly Night Orders by Experiment Group"
        )
        st.plotly_chart(fig, use_container_width=True)
        st.caption(
            "A weekly trend can help inspect whether results change over time; "
            "it does not by itself prove a novelty effect."
        )

    st.markdown("#### Randomization Check")
    assignment_balance = (
        assignment.groupby("experiment_group")
        .agg(assigned_customers=("customer_id", "nunique"))
        .reset_index()
    )
    assignment_balance["assignment_share"] = (
        assignment_balance["assigned_customers"]
        / assignment_balance["assigned_customers"].sum() * 100
    )
    st.dataframe(
        assignment_balance, use_container_width=True, hide_index=True
    )


# =========================================================
# TAB 4 - DATA QUALITY
# =========================================================

with quality_tab:
    st.markdown("### Data Quality and Cleaning Summary")
    st.caption("Checks calculated from the raw and processed project datasets.")

    q1, q2, q3 = st.columns(3)
    q1.metric("Raw Order Rows", f"{quality['raw_rows']:,}")
    q2.metric("Clean Delivered Orders", f"{quality['clean_delivered']:,}")
    q3.metric("Deduplicated Rows", f"{quality['deduplicated_rows']:,}")

    q4, q5, q6 = st.columns(3)
    q4.metric("Exact Duplicate Rows", f"{quality['exact_duplicates']:,}")
    q5.metric("Test Orders", f"{quality['test_orders']:,}")
    q6.metric("Repeated Order IDs", f"{quality['repeated_order_ids']:,}")

    q7, q8, q9 = st.columns(3)
    q7.metric("UTC Timestamp Rows", f"{quality['utc_rows']:,}")
    q8.metric("Refund Rows", f"{quality['refund_rows']:,}")
    q9.metric("Cancelled Rows", f"{quality['cancelled_rows']:,}")

    quality_table = pd.DataFrame({
        "Check": [
            "Raw orders", "Clean delivered orders", "Deduplicated orders",
            "Exact duplicate rows in raw data", "Test orders in raw data",
            "Repeated order IDs in raw data", "UTC timestamp rows",
            "Refund rows", "Cancelled rows"
        ],
        "Rows": [
            quality["raw_rows"], quality["clean_delivered"],
            quality["deduplicated_rows"], quality["exact_duplicates"],
            quality["test_orders"], quality["repeated_order_ids"],
            quality["utc_rows"], quality["refund_rows"],
            quality["cancelled_rows"]
        ]
    })
    st.dataframe(quality_table, use_container_width=True, hide_index=True)

    st.info(
        "City spelling corrections and midnight-window impact must be "
        "reported using the verified counts from the cleaning notebook."
    )

    status_data = (
        all_orders["status"].astype(str).str.upper()
        .value_counts().rename_axis("status").reset_index(name="rows")
    )
    fig = px.pie(
        status_data, names="status", values="rows",
        hole=0.45, title="Order Status Distribution"
    )
    st.plotly_chart(fig, use_container_width=True)


# =========================================================
# TAB 5 - BUSINESS QUESTIONS
# =========================================================

with questions_tab:
    st.markdown("### Business Questions and Answers")
    st.caption(
        "Answers respond to the current dashboard filters. Q10 and Q11 "
        "refer to the complete raw dataset."
    )

    night = filtered[filtered["period"] == "Night"]
    day = filtered[filtered["period"] == "Day"]

    filtered_refunds = refunds.copy()
    if city_filter != "All":
        filtered_refunds = filtered_refunds[
            filtered_refunds["city_clean"] == city_filter
        ]
    if week_filter != "All":
        filtered_refunds = filtered_refunds[
            filtered_refunds["week"] == week_filter
        ]
    if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
        filtered_refunds = filtered_refunds[
            (filtered_refunds["date"] >= pd.Timestamp(date_range[0]))
            & (
                filtered_refunds["date"]
                < pd.Timestamp(date_range[1]) + pd.Timedelta(days=1)
            )
        ]
    if period_filter != "All":
        filtered_refunds = filtered_refunds[
            filtered_refunds["period"] == period_filter
        ]

    q2 = filtered.groupby("city_clean")["gmv"].sum()
    q2_refund = filtered_refunds.groupby("city_clean")["gmv"].sum()
    q2 = q2.add(q2_refund, fill_value=0).sort_values(ascending=False)

    night_share = safe_percent(len(night), len(filtered))
    day_aov = day["gmv"].mean() if len(day) else 0
    night_aov = night["gmv"].mean() if len(night) else 0
    day_on_time = day.loc[day["on_time"].notna(), "on_time"].mean() * 100 if day["on_time"].notna().any() else 0
    night_on_time = night.loc[night["on_time"].notna(), "on_time"].mean() * 100 if night["on_time"].notna().any() else 0

    night_refund_impact = filtered_refunds[
        filtered_refunds["period"] == "Night"
    ]["refund_impact"].sum()
    day_refund_impact = filtered_refunds[
        filtered_refunds["period"] == "Day"
    ]["refund_impact"].sum()

    night_cost = (
        selected_costs["store_cost"].sum()
        if period_filter != "Day" else 0
    )
    night_margin_total = (
        night["variable_margin"].sum()
        + night_refund_impact
        - night_cost
    )
    night_margin_per_order = (
        night_margin_total / len(night) if len(night) else 0
    )
    day_margin_total = (
        day["variable_margin"].sum() + day_refund_impact
    )
    day_margin_per_order = (
        day_margin_total / len(day) if len(day) else 0
    )

    night_repeat_counts = night.groupby("customer_id")["order_id"].nunique()
    night_repeat_rate = (
        night_repeat_counts.ge(2).mean() * 100
        if not night_repeat_counts.empty else 0
    )

    refund_gmv_by_period = filtered_refunds.groupby("period")["gmv"].sum().abs()
    delivered_gmv_by_period = filtered.groupby("period")["gmv"].sum()
    refund_rates = (
        refund_gmv_by_period
        / delivered_gmv_by_period.replace(0, float("nan")) * 100
    )

    question_rows = [
        {
            "Question": "Q1. Total cleaned delivered orders",
            "Answer": f"{len(filtered):,}",
            "Query / Logic": "COUNT(DISTINCT order_id) from cleaned delivered orders"
        },
        {
            "Question": "Q2. Net GMV by city",
            "Answer": "; ".join(
                f"{city}: {money(value)}" for city, value in q2.items()
            ),
            "Query / Logic": "SUM(delivered GMV) + SUM(negative refund GMV), grouped by city"
        },
        {
            "Question": "Q3. Night order share",
            "Answer": f"{night_share:.2f}%",
            "Query / Logic": "Night delivered orders / total delivered orders * 100"
        },
        {
            "Question": "Q4. Day vs Night AOV",
            "Answer": f"Day: {money(day_aov)} | Night: {money(night_aov)}",
            "Query / Logic": "AVG(GMV), grouped by IST hour band"
        },
        {
            "Question": "Q5. On-time delivery",
            "Answer": f"Day: {day_on_time:.2f}% | Night: {night_on_time:.2f}%",
            "Query / Logic": "On-time delivered orders / orders with valid delivery times * 100"
        },
        {
            "Question": "Q6. Contribution margin per order",
            "Answer": f"Day: {money(day_margin_per_order)} | Night: {money(night_margin_per_order)}",
            "Query / Logic": "Net revenue - rider cost - packaging - refund impact - allocated night-store cost"
        },
        {
            "Question": "Q7. Night margin by city",
            "Answer": "See the city-level table below.",
            "Query / Logic": "Night variable margin + night refund impact - city night-store costs"
        },
        {
            "Question": "Q8. Night repeat rate",
            "Answer": f"{night_repeat_rate:.2f}%",
            "Query / Logic": "Night customers with 2+ orders / all night customers * 100"
        },
        {
            "Question": "Q9. Refund rate by period",
            "Answer": "; ".join(
                f"{period}: {value:.2f}%"
                for period, value in refund_rates.dropna().items()
            ),
            "Query / Logic": "ABS(refund GMV) / delivered GMV, grouped by original order period"
        },
        {
            "Question": "Q10. Exact duplicate rows in raw data",
            "Answer": f"{quality['exact_duplicates']:,}",
            "Query / Logic": "COUNT of exact duplicate raw records"
        },
        {
            "Question": "Q11. UTC timestamp rows",
            "Answer": f"{quality['utc_rows']:,}",
            "Query / Logic": "COUNT(*) WHERE raw created_at ends with 'Z'"
        },
        {
            "Question": "Q12. Free delivery experiment",
            "Answer": "See the Experiment tab for assigned users, conversion and order frequency.",
            "Query / Logic": "Night orders and conversion per assigned customer, grouped by experiment group"
        }
    ]

    st.dataframe(
        pd.DataFrame(question_rows),
        use_container_width=True,
        hide_index=True
    )

    st.markdown("#### Night Contribution Margin by City")
    city_night = (
        night.groupby("city_clean")["variable_margin"]
        .sum().reset_index()
    )
    city_refund_night = (
        filtered_refunds[filtered_refunds["period"] == "Night"]
        .groupby("city_clean")["refund_impact"]
        .sum().reset_index()
    )
    city_night_cost = (
        selected_costs.groupby("city_clean")["store_cost"]
        .sum().reset_index()
    )

    city_night = city_night.merge(
        city_refund_night, on="city_clean", how="left"
    ).merge(
        city_night_cost, on="city_clean", how="left"
    ).fillna(0)

    city_night["night_orders"] = (
        night.groupby("city_clean")["order_id"].nunique()
        .reindex(city_night["city_clean"]).values
    )
    city_night["contribution_margin"] = (
        city_night["variable_margin"]
        + city_night["refund_impact"]
        - city_night["store_cost"]
    )
    city_night["margin_per_order"] = (
        city_night["contribution_margin"]
        / city_night["night_orders"].replace(0, float("nan"))
    )

    st.dataframe(
        city_night.sort_values("margin_per_order"),
        use_container_width=True,
        hide_index=True
    )


# =========================================================
# TAB 6 - ORDER DETAILS
# =========================================================

with details_tab:
    st.markdown("### Order-Level Details")
    st.caption("Search, inspect and download the filtered order records.")

    search_order = st.text_input("Search by Order ID")
    detail_data = filtered.copy()

    if search_order:
        detail_data = detail_data[
            detail_data["order_id"].astype(str)
            .str.contains(search_order, case=False, na=False)
        ]

    display_columns = [
        "order_id", "customer_id", "city_clean", "created_at_ist",
        "period", "gmv", "discount", "delivery_fee",
        "variable_margin", "experiment_group"
    ]
    available_columns = [
        column for column in display_columns
        if column in detail_data.columns
    ]

    st.metric("Filtered Order Records", f"{len(detail_data):,}")
    st.dataframe(
        detail_data[available_columns].head(500),
        use_container_width=True,
        hide_index=True
    )

    csv_data = detail_data[available_columns].to_csv(index=False).encode("utf-8")
    st.download_button(
        label="⬇ Download Filtered Orders CSV",
        data=csv_data,
        file_name="zippto_filtered_orders.csv",
        mime="text/csv"
    )


# =========================================================
# FOOTER
# =========================================================

st.divider()
st.caption(
    "Zippto Night Owl | India AI Open – Round 2 | "
    "Source: supplied project datasets and cost assumptions."
)
