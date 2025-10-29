#!/usr/bin/env python3
"""
no3_no4_plotly_dashboard.py

Creates an interactive Plotly HTML dashboard and Excel summary for NO3 / NO4 hourly prices.

Usage:
    python no3_no4_plotly_dashboard.py --csv path/to/NO3_NO4_prices.csv --outdir dashboard_out

Outputs:
 - dashboard_out/no3_no4_dashboard.html
 - dashboard_out/no3_no4_summary.xlsx
"""

import os
import argparse
from datetime import datetime
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
from statsmodels.api import OLS, add_constant

# ---------- Helpers ----------
def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", required=True, help="CSV file with columns: timestamp,NO3,NO4")
    p.add_argument("--outdir", default="dashboard_out", help="Output directory")
    p.add_argument("--tz", default="Europe/Oslo", help="Target timezone (default Europe/Oslo)")
    return p.parse_args()

def safe_read_csv(path, tz):
    df = pd.read_csv(path, parse_dates=[0], index_col=0)
    # Handle timezone-aware timestamps properly
    df.index = pd.to_datetime(df.index, utc=True)
    # Convert to target timezone
    df.index = df.index.tz_convert(tz)
    # Normalize column names
    cols = list(df.columns)
    if len(cols) >= 2:
        df = df.rename(columns={cols[0]: "NO3", cols[1]: "NO4"})
    else:
        raise SystemExit("CSV must contain at least two columns for NO3 and NO4 prices.")
    return df

def compute_features(df):
    df = df.copy()
    df["spread"] = df["NO3"] - df["NO4"]
    # Rolling means (7-day and 30-day)
    df["NO3_ma_7d"]  = df["NO3"].rolling(24*7, min_periods=1).mean()
    df["NO4_ma_7d"]  = df["NO4"].rolling(24*7, min_periods=1).mean()
    df["spread_ma_7d"]= df["spread"].rolling(24*7, min_periods=1).mean()
    df["NO3_ma_30d"] = df["NO3"].rolling(24*30, min_periods=1).mean()
    df["NO4_ma_30d"] = df["NO4"].rolling(24*30, min_periods=1).mean()

    df["hour"] = df.index.hour
    df["date"] = df.index.date
    df["year"] = df.index.year
    df["month"] = df.index.month
    df["month_name"] = df.index.strftime("%b")
    df["weekday"] = df.index.day_name()
    df["is_weekend"] = df.index.dayofweek >= 5
    return df

def kpi_summary(df):
    # Compute KPI summary table
    stats = {}
    for col in ["NO3", "NO4", "spread"]:
        s = df[col].dropna()
        stats[col] = {
            "mean": s.mean(),
            "median": s.median(),
            "std": s.std(),
            "min": s.min(),
            "min_date": s.idxmin(),
            "max": s.max(),
            "max_date": s.idxmax(),
            "count": s.count()
        }
    # correlation
    corr = df[["NO3","NO4"]].corr().iloc[0,1]
    stats["correlation_NO3_NO4"] = corr
    return stats

# ---------- Plot builders ----------
def fig_time_series(df):
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df.index, y=df["NO3"], mode="lines", name="NO3", line=dict(width=1)))
    fig.add_trace(go.Scatter(x=df.index, y=df["NO4"], mode="lines", name="NO4", line=dict(width=1)))
    # rolling averages
    fig.add_trace(go.Scatter(x=df.index, y=df["NO3_ma_7d"], mode="lines", name="NO3 7d MA", line=dict(width=2, dash="dash")))
    fig.add_trace(go.Scatter(x=df.index, y=df["NO4_ma_7d"], mode="lines", name="NO4 7d MA", line=dict(width=2, dash="dash")))
    fig.update_layout(title="Hourly Spot Prices — NO3 vs NO4 (7-Day Moving Average)", xaxis_title="Time", yaxis_title="EUR/MWh", legend=dict(orientation="h"))
    return fig

def fig_spread(df):
    fig = go.Figure()
    fig.add_trace(go.Bar(x=df.index, y=df["spread"], name="Spread (NO3 - NO4)", marker=dict()))
    fig.add_trace(go.Scatter(x=df.index, y=df["spread_ma_7d"], name="Spread 7d MA", line=dict(color="black", width=2)))
    fig.update_layout(title="Price spread (NO3 - NO4)", xaxis_title="Time", yaxis_title="EUR/MWh", showlegend=True)
    return fig

def fig_monthly_avg(df):
    monthly = df[["NO3","NO4"]].resample("M").mean()
    fig = go.Figure()
    fig.add_trace(go.Bar(x=monthly.index, y=monthly["NO3"], name="NO3"))
    fig.add_trace(go.Bar(x=monthly.index, y=monthly["NO4"], name="NO4"))
    fig.update_layout(barmode="group", title="Monthly Average Spot Prices", xaxis_title="Month", yaxis_title="EUR/MWh")
    return fig

