# Status (December 17, 2026)

The sample diagnostics and the saved CSV panel checks were rerun against the supplied AirROI sample. The two panels agree with the source rows retained by the ID-date filter: 20,933 rows, 255,483 reserved nights, and revenue of 48,294,586 in the sample's currency.

The NYC and Hawaii review comparison was also rerun: 14 matching IDs, correlations of 0.619 and 0.068 outside and inside the entry window. The ID-date crosswalk reproduced exactly. The supplied geographic crosswalk and Parquet outputs are earlier results. The 2020 TIGER downloads, national Monte Carlo simulation and Parquet aggregation have not been rerun in this environment. The code was checked for Python syntax. The full dataset has not been tested.

The sample files treat hotel and shared rooms together as other. The optional detailed-room-types flag is for a subsequent rerun. The ID-date rule and 150 m jitter model are assumptions, not known ground truth. The activity rule counts only observed rows; missing months are not filled at the listing level. The visitor and spending analysis has not started.
