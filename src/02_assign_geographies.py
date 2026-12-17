"""Step 3: assign each listing to 2020 census geographies and measure
how sensitive that assignment is to Airbnb's location jitter (<=150 m).

Usage:
    python src/02_assign_geographies.py --listings data/raw/listings_sample_1000.csv

Design choices (see docs/decisions.md):
  * State is taken from the COORDINATES, not the `state` text column (the text
    column contains e.g. Connecticut "planning regions", which are not states).
  * Block group (BG) is the base join. Tract (11 digits) and county (5 digits)
    are prefixes of the 12-digit BG GEOID, so they are consistent by
    construction. ZCTAs do not nest in counties/tracts, so they get their own join.
  * Points outside every polygon (in water, offshore) are snapped to the nearest
    polygon and flagged.
  * Jitter sensitivity, two ways:
      1. distance (m) from each listing to the edge of its BG / tract / county / ZCTA
      2. Monte Carlo: displace each point N times uniformly inside a 150 m disk
         and record the share of draws that land in a different unit
         ("p_switch"). This is a sensitivity estimate under an assumed uniform-disk displacement,
         not an observed error rate.
  * Distances use EPSG:5070 (CONUS Albers, meters); AK/HI/PR use their own
    equal-area/UTM CRSs so meters are meters.

Scales to the full dataset: boundary files are downloaded once per state and
cached in data/external; all joins are vectorised per state.
"""
import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pygris

YEAR = 2020
JITTER_M = 150
EXT = Path("data/external")
# meters-based CRS by state FIPS (default CONUS Albers)
CRS_BY_STATE = {"02": 3338, "15": "ESRI:102007", "72": 32161}
DEFAULT_CRS = 5070


def cached(name, fn):
    """Download a TIGER layer once and keep it as GeoParquet."""
    path = EXT / f"{name}.parquet"
    if path.exists():
        return gpd.read_parquet(path)
    gdf = fn()
    EXT.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(path)
    return gdf


def assign(points, polys, id_col):
    """Point-in-polygon join; nearest polygon for misses. Returns id + flag."""
    j = gpd.sjoin(points, polys[[id_col, "geometry"]], how="left", predicate="within")
    j = j[~j.index.duplicated(keep="first")]
    miss = j[id_col].isna()
    if miss.any():
        p = points.loc[miss].to_crs(DEFAULT_CRS)
        cand = polys[[id_col, "geometry"]].cx[p.to_crs(4326).total_bounds[0] - 1:p.to_crs(4326).total_bounds[2] + 1,
                                              p.to_crs(4326).total_bounds[1] - 1:p.to_crs(4326).total_bounds[3] + 1]
        near = gpd.sjoin_nearest(p, cand.to_crs(DEFAULT_CRS), how="left")
        near = near[~near.index.duplicated(keep="first")]
        j.loc[miss, id_col] = near[id_col]
    return j[id_col], miss


def dist_to_edge(points_m, polys_m, ids, id_col):
    """Distance (m) from each point to the boundary of the polygon it was assigned."""
    b = polys_m.set_index(id_col).geometry.boundary
    edge = b.reindex(ids.values).values
    return points_m.geometry.distance(gpd.GeoSeries(edge, index=points_m.index, crs=points_m.crs))


