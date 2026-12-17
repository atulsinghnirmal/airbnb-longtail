"""Step 2: profile the AirROI listings + monthly_rates files.

Usage:
    python src/01_explore_airroi.py --listings data/raw/listings_sample_1000.csv \
        --monthly data/raw/monthly_rates_1000.csv --out output

Only the columns needed for the monthly checks are loaded. For a large file,
check available memory before running this step.
Outputs:
    output/tables/listing_entry_cohorts.csv   - entry/exit month counts
    output/tables/monthly_diagnostics.csv     - per-month listings, occupancy, 0%/100% shares
    output/tables/occ_by_months_since_entry.csv
    output/figures/monthly_diagnostics.png
    output/figures/occ_by_months_since_entry.png
"""
import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

BLUE, ORANGE = "#2a78d6", "#eb6834"
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e6e5e1"
VISIT_DATA_START = pd.Timestamp("2017-01-01")

MONTHLY_COLS = ["listing_id", "date", "vacant_days", "reserved_days", "occupancy", "revenue"]


def read_columns(path, columns):
    if str(path).endswith(".parquet"):
        return pd.read_parquet(path, columns=columns)
    return pd.read_csv(path, usecols=columns, dtype={"listing_id": "int64"})


def load(listings_path, monthly_path):
    listings = read_columns(listings_path, ["listing_id"])
    monthly = read_columns(monthly_path, MONTHLY_COLS)
    monthly["date"] = pd.to_datetime(monthly["date"])
    return listings, monthly


def add_entry_vars(M):
    """First/last month each listing appears, months since entry, and the
    'entry window': months from the first observation up to (not incl.) the
    first July after entry. In the sample almost every listing-month inside
    this window is 100% occupied. We flag it as a possible collection artifact."""
    g = M.groupby("listing_id").date
    M["first_month"] = g.transform("min")
    M["last_month"] = g.transform("max")
    M["months_since_entry"] = (M.date.dt.year - M.first_month.dt.year) * 12 + (
        M.date.dt.month - M.first_month.dt.month
    )
    next_july_year = M.first_month.dt.year + (M.first_month.dt.month >= 7).astype(int)
    next_july = pd.to_datetime(next_july_year.astype(str) + "-07-01")
    M["in_entry_window"] = M.date < next_july
    return M


def monthly_diagnostics(M):
    def stats(df):
        return df.groupby("date").agg(
            listings=("listing_id", "size"),
            mean_occupancy=("occupancy", "mean"),
            share_occ_0=("occupancy", lambda s: (s == 0).mean()),
            share_occ_100=("occupancy", lambda s: (s == 1).mean()),
        )

    allm = stats(M)
    clean = stats(M[~M.in_entry_window]).add_suffix("_excl_entry_window")
    return allm.join(clean)


def style(ax, title, vline=True):
    ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(INK2)
    ax.tick_params(colors=INK2, labelsize=8)
    if vline:
        ax.axvline(VISIT_DATA_START, color=INK2, lw=0.8, ls=":")