def fig_yearly_box(df):
    # Boxplots per year for NO3 and NO4
    years = sorted(df["year"].unique())
    fig = go.Figure()
    for col in ["NO3","NO4"]:
        for y in years:
            sub = df.loc[df["year"]==y, col].dropna()
            fig.add_trace(go.Box(y=sub, name=f"{col} {y}", boxmean="sd"))
    fig.update_layout(title="Yearly distribution (boxplots) by zone & year", yaxis_title="EUR/MWh")
    return fig

def fig_hour_month_heatmap(df, zone="NO3"):
    # pivot: hour (0-23) rows × month (1-12) columns average price
    pivot = df.pivot_table(index="hour", columns="month", values=zone, aggfunc="mean")
    # ensure columns 1..12 present
    months = list(range(1,13))
    pivot = pivot.reindex(columns=months)
    fig = go.Figure(data=go.Heatmap(z=pivot.values, x=[datetime(2000,m,1).strftime("%b") for m in pivot.columns],
                                    y=pivot.index, colorscale="Viridis"))
    fig.update_layout(title=f"Average {zone} price by hour (rows) and month (cols)", xaxis_title="Month", yaxis_title="Hour of day")
    return fig

def fig_hourly_profile(df):
    # average by hour
    hourly = df.groupby("hour")[["NO3","NO4"]].mean().reset_index()
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=hourly["hour"], y=hourly["NO3"], mode="lines+markers", name="NO3"))
    fig.add_trace(go.Scatter(x=hourly["hour"], y=hourly["NO4"], mode="lines+markers", name="NO4"))
    fig.update_layout(title="Average Hourly Price Pattern", xaxis_title="Hour (0-23)", yaxis_title="EUR/MWh")
    return fig

def fig_scatter_reg(df):
    # scatter NO3 vs NO4 with linear regression line
    sub = df[["NO3","NO4"]].dropna()
    x = sub["NO4"].values
    y = sub["NO3"].values
    X = add_constant(x)
    model = OLS(y, X).fit()
    slope = model.params[1]
    intercept = model.params[0]
    # regression line points
    x_line = np.linspace(np.nanmin(x), np.nanmax(x), 100)
    y_line = intercept + slope * x_line
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=sub["NO4"], y=sub["NO3"], mode="markers", name="Observations", marker=dict(size=3, opacity=0.6)))
    fig.add_trace(go.Scatter(x=x_line, y=y_line, mode="lines", name=f"OLS fit: y={intercept:.2f}+{slope:.2f}x", line=dict(color="red")))
    fig.update_layout(title="Price Correlation: NO3 vs NO4 (with Trendline)", xaxis_title="NO4 (EUR/MWh)", yaxis_title="NO3 (EUR/MWh)")
    return fig, model

def fig_histograms(df):
    fig = make_subplots = False
    # create two histograms overlay
    fig = go.Figure()
    fig.add_trace(go.Histogram(x=df["NO3"].dropna(), nbinsx=100, name="NO3", opacity=0.6))
    fig.add_trace(go.Histogram(x=df["NO4"].dropna(), nbinsx=100, name="NO4", opacity=0.6))
    fig.update_layout(barmode="overlay", title="Spot Price Distribution", xaxis_title="EUR/MWh")
    return fig

def fig_correlation_matrix(df):
    corr = df[["NO3","NO4","spread"]].corr()
    fig = px.imshow(corr, text_auto=True, aspect="auto", title="Correlation matrix")
    return fig

