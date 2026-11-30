#!/usr/bin/env python3
"""
Download OWID energy dataset, process it, compute derivatives, and output compact JSON
for the Global Energy Dashboard.

Usage: python3 prepare_data.py
Output: energy_data.json
"""

import argparse
import csv
import json
import os
import subprocess
import time
import urllib.request
from collections import defaultdict
from datetime import date

OWID_URL = "https://raw.githubusercontent.com/owid/energy-data/refs/heads/master/owid-energy-data.csv"
CSV_CACHE = "owid-energy-data.csv"
OUTPUT_FILE = "energy_data.json"
MIN_YEAR = 2000

# World Bank indicators for GDP data (more current than OWID)
WB_INDICATORS = {
    "NY.GDP.MKTP.CD": "gdp",          # GDP current US$
    "NY.GDP.PCAP.CD": "gdp_pc",       # GDP per capita current US$
    "NY.GDP.MKTP.KD.ZG": "gdp_growth",  # GDP growth annual %
    "FP.CPI.TOTL.ZG": "inflation",    # Inflation, consumer prices (annual %)
}

# IMF World Economic Outlook indicators (for forecast data)
IMF_INDICATORS = {
    "PCPIPCH": "inflation",     # Inflation rate, avg consumer prices (% change)
    "NGDP_RPCH": "gdp_growth",  # Real GDP growth (% change)
    "NGDPD": "imf_gdp",         # Nominal GDP (billions USD)
    "PPPPC": "imf_gdp_pc",      # GDP per capita PPP (USD)
    "LP": "imf_pop",            # Population (millions)
    "LUR": "unemployment",      # Unemployment rate (% of labor force)
    "BCA_NGDPD": "ca_balance",  # Current account balance (% of GDP)
    "GGXWDG_NGDP": "gov_debt",  # General government gross debt (% of GDP)
    "GGXCNL_NGDP": "fiscal_balance",  # Government net lending/borrowing (% of GDP)
}
IMF_URL_TEMPLATE = "https://www.imf.org/external/datamapper/api/v1/{indicator}?periods={periods}"
IMF_CACHE_DIR = "wb_cache"
WB_URL_TEMPLATE = (
    "https://api.worldbank.org/v2/country/all/indicator/{indicator}"
    "?format=json&per_page=20000&date={min_year}:{max_year}"
)
WB_CACHE_DIR = "wb_cache"

