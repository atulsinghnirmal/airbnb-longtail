# Sample data dictionary

## listings_sample_1000.csv (1,000 rows, 74 columns)

One listing per row. The listing snapshot date is not supplied as a separate observation date.

- `listing_id`, `host_id`, `cohost_ids`: identifiers.
- `latitude`, `longitude`, `country`, `state`, `city`, `exact_location`: location and reported precision. The exact meaning of exact_location needs provider confirmation.
- `listing_name`, `listing_type`, `room_type`, `description`, `amenities`, photo fields: property information.
- `guests`, `bedrooms`, `beds`, `baths`: capacity.
- Rating fields, `num_reviews`, badges, host and management fields: reputation and host characteristics.
- Booking rules, stay limits, cancellation, registration, fees, check-in/out: listing policies.
- `ttm_*`: trailing 12-month measures. `l90d_*`: preceding 90-day measures. These are snapshot summaries, not a historical series. Revenue, price, occupancy, days, revenue per available day, stay length and minimum nights are among the metrics.
- `currency` and fields ending in `_native`: currency and local-currency measures. Confirm currency definitions before pooling non-USD properties.

Most key fields are complete. exact_location is missing in 515 rows. There are 392 rows missing the trailing-period metrics. Room types: 818 entire home, 165 private room, 13 hotel room, 4 shared room.

## monthly_rates_1000.csv (31,532 rows, 14 columns)

One listing and one calendar month, January 2012–December 2019.

| Column | Meaning |
|---|---|
| listing_id | Link to listings |
| date | Month, represented by its first day |
| vacant_days | Days reported vacant |
| reserved_days | Estimated reservation days |
| occupancy | Reserved days divided by days in the month (fraction) |
| revenue | Estimated revenue |
| rate_avg | Average daily rate |
| booked_rate_avg | Average rate for reserved days; missing for the 13,119 rows with no reserved days |
| booking_lead_time_avg | Average lead time (all missing) |
| length_of_stay_avg | Average stay length (all missing) |
| min_nights_avg | Average minimum stay (all missing) |
| native_booked_rate_avg | Booked rate in native currency |
| native_rate_avg | Rate in native currency |
| native_revenue | Revenue in native currency |

The sample has identical listing IDs across files, no duplicate listing-months, and vacant plus reserved days equals calendar days for every row. There are no separately reported blocked days. The full file may have different properties.
