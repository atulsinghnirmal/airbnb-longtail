"""Step 4: aggregate AirROI monthly_rates to geography x month panels.

Usage:
    python src/03_build_panel.py --monthly data/raw/monthly_rates_1000.csv \
        --geo data/interim/listing_geographies.parquet --ttl 12

DuckDB handles the monthly aggregation without loading the whole file into pandas.
The national-scale run still needs to be tested.

Activity definitions:
  listed: a row exists for the listing this month.
  booked: AirROI reports at least one reserved night this month.
  active: a listing with an observed row and at least one reported reservation
          this month or during the previous TTL-1 calendar months.

I use 12 months to retain seasonal properties. This is an activity proxy,
not proof that the property was available for rent. Try 3 and 6 months too.
The entry-window checks flag the period from the first observed month to the
next July; the *_clean totals leave these months out. They are not ground truth.

Outputs (data/processed/):
  panel_bg_month.parquet / .csv, panel_zcta_month.parquet / .csv
  Columns per room type rt in {entire_home, private_room, other} and 'all':
    listed_<rt>, booked_<rt>, active_<rt>, reserved_nights_<rt>, revenue_<rt>,
    reserved_nights_clean_<rt>, revenue_clean_<rt>
  plus share_entry_window (share of listed listing-months in an entry window).
"""
import argparse
from pathlib import Path

import duckdb