# ISO code -> region mapping
REGION_MAP = {
    # North America
    "USA": "North America", "CAN": "North America", "MEX": "North America",
    "GTM": "Central America", "BLZ": "Central America", "SLV": "Central America",
    "HND": "Central America", "NIC": "Central America", "CRI": "Central America",
    "PAN": "Central America",
    # Caribbean
    "CUB": "Caribbean", "JAM": "Caribbean", "HTI": "Caribbean", "DOM": "Caribbean",
    "TTO": "Caribbean", "BHS": "Caribbean", "BRB": "Caribbean", "GRD": "Caribbean",
    "ATG": "Caribbean", "DMA": "Caribbean", "KNA": "Caribbean", "LCA": "Caribbean",
    "VCT": "Caribbean", "PRI": "Caribbean",
    # South America
    "BRA": "South America", "ARG": "South America", "COL": "South America",
    "VEN": "South America", "PER": "South America", "CHL": "South America",
    "ECU": "South America", "BOL": "South America", "PRY": "South America",
    "URY": "South America", "GUY": "South America", "SUR": "South America",
    # Western Europe
    "GBR": "Europe", "FRA": "Europe", "DEU": "Europe", "ITA": "Europe",
    "ESP": "Europe", "PRT": "Europe", "NLD": "Europe", "BEL": "Europe",
    "AUT": "Europe", "CHE": "Europe", "IRL": "Europe", "LUX": "Europe",
    "MCO": "Europe", "LIE": "Europe", "AND": "Europe", "MLT": "Europe",
    # Northern Europe
    "SWE": "Europe", "NOR": "Europe", "DNK": "Europe", "FIN": "Europe",
    "ISL": "Europe",
    # Eastern Europe
    "POL": "Europe", "CZE": "Europe", "SVK": "Europe", "HUN": "Europe",
    "ROU": "Europe", "BGR": "Europe", "HRV": "Europe", "SVN": "Europe",
    "SRB": "Europe", "BIH": "Europe", "MNE": "Europe", "MKD": "Europe",
    "ALB": "Europe", "XKX": "Europe", "EST": "Europe", "LVA": "Europe",
    "LTU": "Europe", "UKR": "Europe", "MDA": "Europe", "BLR": "Europe",
    "GRC": "Europe", "CYP": "Europe",
    # Russia & Central Asia
    "RUS": "Russia & Central Asia", "KAZ": "Russia & Central Asia",
    "UZB": "Russia & Central Asia", "TKM": "Russia & Central Asia",
    "KGZ": "Russia & Central Asia", "TJK": "Russia & Central Asia",
    "GEO": "Russia & Central Asia", "ARM": "Russia & Central Asia",
    "AZE": "Russia & Central Asia", "MNG": "Russia & Central Asia",
    # Middle East
    "SAU": "Middle East", "IRN": "Middle East", "IRQ": "Middle East",
    "ARE": "Middle East", "KWT": "Middle East", "QAT": "Middle East",
    "OMN": "Middle East", "BHR": "Middle East", "YEM": "Middle East",
    "JOR": "Middle East", "LBN": "Middle East", "SYR": "Middle East",
    "ISR": "Middle East", "PSE": "Middle East", "TUR": "Middle East",
    # East Asia
    "CHN": "East Asia", "JPN": "East Asia", "KOR": "East Asia",
    "PRK": "East Asia", "TWN": "East Asia", "HKG": "East Asia",
    "MAC": "East Asia",
    # South Asia
    "IND": "South Asia", "PAK": "South Asia", "BGD": "South Asia",
    "LKA": "South Asia", "NPL": "South Asia", "BTN": "South Asia",
    "MDV": "South Asia", "AFG": "South Asia",
    # Southeast Asia
    "IDN": "Southeast Asia", "THA": "Southeast Asia", "VNM": "Southeast Asia",
    "MYS": "Southeast Asia", "PHL": "Southeast Asia", "SGP": "Southeast Asia",
    "MMR": "Southeast Asia", "KHM": "Southeast Asia", "LAO": "Southeast Asia",
    "BRN": "Southeast Asia", "TLS": "Southeast Asia",
    # Oceania
    "AUS": "Oceania", "NZL": "Oceania", "PNG": "Oceania", "FJI": "Oceania",
    "SLB": "Oceania", "VUT": "Oceania", "WSM": "Oceania", "TON": "Oceania",
    "KIR": "Oceania", "FSM": "Oceania", "MHL": "Oceania", "PLW": "Oceania",
    "TUV": "Oceania", "NRU": "Oceania", "NCL": "Oceania",
    # North Africa
    "EGY": "Africa", "LBY": "Africa", "TUN": "Africa", "DZA": "Africa",
    "MAR": "Africa", "SDN": "Africa", "SSD": "Africa",
    # Sub-Saharan Africa
    "NGA": "Africa", "ZAF": "Africa", "KEN": "Africa", "ETH": "Africa",
    "GHA": "Africa", "TZA": "Africa", "UGA": "Africa", "MOZ": "Africa",
    "AGO": "Africa", "CMR": "Africa", "CIV": "Africa", "SEN": "Africa",
    "ZMB": "Africa", "ZWE": "Africa", "MLI": "Africa", "BFA": "Africa",
    "NER": "Africa", "TCD": "Africa", "MWI": "Africa", "RWA": "Africa",
    "BDI": "Africa", "SOM": "Africa", "SLE": "Africa", "LBR": "Africa",
    "CAF": "Africa", "COG": "Africa", "COD": "Africa", "GAB": "Africa",
    "GNQ": "Africa", "ERI": "Africa", "DJI": "Africa", "COM": "Africa",
    "MUS": "Africa", "SYC": "Africa", "CPV": "Africa", "STP": "Africa",
    "GIN": "Africa", "GMB": "Africa", "GNB": "Africa", "TGO": "Africa",
    "BEN": "Africa", "MDG": "Africa", "MRT": "Africa", "NAM": "Africa",
    "BWA": "Africa", "LSO": "Africa", "SWZ": "Africa",
}


