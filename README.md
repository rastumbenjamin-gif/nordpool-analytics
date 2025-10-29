# NO3/NO4 Electricity Price Analytics

Tools for downloading Norwegian electricity spot prices (NO3 and NO4 bidding zones) from ENTSO-E and creating interactive dashboards.

## Files

- `konsensjoner.py` - Downloads hourly day-ahead electricity prices from ENTSO-E API
- `plotly_dashboard.py` - Creates an interactive HTML dashboard with visualizations
- `no3_no4_dashboard.html` - Pre-generated dashboard (sample)

## Requirements

```bash
pip install requests pandas pytz entsoe tqdm plotly xlsxwriter statsmodels
```

## Usage

### 1. Download electricity prices from ENTSO-E

You'll need an ENTSO-E API key (free at https://transparency.entsoe.eu/):
```bash
export ENTSOE_API_KEY="your_api_key_here"
python konsensjoner.py --start 2020-01-01 --end 2025-10-29
```

This creates:
- `prices_out/NO3_prices_*.csv`
- `prices_out/NO4_prices_*.csv` 
- `prices_out/NO3_NO4_prices_*.csv` (combined)
- `prices_out/NO3_NO4_prices_*.parquet` (combined)

### 2. Generate interactive dashboard

```bash
python plotly_dashboard.py --csv prices_out/NO3_NO4_prices_2020-01-01_to_2025-10-29.csv --outdir dashboard_out
```

This creates:
- `dashboard_out/no3_no4_dashboard.html` - Interactive dashboard with 6 charts
- `dashboard_out/no3_no4_summary.xlsx` - Excel workbook with data summaries

### Dashboard Features

The HTML dashboard includes:
1. **Executive Summary** - Key statistics (mean, std dev, min, max, correlation)
2. **Hourly Spot Prices** - NO3 vs NO4 with 7-day moving averages
3. **Monthly Average Spot Prices** - Grouped bar chart
4. **Average Hourly Price Pattern** - Diurnal profile
5. **Price Correlation** - NO3 vs NO4 scatter with trendline
6. **Spot Price Distribution** - Histograms

## Data Source

- **API**: ENTSO-E Transparency Platform (https://transparency.entsoe.eu/)
- **Zones**: NO3 (Southern Norway) and NO4 (Central Norway)
- **Currency**: EUR/MWh
- **Frequency**: Hourly day-ahead prices

## License

MIT

