# Airbnb supply and the geography of travel

This is the first stage of a research project on whether Airbnb has spread travel into more places in the United States. The code puts AirROI listings and monthly activity on a common geographic and monthly scale, so that visitor and spending data can be joined later.

## Start here

The scripts are numbered in the order I would work through them. Start in the project folder. On macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Place the original files in `data/raw/`. They are not included because they were shared for this research project.

```text
data/raw/listings_sample_1000.csv
data/raw/monthly_rates_1000.csv
```

Run one script at a time:

```bash
python src/01_explore_airroi.py
python src/02_assign_geographies.py
python src/03_build_panel.py
python src/04_figures.py
```

Step 02 downloads the 2020 Census boundaries on the first run, so it may take a while. It saves the listings' geographic assignments in `data/interim/`. The files in `data/processed/` are the earlier sample outputs. To check the saved CSVs against the original monthly file, run:

```bash
python src/06_check_sample.py
```

The optional Inside Airbnb step needs a folder for each area, containing its summary listings and reviews CSV. Use the same-year snapshot dates where possible.

```text
data/raw/insideairbnb/nyc/listings.csv
data/raw/insideairbnb/nyc/reviews.csv
data/raw/insideairbnb/hawaii/listings.csv
data/raw/insideairbnb/hawaii/reviews.csv
```

```bash
python src/05_validate_insideairbnb.py
```

The ID-date crosswalk made from these reviews is included in the sample package. It is an experimental filter, not a verified creation date. To compare against the unfiltered data, write to a separate folder:

```bash
python src/03_build_panel.py --keep-pre-creation --outdir data/unfiltered
```

For the room-type breakdown including hotel rooms and shared rooms separately, use:

```bash
python src/03_build_panel.py --detailed-room-types --outdir data/detailed
```

The saved sample panels group these two small categories under `other`. With the optional detail flag, `other` remains a subtotal; do not add it to hotel/shared/unknown counts.

## Using the full dataset

The script arguments accept CSV or Parquet for listings and monthly activity, for example:

```bash
python src/01_explore_airroi.py --listings data/raw/listings.parquet --monthly data/raw/monthly_rates.parquet
python src/02_assign_geographies.py --listings data/raw/listings.parquet
python src/03_build_panel.py --monthly data/raw/monthly_rates.parquet --keep-pre-creation --no-csv
```

The geography step works by state and keeps the boundary cache. Simulation is batched to limit memory. DuckDB handles the panel aggregation, and Parquet is preferable for large outputs. Check the full file's schema, geographic coverage and RAM requirements before running; the full file has not been tested here. The exploration and figure scripts still load selected data into memory. The sample uses the observed-area universe. The `--universe all` option relies on the downloaded BG layers and national ZCTA layer; it is not a guarantee of a complete national panel.

## What is in the panel?

Each row is one 2020 block group or ZCTA and one calendar month. Read geographic codes as strings to preserve leading zeroes. The BG table also has tract and county code prefixes.

| Variable prefix | Meaning |
|---|---|
| listed | Listing has an observed AirROI row in that month |
| booked | AirROI reports at least one reserved night |
| active | Observed listing with a reported reservation in this or the previous 11 calendar months |
| reserved_nights, revenue | Sum of AirROI's estimated nights and revenue |
| reserved_nights_clean, revenue_clean | Same sums, excluding the entry window |
| share_entry_window | Proportion of that cell's observed listings inside their initial tracking window |

Activity measures are repeated by room type and for all listings. The saved panel has 797 block groups and 688 ZCTAs, each with 96 months. Missing geographic cells are filled with zero for count and sum columns; zero means no retained sample observations, not necessarily no real listings.

## Notes

- `docs/airbnb_progress_report.docx`: short report for discussion.
- `docs/inside_airbnb_request.md`: source notes and proposed archive request.
- `docs/data_dictionary.md`: column families and data-quality notes.
- `output/`: sample diagnostics, supply plots and check results.

Please keep the repository private and confirm the data-sharing terms before distributing any raw files or listing-level crosswalks. No archive request has been submitted.