def monte_carlo_switch(points_m, polys_m, ids, id_col, n_draws, rng):
    """Share of jittered draws that fall in a different polygon than `ids`."""
    n = len(points_m)
    x = np.repeat(points_m.geometry.x.values, n_draws)
    y = np.repeat(points_m.geometry.y.values, n_draws)
    r = JITTER_M * np.sqrt(rng.random(n * n_draws))  # uniform in disk
    t = 2 * np.pi * rng.random(n * n_draws)
    pts = gpd.GeoDataFrame(
        {"row": np.repeat(np.arange(n), n_draws)},
        geometry=gpd.points_from_xy(x + r * np.cos(t), y + r * np.sin(t)),
        crs=points_m.crs,
    )
    j = gpd.sjoin(pts, polys_m[[id_col, "geometry"]], how="left", predicate="within")
    j = j[~j.index.duplicated(keep="first")]
    same = j[id_col].values == np.repeat(ids.values, n_draws)
    return 1 - pd.Series(same).groupby(pts["row"].values).mean().values


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--listings", default="data/raw/listings_sample_1000.csv")
    ap.add_argument("--out", default="data/interim/listing_geographies.parquet")
    ap.add_argument("--draws", type=int, default=200, help="Monte Carlo draws per listing")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    if a.draws < 1:
        ap.error("--draws must be positive")
    rng = np.random.default_rng(a.seed)

    columns = ["listing_id", "latitude", "longitude", "room_type",
               "exact_location", "state", "city"]
    if a.listings.endswith(".parquet"):
        L = pd.read_parquet(a.listings, columns=columns)
    else:
        L = pd.read_csv(a.listings, usecols=columns, dtype={"listing_id": "int64"})
    if L.listing_id.duplicated().any():
        raise ValueError("The listings file must have one row per listing_id.")
    if L[["latitude", "longitude"]].isna().any().any():
        raise ValueError("Check missing coordinates before assigning geographies.")
    pts = gpd.GeoDataFrame(L, geometry=gpd.points_from_xy(L.longitude, L.latitude), crs=4326)

    # 1) state from coordinates
    states = cached(f"states_{YEAR}", lambda: pygris.states(cb=True, year=YEAR).to_crs(4326))
    st, st_miss = assign(pts, states.rename(columns={"STATEFP": "statefp"}), "statefp")
    pts["statefp"] = st.values
    print("states found:", pts.statefp.nunique(), "| points snapped to nearest state:", int(st_miss.sum()))

    # 2) ZCTA (national file, its own join)
    zcta = cached(f"zcta_{YEAR}", lambda: pygris.zctas(year=YEAR).to_crs(4326))
    zcol = "ZCTA5CE20" if "ZCTA5CE20" in zcta.columns else "ZCTA5CE10"
    zcta = zcta.rename(columns={zcol: "zcta"})

    out = []
    for fips, grp in pts.groupby("statefp"):
        bg = cached(f"bg_{YEAR}_{fips}",
                    lambda: pygris.block_groups(state=fips, year=YEAR).to_crs(4326))
        bg = bg.rename(columns={"GEOID": "bg"})[["bg", "geometry"]]
        g = grp.copy()
        g["bg"], g["bg_snapped"] = assign(g, bg, "bg")
        g["tract"] = g.bg.str[:11]
        g["county"] = g.bg.str[:5]
        z_ids, z_miss = assign(g, zcta, "zcta")
        g["zcta"], g["zcta_snapped"] = z_ids, z_miss

        crs = CRS_BY_STATE.get(fips, DEFAULT_CRS)
        gm = g.to_crs(crs)
        bgm = bg.to_crs(crs)
        bgm["tract"], bgm["county"] = bgm.bg.str[:11], bgm.bg.str[:5]
        tractm = bgm.dissolve("tract").reset_index()[["tract", "geometry"]]
        countym = bgm.dissolve("county").reset_index()[["county", "geometry"]]
        zm = zcta[zcta.intersects(g.union_all().buffer(0.5))].to_crs(crs)

        for unit, polys in [("bg", bgm), ("tract", tractm), ("county", countym), ("zcta", zm)]:
            g[f"d_edge_{unit}_m"] = dist_to_edge(gm, polys, g[unit], unit).values
            # Limit the number of simulated points held in memory at once.
            probabilities = []
            for start in range(0, len(gm), 5000):
                stop = start + 5000
                probabilities.extend(monte_carlo_switch(
                    gm.iloc[start:stop], polys, g[unit].iloc[start:stop],
                    unit, a.draws, rng
                ))
            g[f"p_switch_{unit}"] = probabilities
        out.append(g)
        print(f"state {fips}: {len(g)} listings")

    res = pd.concat(out)
    res = pd.DataFrame(res.drop(columns="geometry"))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    res.to_parquet(a.out, index=False)
    print("saved", a.out, res.shape)


if __name__ == "__main__":
    main()