ROOM_TYPES = ["entire_home", "private_room", "other"]
DETAIL_TYPES = ["hotel_room", "shared_room", "unknown"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--monthly", default="data/raw/monthly_rates_1000.csv")
    ap.add_argument("--geo", default="data/interim/listing_geographies.parquet")
    ap.add_argument("--ttl", type=int, default=12, help="months a booking keeps a listing active")
    ap.add_argument("--outdir", default="data/processed")
    ap.add_argument("--no-csv", action="store_true", help="skip CSV copies (CSV is also skipped above 5M rows)")
    ap.add_argument("--id-crosswalk", default="data/interim/id_to_earliest_date.csv",
                    help="experimental ID-bin date rule (optional)")
    ap.add_argument("--universe", choices=["observed", "all"], default="observed",
                    help="observed: geographies that ever have a listing; all: every 2020 BG/ZCTA in the "
                         "states covered (zeros where there is no Airbnb, needed for the long-tail analysis)")
    ap.add_argument("--keep-pre-creation", action="store_true",
                    help="keep rows flagged by the experimental ID-date rule")
    ap.add_argument("--detailed-room-types", action="store_true",
                    help="also report hotel, shared, and unknown room types")
    a = ap.parse_args()
    if a.ttl < 1:
        ap.error("--ttl must be at least 1")
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect()
    reader = "read_parquet" if a.monthly.endswith(".parquet") else "read_csv_auto"
    con.execute(f"""
        CREATE VIEW m_raw AS
        SELECT listing_id, CAST(date_trunc('month', CAST(date AS DATE)) AS DATE) AS month, reserved_days, revenue,
               MIN(CAST(date_trunc('month', CAST(date AS DATE)) AS DATE)) OVER (PARTITION BY listing_id) AS first_month
        FROM {reader}('{a.monthly}')
    """)
    duplicates = con.execute("""
        SELECT COUNT(*) FROM (
            SELECT listing_id, month FROM m_raw
            GROUP BY listing_id, month HAVING COUNT(*) > 1
        )
    """).fetchone()[0]
    if duplicates:
        raise ValueError("Duplicate listing-month keys. Resolve them before building the panel.")

    # The ID-date crosswalk is a rough historical check, not a creation date.
    # Use --keep-pre-creation to see results without this rule.
    if Path(a.id_crosswalk).exists() and not a.keep_pre_creation:
        con.execute(f"""
            CREATE VIEW m AS
            SELECT r.* FROM m_raw r
            LEFT JOIN read_csv_auto('{a.id_crosswalk}') c
              ON (r.listing_id // 1000000) * 1000000 = c.bin
            WHERE c.earliest_month IS NULL OR r.month >= CAST(c.earliest_month AS DATE)
        """)
        n_raw, n_kept = con.execute("SELECT (SELECT COUNT(*) FROM m_raw), (SELECT COUNT(*) FROM m)").fetchone()
        print(f"rows excluded by ID-date rule: {n_raw - n_kept:,} of {n_raw:,} ({(n_raw - n_kept) / n_raw:.0%})")
    else:
        con.execute("CREATE VIEW m AS SELECT * FROM m_raw")
        print("no id crosswalk used: keeping all AirROI rows")
    con.execute(f"""
        CREATE VIEW g AS
        SELECT listing_id, bg, tract, county, zcta,
               CASE WHEN room_type IN ('entire_home','private_room','hotel_room','shared_room')
                    THEN room_type ELSE 'unknown' END AS rt
        FROM read_parquet('{a.geo}')
    """)

    bad_geo = con.execute("""
        SELECT COUNT(*) FROM (
            SELECT listing_id FROM g
            GROUP BY listing_id HAVING COUNT(*) > 1
        )
    """).fetchone()[0]
    if bad_geo:
        raise ValueError("Duplicate listing IDs in geography crosswalk.")

    # Mark observed listing-months with the booking and activity indicators.
    con.execute(f"""
        CREATE TABLE lm AS
        WITH base AS (SELECT * FROM m)
        SELECT b.listing_id, b.month, b.reserved_days, b.revenue,
               -- entry window: first observed month up to (not incl.) the next July
               b.month < make_date(year(first_month) + CASE WHEN month(first_month) >= 7 THEN 1 ELSE 0 END, 7, 1)
                   AS entry_window,
               (b.reserved_days > 0) AS booked,
               MAX(CASE WHEN b.reserved_days > 0 THEN 1 ELSE 0 END) OVER (
                   PARTITION BY b.listing_id ORDER BY b.month
                   RANGE BETWEEN INTERVAL {a.ttl - 1} MONTH PRECEDING AND CURRENT ROW) = 1 AS active,
               g.bg, g.zcta, g.rt
        FROM base b JOIN g USING (listing_id)
    """)
    n_unmatched = con.execute("SELECT COUNT(DISTINCT listing_id) FROM m WHERE listing_id NOT IN (SELECT listing_id FROM g)").fetchone()[0]
    print("listings in monthly file without a geography:", n_unmatched)
    missing_geo = con.execute("SELECT COUNT(*) FROM lm WHERE bg IS NULL OR zcta IS NULL").fetchone()[0]
    if n_unmatched or missing_geo:
        raise ValueError("Missing geographic assignments. Resolve or document unmatched IDs first.")

    def agg_cols(rt=None):
        if rt is None:
            cond = "TRUE"
        elif rt == "other":
            cond = "rt NOT IN ('entire_home', 'private_room')"
        else:
            cond = f"rt = '{rt}'"
        sfx = "all" if rt is None else rt
        return f"""
            COUNT(*) FILTER (WHERE {cond})                                   AS listed_{sfx},
            COUNT(*) FILTER (WHERE {cond} AND booked)                        AS booked_{sfx},
            COUNT(*) FILTER (WHERE {cond} AND active)                        AS active_{sfx},
            COALESCE(SUM(reserved_days) FILTER (WHERE {cond}), 0)            AS reserved_nights_{sfx},
            COALESCE(SUM(revenue) FILTER (WHERE {cond}), 0)                  AS revenue_{sfx},
            COALESCE(SUM(reserved_days) FILTER (WHERE {cond} AND NOT entry_window), 0) AS reserved_nights_clean_{sfx},
            COALESCE(SUM(revenue) FILTER (WHERE {cond} AND NOT entry_window), 0)       AS revenue_clean_{sfx}"""

    types = ROOM_TYPES + (DETAIL_TYPES if a.detailed_room_types else [])
    cols = ",".join([agg_cols()] + [agg_cols(rt) for rt in types])

    def universe_sql(unit):
        if a.universe == "observed":
            return f"SELECT DISTINCT {unit} FROM lm WHERE {unit} IS NOT NULL"
        if unit == "bg":  # all block groups in the states we downloaded in step 3
            return "SELECT DISTINCT GEOID AS bg FROM read_parquet('data/external/bg_2020_*.parquet')"
        # ZCTAs that intersect those states: take ZCTAs of the listings' states via BG->ZCTA is not
        # nested, so use the national ZCTA list (restrict later with a state crosswalk if needed)
        return "SELECT DISTINCT ZCTA5CE20 AS zcta FROM read_parquet('data/external/zcta_2020.parquet')"

    first_month, last_month = con.execute(
        "SELECT MIN(month), MAX(month) FROM m_raw"
    ).fetchone()

    for unit in ["bg", "zcta"]:
        # balanced panel: every geography that ever has a listing x every month
        con.execute(f"""
            CREATE OR REPLACE TABLE p_{unit} AS
            WITH agg AS (
                SELECT {unit}, month, {cols},
                       AVG(CASE WHEN entry_window THEN 1.0 ELSE 0.0 END) AS share_entry_window
                FROM lm GROUP BY {unit}, month
            ),
            grid AS (
                SELECT u.{unit}, d.month
                FROM ({universe_sql(unit)}) u
                CROSS JOIN (
                    SELECT CAST(generate_series AS DATE) AS month
                    FROM generate_series(
                        DATE '{first_month}', DATE '{last_month}', INTERVAL 1 MONTH)
                ) d
            )
            SELECT grid.{unit}, grid.month, agg.* EXCLUDE ({unit}, month)
            FROM grid LEFT JOIN agg USING ({unit}, month)
            ORDER BY 1, 2
        """)
        # zero-fill counts for geography-months with no listings
        numeric = [r[0] for r in con.execute(f"DESCRIBE p_{unit}").fetchall()
                   if r[0] not in (unit, "month", "share_entry_window")]
        con.execute(f"UPDATE p_{unit} SET " + ", ".join(f"{c} = COALESCE({c}, 0)" for c in numeric))
        if unit == "bg":
            con.execute("ALTER TABLE p_bg ADD COLUMN tract VARCHAR; ALTER TABLE p_bg ADD COLUMN county VARCHAR;")
            con.execute("UPDATE p_bg SET tract = substr(bg, 1, 11), county = substr(bg, 1, 5)")
        con.execute(f"COPY p_{unit} TO '{out}/panel_{unit}_month.parquet' (FORMAT parquet)")
        n_rows = con.execute(f"SELECT COUNT(*) FROM p_{unit}").fetchone()[0]
        if not a.no_csv and n_rows <= 5_000_000:
            con.execute(f"COPY p_{unit} TO '{out}/panel_{unit}_month.csv' (HEADER)")
        n, ng, nm = con.execute(f"SELECT COUNT(*), COUNT(DISTINCT {unit}), COUNT(DISTINCT month) FROM p_{unit}").fetchone()
        print(f"panel_{unit}_month: {n:,} rows = {ng:,} geographies x {nm} months")

    # sanity: totals must match listing-level data
    tot = con.execute("SELECT SUM(reserved_days), SUM(revenue) FROM lm").fetchone()  # after filtering
    for unit in ["bg", "zcta"]:
        t = con.execute(f"SELECT SUM(reserved_nights_all), SUM(revenue_all) FROM p_{unit}").fetchone()
        assert abs(t[0] - tot[0]) < 1e-6 and abs(t[1] - tot[1]) < 1e-3, (unit, t, tot)
    print("check passed: panel totals equal listing-level totals")


if __name__ == "__main__":
    main()