# ---------- Main ----------
def main():
    args = parse_args()
    os.makedirs(args.outdir, exist_ok=True)

    df = safe_read_csv(args.csv, args.tz)
    df = compute_features(df)

    # Summary KPIs
    stats = kpi_summary(df)

    # Build figures - only the ones we want
    figs = {}
    figs["time_series"] = fig_time_series(df)
    figs["monthly"] = fig_monthly_avg(df)
    figs["hourly_profile"] = fig_hourly_profile(df)
    scatter_fig, olsmodel = fig_scatter_reg(df)
    figs["scatter"] = scatter_fig
    figs["hist"] = fig_histograms(df)

    # Build an HTML dashboard by embedding each figure sequentially
    html_parts = []
    html_parts.append("""<html>
<head>
    <meta charset='utf-8'>
    <title>NO3/NO4 Prices Dashboard</title>
    <script src='https://cdn.plot.ly/plotly-latest.min.js'></script>
    <style>
        body { font-family: Arial, sans-serif; margin: 20px; background-color: #f5f5f5; }
        h1 { color: #333; }
        h2 { color: #666; margin-top: 30px; }
        table { border-collapse: collapse; margin: 20px 0; background-color: white; }
        table td, table th { border: 1px solid #ddd; padding: 8px; }
        table th { background-color: #4CAF50; color: white; }
        table tr:nth-child(even) { background-color: #f2f2f2; }
    </style>
</head>
<body>""")
    html_parts.append("<h1>NO3 / NO4 Price Dashboard</h1>")
    html_parts.append(f"<p>Generated: {datetime.utcnow().isoformat()} UTC</p>")
    # KPIs / executive summary block
    html_parts.append("<h2>Executive Summary</h2>")
    html_parts.append("<table border='1' cellpadding='6' cellspacing='0'>")
    html_parts.append("<tr><th>Metric</th><th>NO3</th><th>NO4</th><th>Spread</th></tr>")
    html_parts.append(f"<tr><td>Mean</td><td>{stats['NO3']['mean']:.2f}</td><td>{stats['NO4']['mean']:.2f}</td><td>{stats['spread']['mean']:.2f}</td></tr>")
    html_parts.append(f"<tr><td>Std dev</td><td>{stats['NO3']['std']:.2f}</td><td>{stats['NO4']['std']:.2f}</td><td>{stats['spread']['std']:.2f}</td></tr>")
    html_parts.append(f"<tr><td>Min</td><td>{stats['NO3']['min']:.2f} ({stats['NO3']['min_date']})</td><td>{stats['NO4']['min']:.2f} ({stats['NO4']['min_date']})</td><td>{stats['spread']['min']:.2f}</td></tr>")
    html_parts.append(f"<tr><td>Max</td><td>{stats['NO3']['max']:.2f} ({stats['NO3']['max_date']})</td><td>{stats['NO4']['max']:.2f} ({stats['NO4']['max_date']})</td><td>{stats['spread']['max']:.2f}</td></tr>")
    html_parts.append(f"<tr><td>Correlation (NO3 vs NO4)</td><td colspan='3'>{stats['correlation_NO3_NO4']:.4f}</td></tr>")
    html_parts.append("</table><hr/>")

    # Insert figures
    for title, fig in figs.items():
        html_parts.append(f"<h2>{fig.layout.title.text}</h2>")
        # to_html fragment (full plotly.js included only once)
        fragment = pio.to_html(fig, include_plotlyjs=(False), full_html=False, config={"displayModeBar": True})
        html_parts.append(fragment)

    html_parts.append("</body></html>")
    html = "\n".join(html_parts)

    html_path = os.path.join(args.outdir, "no3_no4_dashboard.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Wrote dashboard HTML: {html_path}")

    # Save Excel workbook with raw data + summary
    excel_path = os.path.join(args.outdir, "no3_no4_summary.xlsx")
    with pd.ExcelWriter(excel_path, engine="xlsxwriter") as writer:
        # Raw data (remove timezone for Excel compatibility)
        df_no_tz = df.copy()
        df_no_tz.index = df_no_tz.index.tz_localize(None)
        df_no_tz.to_excel(writer, sheet_name="raw_hourly")
        # Monthly averages
        monthly = df[["NO3","NO4","spread"]].resample("M").mean()
        monthly.index = monthly.index.tz_localize(None)
        monthly.to_excel(writer, sheet_name="monthly_avg")
        # Yearly summary
        yearly = df[["NO3","NO4","spread"]].resample("Y").agg(["mean","std","min","max"])
        yearly.index = yearly.index.tz_localize(None)
        yearly.to_excel(writer, sheet_name="yearly_summary")
        # KPI sheet (simple)
        kpi_df = pd.DataFrame.from_dict({
            (k if not isinstance(k, tuple) else "_".join(map(str,k))): v
            for k, v in {
                "NO3_mean": stats["NO3"]["mean"],
                "NO4_mean": stats["NO4"]["mean"],
                "NO3_std": stats["NO3"]["std"],
                "NO4_std": stats["NO4"]["std"],
                "NO3_max": stats["NO3"]["max"],
                "NO4_max": stats["NO4"]["max"],
                "NO3_min": stats["NO3"]["min"],
                "NO4_min": stats["NO4"]["min"],
                "correlation_NO3_NO4": stats["correlation_NO3_NO4"]
            }.items()
        }, orient="index", columns=["value"])
        kpi_df.to_excel(writer, sheet_name="KPIs")
    print(f"Wrote Excel summary: {excel_path}")

    print("Done. Open the HTML dashboard in a browser. If you want it as a single file to share, the HTML produced above is self-contained (uses plotly CDN).")

if __name__ == "__main__":
    main()