def download_csv(url, cache_path, force=False):
    """Download CSV if not cached or cache is stale."""
    if os.path.exists(cache_path) and not force and not is_cache_stale(cache_path):
        size_mb = os.path.getsize(cache_path) / (1024 * 1024)
        print(f"Using cached {cache_path} ({size_mb:.1f} MB)")
        return cache_path
    print(f"Downloading {url}...")
    urllib.request.urlretrieve(url, cache_path)
    size_mb = os.path.getsize(cache_path) / (1024 * 1024)
    print(f"Downloaded {cache_path} ({size_mb:.1f} MB)")
    return cache_path


def download_wb_indicator(indicator, min_year, max_year, force=False):
    """Download a World Bank indicator, with local caching."""
    os.makedirs(WB_CACHE_DIR, exist_ok=True)
    cache_path = os.path.join(WB_CACHE_DIR, f"{indicator}.json")

    if os.path.exists(cache_path) and not force and not is_cache_stale(cache_path):
        print(f"Using cached WB {indicator}")
        with open(cache_path, "r") as f:
            return json.load(f)

    url = WB_URL_TEMPLATE.format(indicator=indicator, min_year=min_year, max_year=max_year)
    print(f"Downloading WB {indicator}...")

    all_records = []
    page = 1
    total_pages = 1

    while page <= total_pages:
        page_url = url + f"&page={page}"
        with urllib.request.urlopen(page_url) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        if not isinstance(data, list) or len(data) < 2:
            break

        total_pages = data[0].get("pages", 1)
        if data[1]:
            all_records.extend(data[1])
        page += 1

    with open(cache_path, "w") as f:
        json.dump(all_records, f)

    print(f"Downloaded WB {indicator}: {len(all_records)} records")
    return all_records


def build_wb_lookup(min_year, max_year, force=False):
    """Download all WB indicators and build {iso3: {year: {field: value}}} lookup."""
    wb_data = defaultdict(lambda: defaultdict(dict))

    for indicator, field_name in WB_INDICATORS.items():
        records = download_wb_indicator(indicator, min_year, max_year, force=force)
        for rec in records:
            iso3 = rec.get("countryiso3code", "").strip()
            year_str = rec.get("date", "")
            value = rec.get("value")

            if not iso3 or len(iso3) != 3 or not year_str:
                continue
            try:
                year = int(year_str)
            except ValueError:
                continue
            if value is not None:
                wb_data[iso3][year][field_name] = value

    print(f"WB lookup: {len(wb_data)} countries")
    return wb_data


def download_imf_forecasts(min_year, max_year):
    """Download IMF WEO forecast data. Returns {iso3: {year: {field: value}}}."""
    os.makedirs(IMF_CACHE_DIR, exist_ok=True)
    imf_data = defaultdict(lambda: defaultdict(dict))

    periods = ",".join(str(y) for y in range(min_year, max_year + 1))

    for indicator, field_name in IMF_INDICATORS.items():
        cache_path = os.path.join(IMF_CACHE_DIR, f"imf_{indicator}.json")

        if os.path.exists(cache_path) and not is_cache_stale(cache_path):
            print(f"Using cached IMF {indicator}")
            with open(cache_path, "r") as f:
                raw = json.load(f)
        else:
            url = IMF_URL_TEMPLATE.format(indicator=indicator, periods=periods)
            print(f"Downloading IMF {indicator}...")
            try:
                # IMF blocks Python urllib; use curl instead
                result = subprocess.run(
                    ["curl", "-s", "-f", url],
                    capture_output=True, text=True, timeout=30,
                )
                if result.returncode != 0:
                    raise RuntimeError(f"curl failed (exit {result.returncode})")
                raw = json.loads(result.stdout)
                with open(cache_path, "w") as f:
                    json.dump(raw, f)
            except Exception as e:
                print(f"Warning: IMF {indicator} download failed: {e}")
                continue

        # IMF format: {"values": {"INDICATOR": {"ISO3": {"2024": value, ...}}}}
        values = raw.get("values", {}).get(indicator, {})
        for iso3, year_vals in values.items():
            if not iso3 or len(iso3) != 3:
                continue
            for year_str, value in year_vals.items():
                try:
                    year = int(year_str)
                    if value is not None:
                        imf_data[iso3][year][field_name] = float(value)
                except (ValueError, TypeError):
                    continue

    print(f"IMF lookup: {len(imf_data)} countries")
    return imf_data


