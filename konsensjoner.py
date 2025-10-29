"""
get_no3_no4_prices.py

Fetch hourly day-ahead prices for Norway bidding zones NO3 and NO4 from ENTSO-E Transparency REST API,
chunking requests to avoid large-download failures and retrying transient errors.

Usage:
    export ENTSOE_API_KEY="your_entsoe_key_here"
    python get_no3_no4_prices.py --start 2020-10-29 --end 2025-10-29
"""

import os
import time
import argparse
from datetime import datetime, timedelta
import pytz
import pandas as pd
from entsoe import EntsoePandasClient
from requests.exceptions import HTTPError, ConnectionError
from tqdm import tqdm

# --- Configuration ---
ZONE_CODES = {
    "NO3": "NO_3",
    "NO4": "NO_4",
}
# default chunk size in days (safe: 365 or 90 if you had failures)
DEFAULT_CHUNK_DAYS = 365
MAX_RETRIES = 6
BACKOFF_FACTOR = 2.0
# Target timezone for final output
TARGET_TZ = pytz.timezone("Europe/Oslo")
# --- End config ---


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--start", required=True, help="Start date YYYY-MM-DD (inclusive)")
    p.add_argument("--end", required=True, help="End date YYYY-MM-DD (inclusive)")
    p.add_argument("--chunk-days", type=int, default=DEFAULT_CHUNK_DAYS, help="Days per API chunk")
    p.add_argument("--out-dir", default="prices_out", help="Output directory")
    return p.parse_args()


def daterange_chunks(start_dt, end_dt, chunk_days):
    cur = start_dt
    while cur <= end_dt:
        chunk_end = min(end_dt, cur + timedelta(days=chunk_days) - timedelta(days=1))
        yield cur, chunk_end
        cur = chunk_end + timedelta(days=1)


def robust_query(client, zone, start, end):
    """Query entsoe client with retries and exponential backoff."""
    attempt = 0
    while True:
        try:
            # entsoe-py expects timezone-aware datetimes in UTC
            series = client.query_day_ahead_prices(zone, start=start, end=end)
            # entsoe-py returns a pandas Series indexed in UTC usually
            return series
        except (HTTPError, ConnectionError, OSError) as exc:
            attempt += 1
            if attempt > MAX_RETRIES:
                raise RuntimeError(f"Failed to download {start} -> {end} after {MAX_RETRIES} retries") from exc
            sleep = BACKOFF_FACTOR ** attempt
            print(f"[WARN] transient error on {zone} {start.date()}->{end.date()} attempt {attempt}. sleeping {sleep:.1f}s")
            time.sleep(sleep)
        except Exception as e:
            # For any other exception, raise (you can choose to handle xml parsing errors here)
            raise


def fetch_zone_range(client, zone_code, start_dt, end_dt, chunk_days):
    parts = []
    for chunk_start, chunk_end in tqdm(list(daterange_chunks(start_dt, end_dt, chunk_days)),
                                      desc=f"Chunks {zone_code}"):
        # entsoe expects UTC timezone aware datetimes (start inclusive, end exclusive). We'll request end +1 day to be safe.
        chunk_start_utc = pd.Timestamp(datetime(chunk_start.year, chunk_start.month, chunk_start.day, 0, 0), tz='UTC')
        chunk_end_utc = pd.Timestamp(datetime(chunk_end.year, chunk_end.month, chunk_end.day, 23, 0), tz='UTC')
        series = robust_query(client, zone_code, chunk_start_utc, chunk_end_utc)
        parts.append(series)
    if not parts:
        return pd.Series(dtype="float64")
    s = pd.concat(parts).sort_index()
    # Remove duplicate indexes if any (keep first)
    s = s[~s.index.duplicated(keep='first')]
    # Convert to Europe/Oslo timezone and ensure hourly frequency
    s = s.tz_localize('UTC') if s.index.tz is None else s
    s = s.tz_convert(TARGET_TZ)
    s = s.sort_index()
    # Reindex to a continuous hourly range between start and end to reveal missing hours
    full_index = pd.date_range(s.index[0], s.index[-1], freq='H', tz=TARGET_TZ)
    s = s.reindex(full_index)
    return s


def main():
    args = parse_args()
    start_dt = datetime.strptime(args.start, "%Y-%m-%d").date()
    end_dt = datetime.strptime(args.end, "%Y-%m-%d").date()
    os.makedirs(args.out_dir, exist_ok=True)

    api_key = os.getenv("ENTSOE_API_KEY")
    if not api_key:
        raise SystemExit("Please set ENTSOE_API_KEY environment variable with your ENTSO-E API key.")

    client = EntsoePandasClient(api_key=api_key)

    results = {}
    for label, zone in ZONE_CODES.items():
        print(f"\nFetching {label} ({zone}) from {start_dt} to {end_dt} with chunk {args.chunk_days} days...")
        series = fetch_zone_range(client, zone, start_dt, end_dt, args.chunk_days)
        df = series.to_frame(name="price_eur_per_mwh")
        # Save CSV per zone
        csv_path = os.path.join(args.out_dir, f"{label}_prices_{args.start}_to_{args.end}.csv")
        df.to_csv(csv_path, index=True)
        print(f"Saved {csv_path}  (rows: {len(df)})")
        results[label] = df

    # Combine both zones into one DataFrame (columns NO3, NO4)
    combined = pd.concat([results.get("NO3")["price_eur_per_mwh"].rename("NO3"),
                          results.get("NO4")["price_eur_per_mwh"].rename("NO4")],
                         axis=1)
    combined_path = os.path.join(args.out_dir, f"NO3_NO4_prices_{args.start}_to_{args.end}.parquet")
    combined.to_parquet(combined_path)
    print(f"Saved combined parquet: {combined_path}")

    # Also save CSV combined
    combined_csv = os.path.join(args.out_dir, f"NO3_NO4_prices_{args.start}_to_{args.end}.csv")
    combined.to_csv(combined_csv)
    print(f"Saved combined csv: {combined_csv}")
    print("Done.")


if __name__ == "__main__":
    main()
