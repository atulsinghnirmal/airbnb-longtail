"""Step 3-4 figures and summary tables.

Usage: python src/04_figures.py
Reads data/interim/listing_geographies.parquet and data/processed/panel_*_month.parquet.
"""
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BLUE, ORANGE, AQUA, YELLOW = "#2a78d6", "#eb6834", "#1baf7a", "#eda100"
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e6e5e1"
FIG, TAB = Path("output/figures"), Path("output/tables")
UNITS = ["bg", "tract", "zcta", "county"]
LABEL = {"bg": "Block group", "tract": "Tract", "zcta": "ZCTA", "county": "County"}


def style(ax, title):
    ax.set_title(title, loc="left", fontsize=10, color=INK)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(INK2)
    ax.tick_params(colors=INK2, labelsize=8)


def jitter_summary(G):
    rows = []
    for u in UNITS:
        d, p = G[f"d_edge_{u}_m"], G[f"p_switch_{u}"]
        rows.append({
            "unit": LABEL[u],
            "distinct_units": G[u].nunique(),
            "median_dist_to_edge_m": d.median(),
            "share_within_150m": (d <= 150).mean(),
            "share_within_150m_exact_loc_true": (d[G.exact_location == True] <= 150).mean(),
            "mean_p_switch": p.mean(),
            "share_p_switch_gt_25pct": (p > 0.25).mean(),
            "expected_misassigned_listings": p.sum(),
        })
    t = pd.DataFrame(rows)
    t.to_csv(TAB / "jitter_sensitivity.csv", index=False)
    print(t.round(3).to_string(index=False))
    return t


def plot_jitter(G):
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
    bins = np.arange(0, 1951, 50)
    colors = dict(zip(UNITS, [BLUE, ORANGE, AQUA, YELLOW]))
    for u in UNITS:
        d = G[f"d_edge_{u}_m"]
        cdf = [(d <= b).mean() for b in bins]
        axes[0].plot(bins, cdf, color=colors[u], lw=2, label=LABEL[u])
    axes[0].axvline(150, color=INK2, ls=":", lw=1)
    axes[0].text(155, 0.02, "150 m jitter", fontsize=7, color=INK2)
    style(axes[0], "Share of listings within x meters of their unit's edge")
    axes[0].set_xlabel("Distance to boundary (m)", fontsize=8, color=INK2)
    axes[0].legend(frameon=False, fontsize=8)
    axes[0].set_ylim(0, 1)

    means = [G[f"p_switch_{u}"].mean() for u in UNITS]
    axes[1].bar([LABEL[u] for u in UNITS], means, color=[colors[u] for u in UNITS], width=0.55)
    for i, v in enumerate(means):
        axes[1].text(i, v + 0.005, f"{v:.1%}", ha="center", fontsize=8, color=INK)
    style(axes[1], "Share of simulated points changing unit\n(Monte Carlo, 150 m uniform jitter)")
    fig.tight_layout()
    fig.savefig(FIG / "jitter_sensitivity.png", dpi=160)
    plt.close(fig)


def plot_supply(P, G):
    m = P.groupby("month")[[c for c in P.columns if c.startswith(("active_", "listed_", "booked_"))]].sum()
    fig, axes = plt.subplots(1, 3, figsize=(14, 3.8))
    ax = axes[0]
    ax.plot(m.index, m.listed_all, color=INK2, lw=1.5, ls="--", label="Listed (observed)")
    ax.plot(m.index, m.active_all, color=BLUE, lw=2, label="Active (booked in last 12 mo)")
    ax.plot(m.index, m.booked_all, color=ORANGE, lw=2, label="Reserved nights > 0")
    style(ax, "Airbnb supply under three definitions")
    ax.legend(frameon=False, fontsize=7)

    ax = axes[1]
    ax.stackplot(m.index, m.active_entire_home, m.active_private_room, m.active_other,
                 colors=[BLUE, ORANGE, AQUA], labels=["Entire home", "Private room", "Other"])
    style(ax, "Active listings by room type")
    ax.legend(frameon=False, fontsize=7, loc="upper left")

    # spread of supply: number of distinct places with >=1 active listing
    ax = axes[2]
    for unit, col, c in [("bg", "bg", BLUE), ("zcta", "zcta", AQUA)]:
        n = P[P.active_all > 0].groupby("month")[col].nunique() if unit == "bg" else None
        if n is not None:
            ax.plot(n.index, n.values, color=c, lw=2, label="Block groups")
    Z = pd.read_parquet("data/processed/panel_zcta_month.parquet")
    nz = Z[Z.active_all > 0].groupby("month").zcta.nunique()
    ax.plot(nz.index, nz.values, color=AQUA, lw=2, label="ZCTAs")
    style(ax, "Distinct places with >= 1 active listing")
    ax.legend(frameon=False, fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG / "supply_over_time.png", dpi=160)
    plt.close(fig)
    m.to_csv(TAB / "supply_by_month.csv")


def plot_map(G):
    states = gpd.read_parquet("data/external/states_2020.parquet")
    lower48 = states[~states.STATEFP.isin(["02", "15", "72", "60", "66", "69", "78"])].to_crs(5070)
    pts = gpd.GeoDataFrame(G, geometry=gpd.points_from_xy(G.longitude, G.latitude), crs=4326).to_crs(5070)
    pts = pts[pts.within(lower48.union_all().buffer(20000))]
    M = pd.read_csv("data/raw/monthly_rates_1000.csv", usecols=["listing_id", "date"])
    first = M.groupby("listing_id").date.min().str[:4].astype(int)
    pts["first_year"] = pts.listing_id.map(first)
    fig, ax = plt.subplots(figsize=(10, 6))
    lower48.plot(ax=ax, color="#f3f2ee", edgecolor="#c9c7c0", lw=0.4)
    groups = [("2012-2015", pts.first_year <= 2015, BLUE), ("2016-2018", pts.first_year.between(2016, 2018), ORANGE),
              ("2019", pts.first_year == 2019, AQUA)]
    for lab, mask, c in groups:
        pts[mask].plot(ax=ax, color=c, markersize=9, alpha=0.85, label=f"First tracked {lab}",
                       edgecolor="white", linewidth=0.3)
    ax.set_axis_off()
    ax.legend(frameon=False, fontsize=8, loc="lower left")
    ax.set_title("Sample listings (lower 48) by year AirROI starts tracking them", loc="left", fontsize=11, color=INK)
    fig.tight_layout()
    fig.savefig(FIG / "map_listings_by_cohort.png", dpi=160)
    plt.close(fig)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    TAB.mkdir(parents=True, exist_ok=True)
    G = pd.read_parquet("data/interim/listing_geographies.parquet")
    P = pd.read_parquet("data/processed/panel_bg_month.parquet")
    jitter_summary(G)
    plot_jitter(G)
    plot_supply(P, G)
    if Path("data/external/states_2020.parquet").exists() and Path("data/raw/monthly_rates_1000.csv").exists():
        plot_map(G)
    else:
        print("Skipping map: missing state cache or sample monthly file.")
    print("figures saved to", FIG)


if __name__ == "__main__":
    main()