def is_cache_stale(path, max_age_days=30):
    """Check if a cache file is older than max_age_days."""
    if not os.path.exists(path):
        return True
    age = time.time() - os.path.getmtime(path)
    return age > max_age_days * 86400


def safe_float(val):
    """Convert to float, return None if empty or invalid."""
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def parse_csv(path):
    """Parse OWID CSV, return rows grouped by iso_code."""
    countries = defaultdict(list)
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            iso = row.get("iso_code", "").strip()
            # Skip aggregates and rows without valid ISO codes
            if not iso or iso.startswith("OWID_") or len(iso) != 3:
                continue
            year = safe_float(row.get("year"))
            if year is None or int(year) < MIN_YEAR:
                continue
            countries[iso].append(row)
    print(f"Parsed {len(countries)} countries")
    return countries


def compute_production(row):
    """Sum fossil fuel production as proxy for total energy production."""
    coal = safe_float(row.get("coal_production")) or 0
    oil = safe_float(row.get("oil_production")) or 0
    gas = safe_float(row.get("gas_production")) or 0
    total = coal + oil + gas
    return total if total > 0 else None


def build_year_data(row):
    """Extract relevant fields for a single country-year."""
    cons = safe_float(row.get("primary_energy_consumption"))
    prod = compute_production(row)
    return {
        "pop": safe_float(row.get("population")),
        "gdp": safe_float(row.get("gdp")),
        "cons": cons,
        "prod": prod,
        "cons_pc": safe_float(row.get("energy_per_capita")),
        "cons_growth": safe_float(row.get("energy_cons_change_pct")),
        "ren_share": safe_float(row.get("renewables_share_energy")),
        "fossil_share": safe_float(row.get("fossil_share_energy")),
        "low_carbon_share": safe_float(row.get("low_carbon_share_energy")),
        "nuclear_share": safe_float(row.get("nuclear_share_energy")),
        "mix": {
            "coal": safe_float(row.get("coal_consumption")),
            "oil": safe_float(row.get("oil_consumption")),
            "gas": safe_float(row.get("gas_consumption")),
            "nuclear": safe_float(row.get("nuclear_consumption")),
            "hydro": safe_float(row.get("hydro_consumption")),
            "solar": safe_float(row.get("solar_consumption")),
            "wind": safe_float(row.get("wind_consumption")),
            "bio": safe_float(row.get("biofuel_consumption")),
        },
        "elec_gen": safe_float(row.get("electricity_generation")),
        "carbon_intensity": safe_float(row.get("carbon_intensity_elec")),
    }


def compute_derivatives(years_data):
    """Compute production growth rates and smoothed growth rates."""
    sorted_years = sorted(years_data.keys())
    for i, yr in enumerate(sorted_years):
        d = years_data[yr]
        # Production growth: year-over-year
        if i > 0:
            prev = years_data[sorted_years[i - 1]]
            if d.get("prod") and prev.get("prod") and prev["prod"] > 0:
                d["prod_growth"] = round(
                    ((d["prod"] - prev["prod"]) / prev["prod"]) * 100, 2
                )
            else:
                d["prod_growth"] = None
        else:
            d["prod_growth"] = None

        # 3-year smoothed consumption growth
        if i >= 2:
            vals = []
            for j in range(max(0, i - 2), i + 1):
                g = years_data[sorted_years[j]].get("cons_growth")
                if g is not None:
                    vals.append(g)
            d["cons_growth_3y"] = round(sum(vals) / len(vals), 2) if vals else None
        else:
            d["cons_growth_3y"] = None

        # 3-year smoothed production growth
        if i >= 2:
            vals = []
            for j in range(max(0, i - 2), i + 1):
                g = years_data[sorted_years[j]].get("prod_growth")
                if g is not None:
                    vals.append(g)
            d["prod_growth_3y"] = round(sum(vals) / len(vals), 2) if vals else None
        else:
            d["prod_growth_3y"] = None

        # GDP per capita (skip if already set by World Bank)
        if "gdp_pc" not in d:
            if d.get("gdp") and d.get("pop") and d["pop"] > 0:
                d["gdp_pc"] = round(d["gdp"] / d["pop"], 2)
            else:
                d["gdp_pc"] = None

        # GDP growth: year-over-year (skip if already set by World Bank)
        if "gdp_growth" not in d:
            if i > 0:
                prev = years_data[sorted_years[i - 1]]
                if d.get("gdp") and prev.get("gdp") and prev["gdp"] > 0:
                    d["gdp_growth"] = round(
                        ((d["gdp"] - prev["gdp"]) / prev["gdp"]) * 100, 2
                    )
                else:
                    d["gdp_growth"] = None
            else:
                d["gdp_growth"] = None

        # 3-year smoothed GDP growth
        if i >= 2:
            vals = []
            for j in range(max(0, i - 2), i + 1):
                g = years_data[sorted_years[j]].get("gdp_growth")
                if g is not None:
                    vals.append(g)
            d["gdp_growth_3y"] = round(sum(vals) / len(vals), 2) if vals else None
        else:
            d["gdp_growth_3y"] = None

        # 3-year smoothed inflation
        if i >= 2:
            vals = []
            for j in range(max(0, i - 2), i + 1):
                g = years_data[sorted_years[j]].get("inflation")
                if g is not None:
                    vals.append(g)
            d["inflation_3y"] = round(sum(vals) / len(vals), 2) if vals else None
        else:
            d["inflation_3y"] = None


