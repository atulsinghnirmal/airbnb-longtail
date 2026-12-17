"""Step 5: cross-check AirROI against Inside Airbnb (IA) reviews.

Usage (after downloading IA files for one or more areas into data/raw/insideairbnb/<area>/):
    python src/05_validate_insideairbnb.py --ia-dir data/raw/insideairbnb

Each <area>/ folder should contain IA's summary files:
    reviews.csv   (listing_id, date)      one row per review
    listings.csv  (id, latitude, longitude, room_type, ...)

Airbnb listing ids are the same in both sources, so we join on id. Checks:
  1. Entry: AirROI first month vs IA first review month -> how late AirROI starts
     tracking (we expect large lags, given the 7 tracking batches in step 2).
  2. Activity: monthly reviews vs AirROI reserved nights, inside vs outside the
     entry window. If the 100% occupancy months are artefacts, reviews should NOT
     rise with them.
  3. Exit: IA last review vs AirROI "active" (TTL) status -> how many listings
     AirROI keeps "active" long after their last review.
  4. Review-based supply (Zervas et al. TTL on reviews; Alyakoob & Rahman use
     reviews per household) as an alternative supply measure, computed for
     every month, including months before AirROI started tracking a listing.
Outputs: output/tables/ia_*.csv
"""
import argparse
from pathlib import Path

import pandas as pd

TTL = 12


def load_ia(ia_dir):
    revs, lists = [], []
    for area in sorted(p for p in sorted(Path(ia_dir).iterdir()) if p.is_dir()):
        r = pd.read_csv(area / "reviews.csv", parse_dates=["date"])
        r["area"] = area.name
        revs.append(r[["listing_id", "date", "area"]])
        li = pd.read_csv(area / "listings.csv")
        li["area"] = area.name
        lists.append(li.rename(columns={"id": "listing_id"}))
    return pd.concat(revs), pd.concat(lists)


def review_ttl_supply(rm, ttl=TTL):
    """Listing is active in month t if it has a review in [t-ttl+1, t]."""
    rows = []
    for lid, g in rm.groupby("listing_id"):
        months = pd.period_range(g.month.min(), g.month.max() + ttl - 1, freq="M")
        has = g.set_index("month").reviews.reindex(months, fill_value=0) > 0
        act = has.rolling(ttl, min_periods=1).max().astype(bool)
        rows.append(pd.DataFrame({"listing_id": lid, "month": months, "active_reviews": act.values}))
    return pd.concat(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ia-dir", default="data/raw/insideairbnb")
    ap.add_argument("--monthly", default="data/raw/monthly_rates_1000.csv")
    ap.add_argument("--out", default="output/tables")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    R, IL = load_ia(a.ia_dir)
    id_date_crosswalk(a.ia_dir)
    columns = ["listing_id", "date", "reserved_days", "occupancy"]
    if a.monthly.endswith(".parquet"):
        M = pd.read_parquet(a.monthly, columns=columns)
        M["date"] = pd.to_datetime(M["date"])
    else:
        M = pd.read_csv(a.monthly, usecols=columns, parse_dates=["date"])
    M["month"] = M.date.dt.to_period("M")
    first = M.groupby("listing_id").month.transform("min")
    next_july = pd.PeriodIndex([pd.Period(f"{p.year + (p.month >= 7)}-07", "M") for p in first], freq="M")
    M["entry_window"] = M.month.values < next_july

    common = set(M.listing_id) & set(R.listing_id)
    print(f"IA listings with reviews: {R.listing_id.nunique():,} | AirROI listings: {M.listing_id.nunique():,} | "
          f"in both: {len(common):,}")
    if not common:
        print("No overlapping ids; nothing to compare (the 1,000-listing sample is sparse; use full AirROI data).")
        return

    R["month"] = R.date.dt.to_period("M")
    rm = R.groupby(["listing_id", "month"]).size().rename("reviews").reset_index()

    # 1. entry lag
    e = pd.DataFrame({
        "airroi_first": M.groupby("listing_id").month.min(),
        "ia_first_review": rm.groupby("listing_id").month.min(),
    }).dropna()
    e["lag_months"] = (e.airroi_first - e.ia_first_review).apply(lambda x: x.n)
    e.to_csv(out / "ia_entry_lag.csv")
    print("AirROI tracking lag vs first review (months):\n", e.lag_months.describe().round(1))

    # 2. activity: reviews vs reserved nights
    j = M.merge(rm, on=["listing_id", "month"], how="left").fillna({"reviews": 0})
    j = j[j.listing_id.isin(common)]
    comp = j.groupby("entry_window")[["occupancy", "reviews", "reserved_days"]].apply(lambda d: pd.Series({
        "listing_months": len(d),
        "mean_occupancy": d.occupancy.mean(),
        "reviews_per_listing_month": d.reviews.mean(),
        "corr_reviews_reserved": d.reviews.corr(d.reserved_days),
    }))
    comp.to_csv(out / "ia_reviews_vs_reserved.csv")
    print(comp.round(3))

    # 3. exit: AirROI months after last review
    last_rev = rm.groupby("listing_id").month.max()
    j["after_last_review"] = j.month > j.listing_id.map(last_rev)
    print("AirROI listing-months after the listing's last IA review:", f"{j.after_last_review.mean():.1%}")

    # 4. review-based supply by month (all months, incl. pre-tracking)
    s = review_ttl_supply(rm[rm.listing_id.isin(common)])
    s.groupby("month").active_reviews.sum().to_csv(out / "ia_review_ttl_supply.csv")


def id_date_crosswalk(ia_dir, out_csv="data/interim/id_to_earliest_date.csv", bin_size=1_000_000):
    """For older numeric Airbnb IDs, use reviews to estimate a rough ID-bin date: the 2nd percentile of first-review
    dates, minus a 3-month buffer (listing creation precedes the first review).
    Used to flag unusually early AirROI rows; it is not a verified creation date."""
    R = pd.concat(pd.read_csv(p / "reviews.csv", parse_dates=["date"])
                  for p in sorted(Path(ia_dir).iterdir()) if p.is_dir())
    fr = R.groupby("listing_id").date.min().reset_index()
    fr = fr[fr.listing_id < 1e9]  # only the older numeric IDs are used in this rule
    fr["bin"] = (fr.listing_id // bin_size) * bin_size
    cw = fr.groupby("bin").date.agg(n="size", p2=lambda s: s.quantile(0.02)).reset_index()
    cw["earliest_month"] = (cw.p2 - pd.DateOffset(months=3)).dt.to_period("M").dt.to_timestamp()
    # enforce monotonicity: earliest date can't decrease with id
    cw["earliest_month"] = cw.earliest_month.cummax()
    Path(out_csv).parent.mkdir(parents=True, exist_ok=True)
    cw.to_csv(out_csv, index=False)
    return cw


def flag_pre_creation(monthly_path, cw, bin_size=1_000_000):
    M = pd.read_csv(monthly_path, usecols=["listing_id", "date", "reserved_days", "revenue"], parse_dates=["date"])
    b = (M.listing_id // bin_size) * bin_size
    em = b.map(cw.set_index("bin").earliest_month)
    M["pre_creation"] = M.date < em
    return M


if __name__ == "__main__":
    main()
