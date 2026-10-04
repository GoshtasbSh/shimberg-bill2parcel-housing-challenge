# Data layers

This page explains each data layer Bill2Parcel reads: what it is, where it comes from, its license, how to fetch and refresh it, and its known limits.
Session 02 made it. Every figure here was read from the source or from the sample run on the date given; the manifest in `layers/<id>/manifest.yaml` is the record of each layer.

## Where the data lives

- `B2P_DATA_DIR` names the data folder. Unset, it is `data/` in the repo, which git ignores. The shared folder on the project machine is `~/code/b2p-data`.
- Each layer writes into `<data dir>/<layer id>/`. County layers write one file per county, `co_no=NN/part.parquet`, where NN is the Florida Department of Revenue (DOR) county number, 11 (Alachua) to 77 (Washington). Statewide layers write `<layer id>.parquet`.
- `<data dir>/incoming/nal-dor/` is the drop folder for NAL roll files placed by hand.
- `<data dir>/tmp/` holds partial downloads and fetches in progress; a fetch swaps its output in only when it fully succeeded, so a failed fetch leaves the old data and manifest as they were.
- `<data dir>/b2p.duckdb` is the store: one view per fetched layer (`counties`, `places`, `parcel_polygons`, `parcel_attributes`, `parcel_place`) and the `parcels` view. The views name absolute Parquet paths, so run `b2p data build-store` again after moving the data folder.
- `<data dir>/store/parcel_place/co_no=NN/part.parquet` is the parcel to municipality lookup the store builds from parcel points and place boundaries.

## Commands

- `make fetch-sample` runs `b2p data fetch --all --counties 11`: every layer, with the county layers limited to Alachua. The Census layers are statewide whatever the county list.
- `make fetch` runs `b2p data fetch --all`: every layer for all 67 counties.
- `b2p data fetch <id> [--counties 11,1]` fetches one layer; with a county list, partitions of other counties already present are kept.
- `b2p data status` prints each layer with its status, snapshot date, rows, coverage and the steps that use it.
- `b2p data build-store` rebuilds the store and prints the join report; a fetch that succeeded runs it too.
- `b2p data validate` checks every manifest; `b2p data add --from form.yaml` and `b2p data remove <id>` add and remove layers.

A layer is `connected` when it is statewide or holds all 67 county partitions, `partial` when some counties are missing, `stale` before its first fetch and `proposed` while it has no source.

## Storage

- Raw downloads (zips) are deleted after conversion to Parquet. The parcel File Geodatabase is read in place and never copied.
- Session 02 fetched real data for Alachua only (DOR county 11, FIPS 12001). No statewide parcel or NAL fetch was run, to keep disk use small.
- After the Alachua sample run and the parcels-fgio re-fetch with the merge rule (2025 polygons / 2026 preliminary roll, Alachua sample) the data folder used 29 MB (`du -sh`): parcels-fgio 17 MB, places-census 6.6 MB, counties-census 3.1 MB, nal-dor 2.1 MB, the parcel to place lookup 460 KB and `b2p.duckdb` 268 KB.

## counties-census

Florida county boundaries from the Census Bureau TIGER/Line 2025 county file.

- Source: https://www2.census.gov/geo/tiger/TIGER2025/COUNTY/tl_2025_us_county.zip (83,989,800 bytes, Last-Modified 2025-09-23, checked 2026-10-03).
- License: public domain (US government work)
- Fetch: `b2p data fetch counties-census`. The zip covers the whole United States; only Florida rows (STATEFP 12) are kept, and the fetch refuses any count but 67.
- Refresh: yearly, when the Census Bureau publishes a new TIGER/Line vintage
- Output: `counties-census.parquet` with `county_fips` (text, for example `12001`), `name` and `geometry` (WKB, EPSG:4269, NAD83 geographic degrees).
- Known limits: areas need a projected CRS; the snapshot date is the server Last-Modified date of the zip, not the date of the fetch. Set `B2P_CENSUS_BASE_URL` only to point a test at a local server.

## places-census

Florida municipal boundaries (incorporated places) from the Census Bureau TIGER/Line 2025 place file.