def round_values(obj):
    """Recursively round floats to 2 decimal places for compact JSON."""
    if isinstance(obj, dict):
        return {k: round_values(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [round_values(v) for v in obj]
    elif isinstance(obj, float):
        if obj == int(obj) and abs(obj) < 1e12:
            return int(obj)
        return round(obj, 2)
    return obj


def build_output(raw_countries, wb_data=None, imf_data=None):
    """Build the final JSON structure."""
    if wb_data is None:
        wb_data = {}
    if imf_data is None:
        imf_data = {}
    all_years = set()
    countries = {}
    latest_year = 0

    for iso, rows in raw_countries.items():
        name = rows[0].get("country", iso)
        region = REGION_MAP.get(iso, "Other")

        years_data = {}
        for row in rows:
            yr = int(float(row["year"]))
            yd = build_year_data(row)
            # Only include years where we have consumption data
            if yd["cons"] is not None:
                yd["_src"] = "OWID"
                # Overlay World Bank data (primary source, OWID is fallback)
                wb_year = wb_data.get(iso, {}).get(yr, {})
                for field in ("gdp", "gdp_pc", "gdp_growth", "inflation"):
                    if field in wb_year:
                        yd[field] = wb_year[field]
                        yd["_src"] = "OWID+WB"
                # IMF forecast fill-in (only set if WB didn't provide)
                imf_year = imf_data.get(iso, {}).get(yr, {})
                for field in ("inflation", "gdp_growth"):
                    if field not in yd or yd[field] is None:
                        if field in imf_year:
                            yd[field] = imf_year[field]
                            if "IMF" not in yd["_src"]:
                                yd["_src"] += "+IMF"
                # Always pull new IMF-only indicators (unemployment, debt, fiscal balance, current account)
                for field in ("unemployment", "ca_balance", "gov_debt", "fiscal_balance"):
                    if field in imf_year:
                        yd[field] = imf_year[field]
                        if "IMF" not in yd["_src"]:
                            yd["_src"] += "+IMF"
                years_data[yr] = yd
                all_years.add(yr)
                latest_year = max(latest_year, yr)

        # Synthesize 2025/2026 year entries from IMF WEO data
        # (OWID energy data doesn't cover these years yet)
        imf_country = imf_data.get(iso, {})
        for yr in sorted(imf_country.keys()):
            if yr in years_data:
                continue  # Already have OWID data for this year
            if yr < 2025:
                continue  # Only synthesize forward years
            imf_yr = imf_country[yr]
            # Need at least GDP growth or inflation to be useful
            if "gdp_growth" not in imf_yr and "inflation" not in imf_yr:
                continue
            yd = {
                "pop": None, "gdp": None, "cons": None, "prod": None,
                "cons_pc": None, "cons_growth": None, "ren_share": None,
                "fossil_share": None, "low_carbon_share": None, "nuclear_share": None,
                "mix": {}, "elec_gen": None, "carbon_intensity": None,
                "_src": "IMF WEO",
            }
            # Fill IMF economic data
            if "gdp_growth" in imf_yr:
                yd["gdp_growth"] = imf_yr["gdp_growth"]
            if "inflation" in imf_yr:
                yd["inflation"] = imf_yr["inflation"]
            if "imf_gdp" in imf_yr:
                yd["gdp"] = imf_yr["imf_gdp"] * 1e9  # IMF gives billions
            if "imf_gdp_pc" in imf_yr:
                yd["gdp_pc"] = imf_yr["imf_gdp_pc"]
            if "imf_pop" in imf_yr:
                yd["pop"] = int(imf_yr["imf_pop"] * 1e6)  # IMF gives millions
            # New IMF indicators
            for field in ("unemployment", "ca_balance", "gov_debt", "fiscal_balance"):
                if field in imf_yr:
                    yd[field] = imf_yr[field]
            years_data[yr] = yd
            all_years.add(yr)
            latest_year = max(latest_year, yr)

        if not years_data:
            continue

        compute_derivatives(years_data)

        # Clean up None values in mix to save space
        for yr, yd in years_data.items():
            yd["mix"] = {k: v for k, v in yd["mix"].items() if v is not None and v > 0}
            # Rename _src to src
            if "_src" in yd:
                yd["src"] = yd.pop("_src")
            # Remove None values at top level
            for key in list(yd.keys()):
                if yd[key] is None:
                    del yd[key]

        countries[iso] = {
            "name": name,
            "region": region,
            "years": {str(yr): round_values(yd) for yr, yd in sorted(years_data.items())},
        }

    sorted_years = sorted(all_years)
    print(f"Output: {len(countries)} countries, years {sorted_years[0]}-{sorted_years[-1]}, latest={latest_year}")

    # Determine latest year per source
    owid_max = 0
    imf_max = 0
    wb_max = 0
    for c in countries.values():
        for yr_str, yd in c["years"].items():
            yr = int(yr_str)
            src = yd.get("src", "")
            if "OWID" in src:
                owid_max = max(owid_max, yr)
            if "WB" in src:
                wb_max = max(wb_max, yr)
            if "IMF" in src:
                imf_max = max(imf_max, yr)

    return {
        "generated": str(date.today()),
        "latest_year": latest_year,
        "years": sorted_years,
        "sources": {
            "energy": {
                "name": "Our World in Data",
                "url": "https://github.com/owid/energy-data",
                "frequency": "annual",
                "latest_year": owid_max,
            },
            "gdp": {
                "name": "World Bank",
                "url": "https://data.worldbank.org",
                "frequency": "quarterly",
                "latest_year": wb_max,
            },
            "forecast": {
                "name": "IMF World Economic Outlook",
                "url": "https://www.imf.org/external/datamapper",
                "frequency": "biannual (Apr & Oct)",
                "latest_year": imf_max,
            },
        },
        "countries": countries,
    }


def main():
    parser = argparse.ArgumentParser(description="Prepare energy dashboard data")
    parser.add_argument("--force", action="store_true",
                        help="Force re-download all data (ignore cache)")
    args = parser.parse_args()

    if args.force:
        # Clear caches
        for path in [CSV_CACHE]:
            if os.path.exists(path):
                os.remove(path)
                print(f"Removed {path}")
        for d in [WB_CACHE_DIR]:
            if os.path.exists(d):
                import shutil
                shutil.rmtree(d)
                print(f"Removed {d}/")

    csv_path = download_csv(OWID_URL, CSV_CACHE, force=args.force)
    raw = parse_csv(csv_path)

    try:
        wb_data = build_wb_lookup(MIN_YEAR, 2029, force=args.force)
    except Exception as e:
        print(f"Warning: World Bank download failed ({e}), using OWID GDP only")
        wb_data = {}

    try:
        imf_data = download_imf_forecasts(MIN_YEAR, 2029)
    except Exception as e:
        print(f"Warning: IMF download failed ({e}), skipping forecasts")
        imf_data = {}

    data = build_output(raw, wb_data, imf_data)

    with open(OUTPUT_FILE, "w") as f:
        json.dump(data, f, separators=(",", ":"))

    size_kb = os.path.getsize(OUTPUT_FILE) / 1024
    print(f"Wrote {OUTPUT_FILE} ({size_kb:.0f} KB)")


if __name__ == "__main__":
    main()