def plot_diagnostics(d, path):
    fig, axes = plt.subplots(2, 2, figsize=(11, 6.5), sharex=True)
    panels = [
        ("listings", "Listings in panel"),
        ("mean_occupancy", "Mean occupancy"),
        ("share_occ_0", "Share of listings at 0% occupancy"),
        ("share_occ_100", "Share of listings at 100% occupancy"),
    ]
    for ax, (col, title) in zip(axes.flat, panels):
        ax.plot(d.index, d[col], color=BLUE, lw=2, label="All listing-months")
        alt = col + "_excl_entry_window"
        if col != "listings":
            ax.plot(d.index, d[alt], color=ORANGE, lw=2, label="Excluding entry window")
            ax.set_ylim(0, 1)
        style(ax, title)
    axes[0, 1].legend(frameon=False, fontsize=8, loc="upper left")
    axes[0, 0].text(VISIT_DATA_START, axes[0, 0].get_ylim()[1] * 0.95, " visit data start (2017)",
                    fontsize=7, color=INK2, va="top")
    fig.suptitle("AirROI monthly_rates sample: panel size and occupancy by month", x=0.01, ha="left",
                 fontsize=12, color=INK)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_since_entry(t, path):
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.plot(t.index, t.share_occ_100, color=BLUE, lw=2, label="Share at 100%")
    ax.plot(t.index, t.mean_occupancy, color=ORANGE, lw=2, label="Mean occupancy")
    style(ax, "Occupancy by months since a listing first appears", vline=False)
    ax.set_xlabel("Months since first observation", fontsize=8, color=INK2)
    ax.set_ylim(0, 1)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--listings", default="data/raw/listings_sample_1000.csv")
    ap.add_argument("--monthly", default="data/raw/monthly_rates_1000.csv")
    ap.add_argument("--out", default="output")
    a = ap.parse_args()
    out = Path(a.out)
    (out / "tables").mkdir(parents=True, exist_ok=True)
    (out / "figures").mkdir(parents=True, exist_ok=True)

    L, M = load(a.listings, a.monthly)
    M = add_entry_vars(M)

    # --- structure checks -------------------------------------------------
    print(f"listings rows={len(L):,} unique ids={L.listing_id.nunique():,}")
    print(f"monthly rows={len(M):,} listings={M.listing_id.nunique():,} "
          f"period={M.date.min():%Y-%m}..{M.date.max():%Y-%m}")
    print("duplicate listing-months:", M.duplicated(["listing_id", "date"]).sum())
    dim = M.date.dt.days_in_month
    print("vacant+reserved == days in month:", ((M.vacant_days + M.reserved_days) == dim).mean())
    ids_l, ids_m = set(L.listing_id), set(M.listing_id)
    print("ids only in listings:", len(ids_l - ids_m), "| only in monthly:", len(ids_m - ids_l))

    # --- entry / exit ------------------------------------------------------
    per = M.groupby("listing_id").agg(first=("date", "min"), last=("date", "max"), n=("date", "size"))
    per["span"] = (per["last"].dt.year - per["first"].dt.year) * 12 + per["last"].dt.month - per["first"].dt.month + 1
    print("listings with internal gaps:", (per.span > per.n).sum())
    print("missing listing-months within observed spans:", (per.span - per.n).sum())
    coh = (per.assign(first=per["first"].dt.to_period("M"), last=per["last"].dt.to_period("M"))
           .groupby(["first", "last"]).agg(listings=("n", "size"),
                                            min_id=("n", lambda s: per.loc[s.index].index.min()),
                                            max_id=("n", lambda s: per.loc[s.index].index.max())))
    coh.to_csv(out / "tables/listing_entry_cohorts.csv")
    print(coh)

    # --- occupancy diagnostics -------------------------------------------
    d = monthly_diagnostics(M)
    d.to_csv(out / "tables/monthly_diagnostics.csv")
    plot_diagnostics(d, out / "figures/monthly_diagnostics.png")

    t = M.groupby("months_since_entry").agg(
        listing_months=("occupancy", "size"),
        mean_occupancy=("occupancy", "mean"),
        share_occ_100=("occupancy", lambda s: (s == 1).mean()),
    )
    t.to_csv(out / "tables/occ_by_months_since_entry.csv")
    plot_since_entry(t[t.index <= 36], out / "figures/occ_by_months_since_entry.png")

    w = M.groupby("in_entry_window").occupancy.agg(
        listing_months="size", mean="mean",
        share_100=lambda s: (s == 1).mean(), share_0=lambda s: (s == 0).mean())
    print("\nOccupancy inside vs outside entry window:\n", w.round(3))

    always_full = M.groupby("listing_id").occupancy.apply(lambda s: (s == 1).all()).sum()
    print("listings at 100% in every month they appear:", always_full)

    ov = M[M.date >= VISIT_DATA_START]
    print(f"\nOverlap with visit data (2017+): {ov.date.nunique()} months, "
          f"{len(ov):,} of {len(M):,} listing-months ({len(ov)/len(M):.0%})")


if __name__ == "__main__":
    main()
