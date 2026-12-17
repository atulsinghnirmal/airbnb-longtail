"""Check the saved sample panels against the original monthly file.

Run from the project folder:
    python src/06_check_sample.py

This verifies sums and keys without downloading Census boundaries again.
"""
from pathlib import Path

import pandas as pd

RAW = Path("data/raw")
PROCESSED = Path("data/processed")
CROSSWALK = Path("data/interim/id_to_earliest_date.csv")


def check_sample():
    monthly = pd.read_csv(RAW / "monthly_rates_1000.csv", parse_dates=["date"])
    dates = pd.read_csv(CROSSWALK, parse_dates=["earliest_month"])
    date_lookup = dates.set_index("bin")["earliest_month"]

    # Reproduce the optional ID-bin filter used in the saved sample outputs.
    id_bin = (monthly["listing_id"] // 1_000_000) * 1_000_000
    earliest = id_bin.map(date_lookup)
    kept = monthly.loc[earliest.isna() | (monthly["date"] >= earliest)].copy()

    print(f"Raw rows: {len(monthly):,}; retained rows: {len(kept):,}")
    first = monthly.groupby("listing_id")["date"].min()
    first_dates = kept["listing_id"].map(first)
    july_year = first_dates.dt.year + (first_dates.dt.month >= 7).astype(int)
    entry_window = kept["date"] < pd.to_datetime(july_year.astype(str) + "-07-01")
    # For each observed row, find the most recent reported reservation.
    kept = kept.sort_values(["listing_id", "date"])
    booked_month = kept["date"].where(kept["reserved_days"] > 0)
    last_booking = booked_month.groupby(kept["listing_id"]).ffill()
    lag = (kept["date"].dt.year - last_booking.dt.year) * 12
    lag += kept["date"].dt.month - last_booking.dt.month

    expected = {
        "listed_all": len(kept),
        "booked_all": (kept["reserved_days"] > 0).sum(),
        "reserved_nights_all": kept["reserved_days"].sum(),
        "revenue_all": kept["revenue"].sum(),
        "active_all": lag.between(0, 11).sum(),
        "reserved_nights_clean_all": kept.loc[~entry_window, "reserved_days"].sum(),
        "revenue_clean_all": kept.loc[~entry_window, "revenue"].sum(),
    }

    for unit in ["bg", "zcta"]:
        panel = pd.read_csv(PROCESSED / f"panel_{unit}_month.csv",
                            dtype={unit: str}, parse_dates=["month"])
        assert not panel.duplicated([unit, "month"]).any()
        assert len(panel) == panel[unit].nunique() * panel.month.nunique()
        assert panel[unit].str.len().eq(12 if unit == "bg" else 5).all()

        for column, total in expected.items():
            actual = panel[column].sum()
            assert abs(actual - total) < 0.01, (unit, column, actual, total)

        for measure in ["listed", "booked", "active", "reserved_nights", "revenue",
                        "reserved_nights_clean", "revenue_clean"]:
            combined = sum(panel[f"{measure}_{room}"]
                           for room in ["entire_home", "private_room", "other"])
            assert (panel[f"{measure}_all"] - combined).abs().max() < 0.01

        assert (panel["booked_all"] <= panel["active_all"]).all()
        assert (panel["active_all"] <= panel["listed_all"]).all()
        print(f"{unit}: {len(panel):,} rows, "
              f"{panel[unit].nunique():,} areas, {panel.month.nunique()} months; checks passed.")

    print("These checks verify aggregate consistency, not actual Airbnb bookings.")


if __name__ == "__main__":
    check_sample()