- Source: https://www2.census.gov/geo/tiger/TIGER2025/PLACE/tl_2025_12_place.zip (7,068,141 bytes, Last-Modified 2025-09-22, checked 2026-10-03).
- License: public domain (US government work)
- Fetch: `b2p data fetch places-census`.
- Refresh: yearly, when the Census Bureau publishes a new TIGER/Line vintage
- Output: `places-census.parquet` with `place_geoid` (7 characters), `name` and `geometry` (WKB, EPSG:4269).
- Known limits: only incorporated municipalities are kept, by the rule CLASSFP starts with C and is not C9 (Census class codes, https://www.census.gov/library/reference/code-lists/class-codes.html, read 2026-10-03): census designated places (U codes) and military areas (M2) are dropped, C8 (balance of a consolidated city) is kept. A parcel whose point lies outside every municipality gets an empty place code (unincorporated).

## parcels-fgio

Parcel polygons from the Florida Geographic Information Office (FGIO) statewide parcels, read from a File Geodatabase downloaded by hand.

- Source: https://geodata.floridagio.gov/datasets/FGIO::florida-statewide-parcels/about
- License: public record (public records disclaimer; the data is owned and maintained by each Florida county property appraiser)
- Fetch: download the statewide parcels as a File Geodatabase from the source page, unzip it outside the repo (for example to `~/Desktop/Parcels.gdb`), set `B2P_FGIO_GDB` to the `.gdb` folder, then run `b2p data fetch parcels-fgio`. Set `B2P_FGIO_LAYER` when the layer is not named `CADASTRAL_DOR`. Without `B2P_FGIO_GDB` the fetch prints these steps and the layer stays without data.
- Refresh: yearly, when FGIO publishes a new statewide cadastral File Geodatabase
- Output: `co_no=NN/part.parquet`, one row per parcel id, with `co_no`, `parcel_id` (text, verbatim), `lot_area_m2`, `lon`, `lat`, `polygon_rows` and `geometry` (WKB 2D in the native projection).
- Merge rule: the source stores some parcels as several polygon rows with the same `PARCEL_ID` (pieces with different shapes, sometimes stacked copies). The fetch groups rows by `CO_NO` and `PARCEL_ID`: the stored geometry is the union of the pieces (repaired with GEOS make_valid first), `lot_area_m2` is the area of that union so a stacked copy is not counted twice, `lon` and `lat` come from the union, and `polygon_rows` says how many source rows were merged (1 when nothing was merged). A one-row parcel keeps its source shape; a row without a parcel id is never merged.
- Known limits: the native projection is EPSG:6439 (NAD83(2011) / Florida GDL Albers, metres) and `lot_area_m2` is computed in it, in square metres; the store's `lot_sqft` converts with the international foot (0.3048 m). `lon` and `lat` are the centroid (or a point inside the parcel when the centroid falls outside it) reprojected to EPSG:4269; without the NADCON5 grid PROJ uses a null shift between NAD83(2011) and NAD83 (stated accuracy 1 m). Each county read scans the whole layer, because the File Geodatabase has no index on CO_NO. In the 2025 File Geodatabase 7,906 Alachua parcel ids repeat across 17,515 polygon rows (at most 51 rows for one id); the merge rule turns them into one parcel each. The FGIO FeatureServer layer `CADASTRAL_DOR` held 10,950,718 features, 118,535 of them in Alachua, when opened on 2026-10-03; the 2025 File Geodatabase is a different vintage and its counts differ (see the sample run below). The snapshot date is the modification date of the `.gdb` folder.

## nal-dor

Parcel attributes (use code, just value, land value, living area, year built, homestead) from the Florida DOR Name-Address-Legal (NAL) tax roll files.

- Source: https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Tax%20Roll%20Data%20Files/NAL
- License: public record (Florida Department of Revenue property tax roll data portal)
- Fetch: `b2p data fetch nal-dor` lists the NAL folders through the portal's SharePoint REST interface, takes the latest year, and for each county downloads the Final roll zip (folder `2026F`) when there is one, else the Preliminary roll zip (`2026P`).
- Refresh: yearly roll; the Final folder (for example 2026F) is preferred, else the Preliminary folder (2026P)
- Manual path: when the listing fails or a county has no file, the fetch reads a CSV or zip placed in `<data dir>/incoming/nal-dor/` (matched by the CO_NO of its first row). If none is there it prints the steps: open the NAL folder above, download the county zip from the latest year folder (Final, else Preliminary), put the zip or its CSV in `incoming/nal-dor/`, and run the fetch again. Counties still missing leave the layer `partial`.
- Output: `co_no=NN/part.parquet` with `co_no`, `parcel_id`, `asmnt_yr`, `roll` (`final` or `preliminary`), `dor_uc`, `jv`, `lnd_val`, `lnd_sqfoot`, `tot_lvg_area`, `act_yr_blt`, `eff_yr_blt`, `no_res_unts`, `no_buldng`, `homestead`, `tax_auth_cd`, `state_par_id`, `phy_addr1`, `phy_city`, `phy_zipcd`. `PARCEL_ID` and `DOR_UC` stay text so leading zeros survive the join.
- Privacy: owner and fiduciary name and address columns (`OWN_*`, `FIDU_*`) are never read out of the zip or written; the physical address is kept.
- Homestead: true when `EXMPT_01` is above 0. The DOR 2026 NAL, SDF, NAP Users Guide (NAL Exemptions table, opened 2026-10-03) defines `EXMPT_01` as the homestead exemption, the first $25,000, s. 196.031(1)(a).
- Known limits, as listed on 2026-10-03: the NAL folder held `2026F` (8 files) and `2026P` (59 files), one zip per county for all 67. Three file names do not match their county number and are handled by name: Seminole (county 69) is named `Seminole 58 Preliminary NAL 2026.zip` (58 is Orange, whose own file is `Orange 58 Final NAL 2026.zip`); St. Lucie (66) is spelled `Saint Licie 66 Final NAL 2026.zip`; Broward (16) is `Broward Preliminary NAL 2026.zip` with no number. Every file's CO_NO column must equal the county it was taken for. The Alachua file is `Alachua 11 Preliminary NAL 2026.zip` (8,621,291 bytes, TimeLastModified 2026-07-27), one CSV with 165 columns and 109,378 data rows. The snapshot date is the newest TimeLastModified among the files used.

## property-insurance

Property insurance cost, a proposed input to the pro forma step. It has no source yet, so it is not fetched and not active.

- License: not chosen
- Refresh: not set
- Known limits: no statewide parcel-level insurance source is chosen yet.

## Sample run

Run on 2026-10-03 on the project machine with `B2P_DATA_DIR=~/code/b2p-data` and `B2P_FGIO_GDB=~/Desktop/Parcels.gdb` (the 2025 File Geodatabase, layer `CADASTRAL_DOR`):

```
B2P_DATA_DIR=~/code/b2p-data B2P_FGIO_GDB=~/Desktop/Parcels.gdb make fetch-sample
```

`make fetch-sample` exited 0 in 131.20 s wall time (`/usr/bin/time -p`), including the store build. After the merge rule was added, `b2p data fetch parcels-fgio --counties 11` was run again on 2026-10-03 and exited 0 in 91.15 s wall time, including the store build. The figures below are from that re-run (2025 polygons / 2026 preliminary roll, Alachua sample). `b2p data status` afterwards:

```
id                  status     snapshot    rows     coverage               used by
counties-census     connected  2025-09-23  67       statewide              map, scope, eligibility
places-census       connected  2025-09-22  411      statewide              scope, eligibility
parcels-fgio        partial    2025-12-30  107,934  1 of 67 counties (11)  map, scope, eligibility, envelope
nal-dor             partial    2026-07-27  109,378  1 of 67 counties (11)  eligibility, pro_forma
property-insurance  proposed   -           -        none                   pro_forma
```

Join report printed by the store build (counts of rows; one polygon row per parcel id after the merge):

```
polygons: 107,934
attributes: 109,378
joined: 107,789
polygons_without_attributes: 145
attributes_without_polygon: 1,589
outside_any_place: 50,224
```

- The `parcels` view has 107,934 rows, one per parcel id, made from 117,543 polygon rows; 7,906 parcels were merged from 17,515 rows (at most 51 rows for one parcel) and 100,028 came from a single row.
- `lot_area_m2` over the 107,934 parcels: median 1,580.8, minimum 1.04, maximum 8,896,587.2 square metres; no parcel lacks an area.
- All Alachua NAL rows came from the 2026 Preliminary roll (`2026P`); Alachua had no `2026F` file on 2026-10-03.
- 57,710 parcels lie in one of 9 municipalities (Gainesville 39,021, Alachua 6,240, Newberry 4,916, High Springs 4,147, Hawthorne 1,224, Archer 783, Waldo 646, Micanopy 470, La Crosse 263); 50,224 are outside every municipality.
- The 67 county names in the TIGER/Line 2025 file match the DOR county number to FIPS rule used by the store (`b2p.store.COUNTY_FIPS`: FIPS = 12000 + 2 * (co_no - 10) - 1, except Miami-Dade, county 23, which is 12086).
- The zips were deleted after conversion; `tmp/` was empty after the run.
