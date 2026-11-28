<!-- Generated from data.lock and layers/*/manifest.yaml by tools/data_provenance.py (Session V34, TL-5); run make docs, do not edit. -->

# Data Provenance

This file lists every dataset Bill2Parcel uses, in the challenge template's format. The code licence (Apache-2.0) does not relicense data: each dataset keeps its own terms. Raw and large data are never committed; `b2p data fetch` downloads each layer from its own URL (`make fetch-sample` for Alachua) and `docs/data.md` describes every layer. The licence text of every source is quoted verbatim in `NOTICE`.

# Dataset Inventory

One row per current data.lock source (the latest row per source and county). Version is the publisher's last edit date recorded at fetch (NOT FOUND where the source gives none); access date is the fetch date (UTC). Release says whether `make release` ships it (06-DESIGN D-4.9).

| Source id | Dataset | Source | Version / vintage | Access date | Licence class | Category | Counties | Release |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `bebr-projections` | BEBR county population projections 2030-2050 and demand ceiling | https://bebr.ufl.edu/wp-content/uploads/2026/02/projections_2026.xlsx | 2026-02-03 | 2026-11-22 | fetch-only | third-party | statewide | withheld: fetch-only |
| `census-seq-vintages` | ACS 5-year B25031 and B25111 Alachua lines 2018 to 2020 from the sequence-based summary files (backtest origins 2020 to 2022) | https://www2.census.gov/programs-surveys/acs/summary_file | 2022-03-17 | 2026-11-22 | permissive | public | 12001 | ships (release asset) |
| `census-seq-vintages-acs5-b25031-2018` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2018/data/5_year_seq_by_state/Florida/All_Geographies_Not_Tracts_Block_Groups/20185fl0113000.zip | 2019-11-27 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-seq-vintages-acs5-b25031-2019` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2019/data/5_year_seq_by_state/Florida/All_Geographies_Not_Tracts_Block_Groups/20195fl0112000.zip | 2020-11-03 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-seq-vintages-acs5-b25031-2020` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2020/data/5_year_seq_by_state/Florida/All_Geographies_Not_Tracts_Block_Groups/20205fl0118000.zip | 2022-03-17 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-seq-vintages-acs5-b25111-2018` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2018/data/5_year_seq_by_state/Florida/All_Geographies_Not_Tracts_Block_Groups/20185fl0118000.zip | 2019-11-27 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-seq-vintages-acs5-b25111-2019` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2019/data/5_year_seq_by_state/Florida/All_Geographies_Not_Tracts_Block_Groups/20195fl0117000.zip | 2020-11-03 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-seq-vintages-acs5-b25111-2020` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2020/data/5_year_seq_by_state/Florida/All_Geographies_Not_Tracts_Block_Groups/20205fl0123000.zip | 2022-03-17 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-seq-vintages-geo-2018` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2018/data/5_year_seq_by_state/Florida/All_Geographies_Not_Tracts_Block_Groups/g20185fl.csv | 2019-11-27 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-seq-vintages-geo-2019` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2019/data/5_year_seq_by_state/Florida/All_Geographies_Not_Tracts_Block_Groups/g20195fl.csv | 2020-11-03 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-seq-vintages-geo-2020` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2020/data/5_year_seq_by_state/Florida/All_Geographies_Not_Tracts_Block_Groups/g20205fl.csv | 2022-03-17 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-seq-vintages-lookup-2018` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2018/documentation/user_tools/ACS_5yr_Seq_Table_Number_Lookup.txt | 2019-12-12 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-seq-vintages-lookup-2019` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2019/documentation/user_tools/ACS_5yr_Seq_Table_Number_Lookup.txt | 2020-12-03 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-seq-vintages-lookup-2020` | raw file of census-seq-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2020/documentation/user_tools/ACS_5yr_Seq_Table_Number_Lookup.txt | 2022-02-03 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages` | Census vintage inputs of the backtest origins 2020 to 2025 (ACS 5-year B25031 and B25111 Alachua lines ending t-2, BPS county file t-1, 11-month or annual for origins 2020 to 2022) | https://www2.census.gov/programs-surveys/acs/summary_file | 2024-12-23 | 2026-11-22 | permissive | public | 12001 | ships (release asset) |
| `census-vintages-acs5-b25031-2021` | raw file of census-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2021/table-based-SF/data/5YRData/acsdt5y2021-b25031.dat | 2022-11-22 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages-acs5-b25031-2022` | raw file of census-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2022/table-based-SF/data/5YRData/acsdt5y2022-b25031.dat | 2023-10-30 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages-acs5-b25031-2023` | raw file of census-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2023/table-based-SF/data/5YRData/acsdt5y2023-b25031.dat | 2024-10-31 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages-acs5-b25111-2021` | raw file of census-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2021/table-based-SF/data/5YRData/acsdt5y2021-b25111.dat | 2022-11-22 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages-acs5-b25111-2022` | raw file of census-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2022/table-based-SF/data/5YRData/acsdt5y2022-b25111.dat | 2023-10-30 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages-acs5-b25111-2023` | raw file of census-vintages | https://www2.census.gov/programs-surveys/acs/summary_file/2023/table-based-SF/data/5YRData/acsdt5y2023-b25111.dat | 2024-10-31 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages-bps-11month-2022` | raw file of census-vintages | https://www2.census.gov/econ/bps/County/co2211y.txt | 2022-12-21 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages-bps-11month-2023` | raw file of census-vintages | https://www2.census.gov/econ/bps/County/co2311y.txt | 2023-12-21 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages-bps-11month-2024` | raw file of census-vintages | https://www2.census.gov/econ/bps/County/co2411y.txt | 2024-12-23 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages-bps-annual-2019` | raw file of census-vintages | https://www2.census.gov/econ/bps/County/co2019a.txt | 2020-05-01 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages-bps-annual-2020` | raw file of census-vintages | https://www2.census.gov/econ/bps/County/co2020a.txt | 2021-05-03 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `census-vintages-bps-annual-2021` | raw file of census-vintages | https://www2.census.gov/econ/bps/County/co2021a.txt | 2022-04-27 | 2026-11-09 | permissive | public | 12001 | withheld: lock-only |
| `construction-cost-bps` | Census BPS permit valuation per unit by county, 2015 to 2025 | https://www2.census.gov/econ/bps/County/co2025a.txt | 2026-05-14 | 2026-11-22 | permissive | public | statewide | ships (release asset) |
| `counties-census` | Census county boundaries, TIGER/Line 2025 | https://www2.census.gov/geo/tiger/TIGER2025/COUNTY/tl_2025_us_county.zip | 2025-09-23 | 2026-11-22 | permissive | public | statewide | ships (release asset) |
| `databook-dor` | Florida DOR Data Book Alachua rows (just value, millage, new construction), 2014 to 2024 | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data | 2025-09-22 | 2026-11-22 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2014-just-value` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2014DataBookFiles/01%20just_value%202014lk.xls | 2014-12-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2014-millage-taxes-levied` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2014DataBookFiles/Millage_Taxes_Levied%202014.xls | 2014-12-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2014-new-construction` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2014DataBookFiles/10%20new_construction_1997_2014.xls | 2014-07-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2015-just-value` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2015DataBookFiles/01%20just_value%202015.xls | 2015-12-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2015-millage-taxes-levied` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2015DataBookFiles/millage_taxes_levied%202015.xls | 2015-12-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2015-new-construction` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2015DataBookFiles/10%20new_construction_1997_2015.xls | 2015-07-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2016-just-value` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2016DataBookFiles/01%20just_value%202016.xls | 2016-12-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2016-millage-taxes-levied` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2016DataBookFiles/millage_taxes_levied%202016.xls | 2016-12-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2016-new-construction` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2016DataBookFiles/10%20new_construction_1997_2016.xls | 2016-07-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2017-just-value` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2017DataBookFiles/just_value.xls | 2017-07-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2017-millage-taxes-levied` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2017DataBookFiles/millage_taxes_levied%202017.xls | 2017-12-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2017-new-construction` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2017DataBookFiles/new_construction.xls | 2017-07-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2018-just-value` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2018DataBookFiles/just_value.xls | 2018-11-30 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2018-millage-taxes-levied` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2018DataBookFiles/millage_taxes_levied.xls | 2018-11-30 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2018-new-construction` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2018DataBookFiles/new_construction.xls | 2018-07-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2019-just-value` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2019DataBookFiles/just_value.xls | 2019-11-30 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2019-millage-taxes-levied` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2019DataBookFiles/millage_taxes_levied.xls | 2019-11-30 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2019-new-construction` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2019DataBookFiles/new_construction.xls | 2019-11-30 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2020-just-value` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2020DataBookFiles/just_value.xls | 2020-12-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2020-millage-taxes-levied` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2020DataBookFiles/millage_taxes_levied.xls | 2020-12-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2020-new-construction` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2020DataBookFiles/new_construction.xls | 2020-07-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2021-just-value` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2021DataBookFiles/just_value.xlsx | 2021-11-30 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2021-millage-taxes-levied` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2021DataBookFiles/millage_taxes_levied.xlsx | 2021-11-30 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2021-new-construction` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2021DataBookFiles/new_construction.xlsx | 2021-07-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2022-just-value` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2022DataBookFiles/just_value.xlsx | 2023-08-03 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2022-millage-taxes-levied` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2022DataBookFiles/millage_taxes_levied.xlsx | 2022-11-30 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2022-new-construction` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2022DataBookFiles/new_construction.xlsx | 2022-07-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2023-just-value` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2023DataBookFiles/just_value.xlsx | 2023-11-30 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2023-millage-taxes-levied` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2023DataBookFiles/millage_taxes_levied.xlsx | 2024-03-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2023-new-construction` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2023DataBookFiles/new_construction.xlsx | 2023-07-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2024-just-value` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2024DataBookFiles/just_value.xlsx | 2024-11-30 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2024-millage-taxes-levied` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2024DataBookFiles/millage_taxes_levied.xlsx | 2025-09-22 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `databook-dor-2024-new-construction` | raw file of databook-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2024DataBookFiles/new_construction.xlsx | 2024-07-31 | 2026-11-09 | public-record | public | 12001 | withheld: public-record |
| `fit-vintages` | Fit-year vintage inputs of the backtest origins 2020 to 2025 (H.15 bank prime November t-1, NFIP policies in force at December 31 of t-1), Alachua | https://www.federalreserve.gov/releases/h15/ | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | ships (release asset) |
| `fit-vintages-h15-prime-2019` | raw file of fit-vintages | https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=d7e27b7b09a3a7feae95b9c61781fcd8&lastobs=96&from=&to=&filetype=csv&label=include&layout=seriescolumn&type=package | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `fit-vintages-h15-prime-2020` | raw file of fit-vintages | https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=d7e27b7b09a3a7feae95b9c61781fcd8&lastobs=96&from=&to=&filetype=csv&label=include&layout=seriescolumn&type=package | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `fit-vintages-h15-prime-2021` | raw file of fit-vintages | https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=d7e27b7b09a3a7feae95b9c61781fcd8&lastobs=96&from=&to=&filetype=csv&label=include&layout=seriescolumn&type=package | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `fit-vintages-h15-prime-2022` | raw file of fit-vintages | https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=d7e27b7b09a3a7feae95b9c61781fcd8&lastobs=96&from=&to=&filetype=csv&label=include&layout=seriescolumn&type=package | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `fit-vintages-h15-prime-2023` | raw file of fit-vintages | https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=d7e27b7b09a3a7feae95b9c61781fcd8&lastobs=96&from=&to=&filetype=csv&label=include&layout=seriescolumn&type=package | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `fit-vintages-h15-prime-2024` | raw file of fit-vintages | https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=d7e27b7b09a3a7feae95b9c61781fcd8&lastobs=96&from=&to=&filetype=csv&label=include&layout=seriescolumn&type=package | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `fit-vintages-nfip-2019` | raw file of fit-vintages | https://www.fema.gov/api/open/v3/NfipPolicies?%24filter=censusGeoid%20ge%20%2712001%27%20and%20censusGeoid%20lt%20%2712002%27%20and%20policyEffectiveDate%20gt%20%272018-12-31%27%20and%20policyEffectiveDate%20le%20%272019-12-31%27&%24select=censusGeoid,occupancyType,policyCost,policyCount,policyEffectiveDate,policyTerminationDate&%24top=10000&%24skip=0&%24metadata=false | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `fit-vintages-nfip-2020` | raw file of fit-vintages | https://www.fema.gov/api/open/v3/NfipPolicies?%24filter=censusGeoid%20ge%20%2712001%27%20and%20censusGeoid%20lt%20%2712002%27%20and%20policyEffectiveDate%20gt%20%272020-01-01%27%20and%20policyEffectiveDate%20le%20%272020-12-31%27&%24select=censusGeoid,occupancyType,policyCost,policyCount,policyEffectiveDate,policyTerminationDate&%24top=10000&%24skip=0&%24metadata=false | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `fit-vintages-nfip-2021` | raw file of fit-vintages | https://www.fema.gov/api/open/v3/NfipPolicies?%24filter=censusGeoid%20ge%20%2712001%27%20and%20censusGeoid%20lt%20%2712002%27%20and%20policyEffectiveDate%20gt%20%272020-12-31%27%20and%20policyEffectiveDate%20le%20%272021-12-31%27&%24select=censusGeoid,occupancyType,policyCost,policyCount,policyEffectiveDate,policyTerminationDate&%24top=10000&%24skip=0&%24metadata=false | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `fit-vintages-nfip-2022` | raw file of fit-vintages | https://www.fema.gov/api/open/v3/NfipPolicies?%24filter=censusGeoid%20ge%20%2712001%27%20and%20censusGeoid%20lt%20%2712002%27%20and%20policyEffectiveDate%20gt%20%272021-12-31%27%20and%20policyEffectiveDate%20le%20%272022-12-31%27&%24select=censusGeoid,occupancyType,policyCost,policyCount,policyEffectiveDate,policyTerminationDate&%24top=10000&%24skip=0&%24metadata=false | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `fit-vintages-nfip-2023` | raw file of fit-vintages | https://www.fema.gov/api/open/v3/NfipPolicies?%24filter=censusGeoid%20ge%20%2712001%27%20and%20censusGeoid%20lt%20%2712002%27%20and%20policyEffectiveDate%20gt%20%272022-12-31%27%20and%20policyEffectiveDate%20le%20%272023-12-31%27&%24select=censusGeoid,occupancyType,policyCost,policyCount,policyEffectiveDate,policyTerminationDate&%24top=10000&%24skip=0&%24metadata=false | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `fit-vintages-nfip-2024` | raw file of fit-vintages | https://www.fema.gov/api/open/v3/NfipPolicies?%24filter=censusGeoid%20ge%20%2712001%27%20and%20censusGeoid%20lt%20%2712002%27%20and%20policyEffectiveDate%20gt%20%272024-01-01%27%20and%20policyEffectiveDate%20le%20%272024-12-31%27&%24select=censusGeoid,occupancyType,policyCost,policyCount,policyEffectiveDate,policyTerminationDate&%24top=10000&%24skip=0&%24metadata=false | 2026-11-21 | 2026-11-22 | permissive | public | 12001 | withheld: lock-only |
| `geo-cb-county-500k` | Census boundary file for the state map (b2p geo) | https://www2.census.gov/geo/tiger/GENZ2025/shp/cb_2025_us_county_500k.zip | 2026-04-23 | 2026-11-07 | permissive | public | statewide | withheld: lock-only |
| `geo-cb-sldl-500k` | Census boundary file for the state map (b2p geo) | https://www2.census.gov/geo/tiger/GENZ2025/shp/cb_2025_12_sldl_500k.zip | 2026-04-23 | 2026-11-07 | permissive | public | statewide | withheld: lock-only |
| `geo-cb-sldu-500k` | Census boundary file for the state map (b2p geo) | https://www2.census.gov/geo/tiger/GENZ2025/shp/cb_2025_12_sldu_500k.zip | 2026-04-23 | 2026-11-07 | permissive | public | statewide | withheld: lock-only |
| `geo-cb-state-500k` | Census boundary file for the state map (b2p geo) | https://www2.census.gov/geo/tiger/GENZ2025/shp/cb_2025_us_state_500k.zip | 2026-04-23 | 2026-11-09 | permissive | public | statewide | withheld: lock-only |
| `geo-tl-county` | Census boundary file for the state map (b2p geo) | https://www2.census.gov/geo/tiger/TIGER2025/COUNTY/tl_2025_us_county.zip | 2025-09-23 | 2026-11-07 | permissive | public | statewide | withheld: lock-only |
| `geo-tl-sldl` | Census boundary file for the state map (b2p geo) | https://www2.census.gov/geo/tiger/TIGER2025/SLDL/tl_2025_12_sldl.zip | 2025-09-22 | 2026-11-07 | permissive | public | statewide | withheld: lock-only |
| `geo-tl-sldu` | Census boundary file for the state map (b2p geo) | https://www2.census.gov/geo/tiger/TIGER2025/SLDU/tl_2025_12_sldu.zip | 2025-09-22 | 2026-11-07 | permissive | public | statewide | withheld: lock-only |
| `housing-units-pep` | Census PEP county housing-unit estimates (July 1), Alachua 2014 to 2024 (H0 of the stock-row numerator match) | https://www2.census.gov/programs-surveys/popest/tables | 2025-05-15 | 2026-11-22 | permissive | public | 12001 | ships (release asset) |
| `housing-units-pep-co-est2019-annhu-12` | raw file of housing-units-pep | https://www2.census.gov/programs-surveys/popest/tables/2010-2019/housing/totals/CO-EST2019-ANNHU-12.xlsx | 2020-05-21 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `housing-units-pep-co-est2024-hu-12` | raw file of housing-units-pep | https://www2.census.gov/programs-surveys/popest/tables/2020-2024/housing/totals/CO-EST2024-HU-12.xlsx | 2025-05-15 | 2026-11-17 | permissive | public | 12001 | withheld: lock-only |
| `impact-fees` | Residential impact fees, hand-collected table (seven counties) | https://growth-management.alachuacounty.us/ImpactFeeCalculator | 2026-10-04 | 2026-11-22 | fetch-only | team-created | 12001 | withheld: fetch-only |
| `millage-dor` | Florida DOR millage rates by county and by taxing authority code, 2025 | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Databook%20Historical%20Data/2025DataBookFiles/millage_taxes_levied.xlsx | 2026-02-05 | 2026-11-22 | public-record | public | statewide | withheld: public-record |
| `nal-dor` | Florida DOR NAL roll parcel attributes | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Tax%20Roll%20Data%20Files/NAL | 2026-10-16 | 2026-11-22 | public-record | public | 12001 | withheld: counsel |
| `nal-prior-dor` | Florida DOR NAL prior-year roll 2023F, Alachua rows (backtest origin 2024) | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/~Public%20Records/~NAL-Temp2/NAL | 2026-11-14 | 2026-11-28 | public-record | public | 12001 | withheld: counsel |
| `nal-prior-dor-2023f` | raw file of nal-prior-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/~Public%20Records/~NAL-Temp2/NAL/2023F.zip | 2026-11-14 | 2026-11-28 | public-record | public | 12001 | withheld: counsel |
| `nfip-policies` | OpenFEMA FIMA NFIP Redacted Policies v3, policy cost rows per county | https://www.fema.gov/api/open/v3/NfipPolicies | 2026-09-01 | 2026-11-22 | permissive | public | 12001 | ships (release asset) |
| `oir-premiums` | Florida OIR Property Insurance Stability Report, average premiums charged per county | https://floir.gov/docs-sf/default-source/property-and-casualty/stability-unit-reports/july-2026-isu-report.pdf | 2026-03-31 | 2026-11-22 | fetch-only | public | 12001 | withheld: fetch-only |
| `parcels-fgio` | FGIO statewide parcel polygons | https://geodata.floridagio.gov/datasets/FGIO::florida-statewide-parcels/about | 2026-11-16 | 2026-11-22 | public-record | public | 12001 | withheld: counsel |
| `parcels-fgio-rest` | FGIO statewide parcel polygons, REST FeatureServer (pbf) | https://services9.arcgis.com/Gh9awoU677aKree0/arcgis/rest/services/Florida_Statewide_Cadastral/FeatureServer/0 | 2026-11-16 | 2026-11-22 | public-record | public | 12001 | withheld: counsel |
| `parcels-mapdata-dor` | Florida DOR Map Data parcel polygons (PIN), vintages 2014F to 2024F | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data | 2024-05-03 | 2026-11-22 | public-record | public | 12001 | withheld: counsel |
| `parcels-mapdata-dor-2015f` | raw file of parcels-mapdata-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data/2015F/Alachua_pin.zip | 2015-03-18 | 2026-11-09 | public-record | public | 12001 | withheld: counsel |
| `parcels-mapdata-dor-2016f` | raw file of parcels-mapdata-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data/2016F/Alachua_pin.zip | 2016-04-27 | 2026-11-09 | public-record | public | 12001 | withheld: counsel |
| `parcels-mapdata-dor-2017f` | raw file of parcels-mapdata-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data/2017F/Alachua_pin.zip | 2017-04-07 | 2026-11-09 | public-record | public | 12001 | withheld: counsel |
| `parcels-mapdata-dor-2018f` | raw file of parcels-mapdata-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data/2018F/alachua_2018pin.zip | 2018-04-26 | 2026-11-09 | public-record | public | 12001 | withheld: counsel |
| `parcels-mapdata-dor-2019f` | raw file of parcels-mapdata-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data/2019F/alachua_2019pin.zip | 2019-04-04 | 2026-11-09 | public-record | public | 12001 | withheld: counsel |
| `parcels-mapdata-dor-2020f` | raw file of parcels-mapdata-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data/2020F/alachua_2020pin.zip | 2020-04-02 | 2026-11-09 | public-record | public | 12001 | withheld: counsel |
| `parcels-mapdata-dor-2021f` | raw file of parcels-mapdata-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data/2021F/alachua_2021pin.zip | 2021-04-13 | 2026-11-09 | public-record | public | 12001 | withheld: counsel |
| `parcels-mapdata-dor-2022f` | raw file of parcels-mapdata-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data/2022F/alachua_2022pin.zip | 2022-04-08 | 2026-11-09 | public-record | public | 12001 | withheld: counsel |
| `parcels-mapdata-dor-2023f` | raw file of parcels-mapdata-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data/2023F/alachua_2023pin.zip | 2023-04-06 | 2026-11-09 | public-record | public | 12001 | withheld: counsel |
| `parcels-mapdata-dor-2024f` | raw file of parcels-mapdata-dor | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data/2024F/2024F%20PIN/alachua_2024pin.zip | 2024-05-03 | 2026-11-09 | public-record | public | 12001 | withheld: counsel |
| `permits-bps` | Census Building Permits Survey, Florida county annual permits 2015 to 2025 | https://www2.census.gov/econ/bps/County/co2025a.txt | 2026-05-14 | 2026-11-22 | permissive | public | statewide | ships (release asset) |
| `places-census` | Census incorporated places, TIGER/Line 2025 | https://www2.census.gov/geo/tiger/TIGER2025/PLACE/tl_2025_12_place.zip | 2025-09-22 | 2026-11-22 | permissive | public | statewide | ships (release asset) |
| `rents-acs` | ACS 2020-2024 5-year median gross rent by bedrooms (B25031) and year built (B25111), occupancy and vacancy status (B25002, B25004), group quarters and total population (B26001, B01003), per county | https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b25031.dat | 2026-01-29 | 2026-11-22 | permissive | public | 12001 | ships (release asset) |
| `roads-tiger` | Walkable roads, Census TIGER/Line 2025 county roads (MTFCC S1100 and S1630 dropped) | https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_12001_roads.zip | 2025-09-22 | 2026-11-22 | permissive | public | 12001 | ships (release asset) |
| `sdf-dor` | Florida DOR sales data file (SDF) sale rows | https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Tax%20Roll%20Data%20Files/SDF | 2026-10-16 | 2026-11-22 | public-record | public | 12001 | withheld: counsel |
| `transit-gtfs` | Transit stops from GTFS feeds | https://go-rts.com/wp-content/uploads/2026/08/RTSGTFS_Fall2026-1.zip | 2026-08-24 | 2026-11-22 | fetch-only | public | 12001 | withheld: fetch-only |
| `transit-gtfs-flix-us` | raw file of transit-gtfs | https://gtfs.gis.flix.tech/gtfs_generic_us.zip | 2026-11-04 | 2026-11-07 | fetch-only | public | 12001 | withheld: fetch-only |
| `transit-ntad` | Transit stops, BTS NTAD National Transit Map Stops | https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/NTAD_National_Transit_Map_Stops/FeatureServer/0/query | 2026-10-16 | 2026-11-22 | attribution | public | 12001 | ships (release asset) |
| `zoning-proxy` | Proxy zoning from DOR use codes and 2020 future land use (FLU_L2) | https://cancer.at.geoplan.ufl.edu/arcgis/rest/services/est/Future_Land_Use/MapServer/0 | 2022-04-27 | 2026-11-22 | attribution | team-created | 12001 | ships (release asset) |
| `zoning-rules` | Today's zoning, ADU and parking rules per jurisdiction and district, hand table (Alachua) | https://github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge/blob/main/layers/zoning-rules/rules.yaml | 2026-11-07 | 2026-11-22 | public-record | team-created | 12001 | withheld: public-record |
| `zoning-verified` | Verified zoning districts from county and city open data (Alachua fetched) | https://services1.arcgis.com/MiBZ4u97DWldovjI/arcgis/rest/services/ZoningCountyWide/FeatureServer/0 | 2026-11-19 | 2026-11-22 | public-record | public | 12001 | withheld: public-record |

Layers with a manifest but no data.lock row (not fetched; never used in a run): `acsc-boundaries`, `flood-nfhl`, `income-limits-fhfc`, `property-insurance`.

Categories:

- **public**: federal datasets and Florida state, county or city open data portals (handbook, Data and Resources, Recommended public data sources).
- **third-party**: commercial, nonprofit or academic sources.
- **team-created**: tables the team built or materially modified.
- **state-provided**: none. Florida is not on the challenge's Official Data Source List.

# Cleaning and Preparation

Each layer's fetch converts the source to Parquet with the fields below, keyed by its join key; `docs/data.md` gives the full steps per layer. Raw-file rows (no manifest) are inputs of their parent layer's build.

## `acsc-boundaries`

- Fetch: `b2p data fetch acsc-boundaries`; coverage: statewide.
- Join key: parcel point in polygon (EPSG:4326 lon/lat): a parcel whose point lies inside or on the edge of an area gets in_acsc true and acsc_name; a point covered by more than one area (FLORIDA KEYS and KEY WEST share an edge) takes the name first in alphabetical order; a point in no area gets in_acsc false and acsc_name NULL.
- Fields kept (3): `name`, `counties`, `geometry`.
- Used by engine steps: map, eligibility.

## `bebr-projections`

- Fetch: `b2p data fetch bebr-projections`; coverage: statewide.
- Join key: county_fips (and co_no): every parcel of a county gets that county's row, joined on the parcel's DOR county number co_no or its county FIPS. The layer has one row per county and nothing below county level..
- Fields kept (22): `county_fips`, `co_no`, `county`, `est_2025`, `low_2030`, `low_2035`, `low_2040`, `low_2045`, `low_2050`, `medium_2030`, `medium_2035`, `medium_2040`, `medium_2045`, `medium_2050`, `high_2030`, `high_2035`, `high_2040`, `high_2045`, `high_2050`, `households_2025`, `avg_household_size_2025`, `ceiling_units_per_year`.
- Used by engine steps: take_up.

## `census-seq-vintages`

- Fetch: `b2p data fetch census-seq-vintages --counties 11`; coverage: 1 of 67 counties (11).
- Join key: co_no + input_id + measure.
- Fields kept (7): `co_no`, `input_id`, `file`, `vintage`, `measure`, `value`, `value_text`.
- Used by engine steps: none.

## `census-vintages`

- Fetch: `b2p data fetch census-vintages --counties 11`; coverage: 1 of 67 counties (11).
- Join key: co_no + input_id + measure.
- Fields kept (7): `co_no`, `input_id`, `file`, `vintage`, `measure`, `value`, `value_text`.
- Used by engine steps: none.

## `construction-cost-bps`

- Fetch: `b2p data fetch construction-cost-bps`; coverage: statewide.
- Join key: county_fips (the parcel's DOR county number mapped to its 5-digit FIPS code 12xxx), then year and structure type ('1-unit', '2-units', '3-4 units', '5+ units').
- Fields kept (7): `year`, `county_fips`, `structure`, `bldgs`, `units`, `value_usd`, `value_per_unit`.
- Used by engine steps: pro_forma.

## `counties-census`

- Fetch: `b2p data fetch counties-census`; coverage: statewide.
- Join key: county_fips.
- Fields kept (3): `county_fips`, `name`, `geometry`.
- Used by engine steps: map, scope, eligibility.

## `databook-dor`

- Fetch: `b2p data fetch databook-dor --counties 11`; coverage: 1 of 67 counties (11).
- Join key: co_no + data_year + measure.
- Fields kept (12): `co_no`, `data_year`, `file`, `measure`, `sheet`, `header`, `sheet_note`, `value`, `value_text`, `source_cell`, `as_of`, `as_of_source`.
- Used by engine steps: none.

## `fit-vintages`

- Fetch: `b2p data fetch fit-vintages --counties 11`; coverage: 1 of 67 counties (11).
- Join key: co_no + input_id + measure.
- Fields kept (7): `co_no`, `input_id`, `file`, `vintage`, `measure`, `value`, `value_text`.
- Used by engine steps: none.

## `flood-nfhl`

- Fetch: `b2p data fetch flood-nfhl`; coverage: 1 of 67 counties (11).
- Join key: co_no, then parcel point in flood zone polygon. When a point lies in several polygons, prefer sfha_tf T, then the first zone in this order: V, VE, A, AE, AH, AO, AR, A99, X, D (the project rule from the Session 03 plan, not a FEMA ranking); any other fld_zone value ranks after D. A point inside no polygon gets a NULL flood zone with a reason, and the parcel is kept..
- Fields kept (6): `fld_zone`, `zone_subty`, `sfha_tf`, `static_bfe`, `dfirm_id`, `geometry`.
- Used by engine steps: map, eligibility.

## `housing-units-pep`

- Fetch: `b2p data fetch housing-units-pep --counties 11`; coverage: 1 of 67 counties (11).
- Join key: co_no + input_id + year.
- Fields kept (7): `co_no`, `input_id`, `file`, `vintage`, `year`, `measure`, `value`.
- Used by engine steps: none.

## `impact-fees`

- Fetch: `b2p data fetch impact-fees`; coverage: 1 of 67 counties (11).
- Join key: parcel place_geoid = place_geoid for rows with applies_in city; county_fips = county_fips for county rows with applies_in countywide (every parcel in the county) or unincorporated (parcels outside every place); rows with applies_in utility_service_area or not_stated are kept but need a service area or zone map before they can be joined; match housing_type to the option modeled.
- Fields kept (20): `co_no`, `county_fips`, `jurisdiction`, `place_geoid`, `place_name`, `applies_in`, `category`, `housing_type`, `status`, `amount`, `null_reason`, `basis`, `tiers`, `effective_date`, `date_note`, `source_url`, `page`, `quote`, `note`, `verify_votes`.
- Used by engine steps: pro_forma.

## `income-limits-fhfc`

- Fetch: `b2p data fetch income-limits-fhfc`; coverage: statewide.
- Join key: county_fips; a parcel takes the rows of its county (county FIPS from its DOR county number), then one row by category_pct with hera_special false unless the project qualifies for the HERA Special Limits.
- Fields kept (23): `county`, `county_fips`, `hud_area_name`, `median_income`, `category_pct`, `hera_special`, `income_p1`, `income_p2`, `income_p3`, `income_p4`, `income_p5`, `income_p6`, `income_p7`, `income_p8`, `income_p9`, `income_p10`, `rent_0br`, `rent_1br`, `rent_2br`, `rent_3br`, `rent_4br`, `rent_5br`, `effective_date`.
- Used by engine steps: pro_forma.

## `millage-dor`

- Fetch: `b2p data fetch millage-dor`; coverage: statewide.
- Join key: co_no + tax_auth_cd. A parcel's NAL tax_auth_cd equals the tax_auth_cd of a kind 'tacd' row of the same co_no and takes that row's total_millage with millage_source 'tacd'; a parcel whose county has no tacd rows, whose code is not listed, or whose code is empty takes the kind 'county' row's total_millage with millage_source 'county'..
- Fields kept (24): `kind`, `co_no`, `county`, `tax_year`, `tax_auth_cd`, `name`, `parcel_count`, `total_millage`, `cw_county_operating`, `cw_county_debt_service`, `cw_county_dependent_district`, `cw_school_operating`, `cw_school_debt_service`, `cw_independent_districts`, `cw_subtotal`, `ltcw_county_operating`, `ltcw_county_dependent_district`, `ltcw_independent_districts`, `ltcw_mstu`, `ltcw_municipal`, `ltcw_subtotal`, `components`, `component_names`, `source_file`.
- Used by engine steps: pro_forma.

## `nal-dor`

- Fetch: `b2p data fetch nal-dor`; coverage: 1 of 67 counties (11).
- Join key: co_no + parcel_id.
- Fields kept (19): `co_no`, `parcel_id`, `asmnt_yr`, `roll`, `dor_uc`, `jv`, `lnd_val`, `lnd_sqfoot`, `tot_lvg_area`, `act_yr_blt`, `eff_yr_blt`, `no_res_unts`, `no_buldng`, `homestead`, `tax_auth_cd`, `state_par_id`, `phy_addr1`, `phy_city`, `phy_zipcd`.
- Used by engine steps: eligibility, pro_forma.

## `nal-prior-dor`

- Fetch: `b2p data fetch nal-prior-dor --counties 11`; coverage: 1 of 67 counties (11).
- Join key: co_no + vintage + parcel_id.
- Fields kept (18): `co_no`, `vintage`, `parcel_id`, `asmnt_yr`, `roll`, `dor_uc`, `jv`, `lnd_val`, `lnd_sqfoot`, `tot_lvg_area`, `act_yr_blt`, `eff_yr_blt`, `no_res_unts`, `no_buldng`, `homestead`, `tax_auth_cd`, `jv_hmstd`, `exemptions`.
- Used by engine steps: none.

## `nfip-policies`

- Fetch: `b2p data fetch nfip-policies`; coverage: 1 of 67 counties (11).
- Join key: census_geoid.
- Fields kept (7): `census_geoid`, `occupancy_type`, `policy_cost`, `policy_count`, `policy_effective_date`, `policy_termination_date`, `as_of`.
- Used by engine steps: pro_forma.

## `oir-premiums`

- Fetch: `b2p data fetch oir-premiums`; coverage: 1 of 67 counties (11).
- Join key: co_no.
- Fields kept (9): `co_no`, `county`, `ho_avg_incl_wind`, `ho_avg_ex_wind`, `condo_avg_incl_wind`, `condo_avg_ex_wind`, `printed_page`, `mir_as_of`, `report`.
- Used by engine steps: pro_forma.

## `parcels-fgio`

- Fetch: `b2p data fetch parcels-fgio`; coverage: 1 of 67 counties (11).
- Join key: co_no + parcel_id.
- Fields kept (7): `co_no`, `parcel_id`, `lot_area_m2`, `lon`, `lat`, `polygon_rows`, `geometry`.
- Used by engine steps: map, scope, eligibility, envelope.

## `parcels-fgio-rest`

- Fetch: `b2p data fetch parcels-fgio-rest --counties 11`; coverage: 1 of 67 counties (11).
- Join key: co_no + parcel_id.
- Fields kept (4): `objectid`, `co_no`, `parcel_id`, `geometry`.
- Used by engine steps: none.

## `parcels-mapdata-dor`

- Fetch: `b2p data fetch parcels-mapdata-dor --counties 11`; coverage: 1 of 67 counties (11).
- Join key: co_no + vintage + parcel_id.
- Fields kept (5): `co_no`, `vintage`, `fid`, `parcel_id`, `geometry`.
- Used by engine steps: none.

## `permits-bps`

- Fetch: `b2p data fetch permits-bps`; coverage: statewide.
- Join key: county_fips (12 plus the 3-digit FIPS county code) equals the parcel's county FIPS; one row per year, county and structure type; not joined to single parcels, read only by the calibration step.
- Fields kept (9): `year`, `county_fips`, `county_name`, `structure`, `bldgs`, `units`, `bldgs_reported`, `units_reported`, `period`.
- Used by engine steps: calibration, take_up.

## `places-census`

- Fetch: `b2p data fetch places-census`; coverage: statewide.
- Join key: place_geoid.
- Fields kept (3): `place_geoid`, `name`, `geometry`.
- Used by engine steps: scope, eligibility.

## `property-insurance`

- Fetch: `None`; coverage: none.
- Join key: parcel_id.
- Fields kept (0): .
- Used by engine steps: pro_forma.

## `rents-acs`

- Fetch: `b2p data fetch rents-acs`; coverage: 1 of 67 counties (11).
- Join key: county_fips (the parcel's DOR county number mapped to its 5-digit FIPS code by the state pack); one row per county, so every parcel of a county takes that county's rents.
- Fields kept (85): `co_no`, `county_fips`, `geo_id`, `vintage`, `b25031_e001`, `b25031_m001`, `b25031_e002`, `b25031_m002`, `b25031_e003`, `b25031_m003`, `b25031_e004`, `b25031_m004`, `b25031_e005`, `b25031_m005`, `b25031_e006`, `b25031_m006`, `b25031_e007`, `b25031_m007`, `b25111_e001`, `b25111_m001`, `b25111_e002`, `b25111_m002`, `b25111_e003`, `b25111_m003`, `b25111_e004`, `b25111_m004`, `b25111_e005`, `b25111_m005`, `b25111_e006`, `b25111_m006`, `b25111_e007`, `b25111_m007`, `b25111_e008`, `b25111_m008`, `b25111_e009`, `b25111_m009`, `b25111_e010`, `b25111_m010`, `b25111_e011`, `b25111_m011`, `b25002_e001`, `b25002_m001`, `b25002_e002`, `b25002_m002`, `b25002_e003`, `b25002_m003`, `b25004_e001`, `b25004_m001`, `b25004_e002`, `b25004_m002`, `b25004_e003`, `b25004_m003`, `b25004_e004`, `b25004_m004`, `b25004_e005`, `b25004_m005`, `b25004_e006`, `b25004_m006`, `b25004_e007`, `b25004_m007`, `b25004_e008`, `b25004_m008`, `b26001_e001`, `b26001_m001`, `b01003_e001`, `b01003_m001`, `rent_0br`, `rent_1br`, `rent_2br`, `rent_3br`, `rent_4br`, `rent_0br_moe`, `rent_1br_moe`, `rent_2br_moe`, `rent_3br_moe`, `rent_4br_moe`, `rent_source`, `rent_reason`, `premium_new_build`, `premium_low`, `premium_high`, `premium_reason`, `cell_notes`, `fetch_requests`, `fetch_bytes`.
- Used by engine steps: pro_forma, take_up.

## `roads-tiger`

- Fetch: `b2p data fetch roads-tiger`; coverage: 1 of 67 counties (11).
- Join key: linearid.
- Fields kept (6): `linearid`, `fullname`, `rttyp`, `mtfcc`, `source_fips`, `geometry`.
- Used by engine steps: eligibility.

## `sdf-dor`

- Fetch: `b2p data fetch sdf-dor`; coverage: 1 of 67 counties (11).
- Join key: co_no + parcel_id.
- Fields kept (12): `co_no`, `parcel_id`, `asmnt_yr`, `dor_uc`, `vi_cd`, `sale_id_cd`, `qual_cd`, `sale_yr`, `sale_mo`, `sale_prc`, `multi_par_sal`, `roll`.
- Used by engine steps: pro_forma.

## `transit-gtfs`

- Fetch: `b2p data fetch transit-gtfs`; coverage: 1 of 67 counties (11).
- Join key: none since session V22: parcel transit distances use transit-ntad stops over the roads-tiger walk network (D-1.29); transit-gtfs stays for the bus headway licence checks (D-1.37).
- Fields kept (7): `stop_id`, `stop_name`, `lat`, `lon`, `feed`, `feed_start`, `feed_end`.
- Used by engine steps: eligibility, map.

## `transit-ntad`

- Fetch: `b2p data fetch transit-ntad`; coverage: 1 of 67 counties (11).
- Join key: feed_id, stop_id.
- Fields kept (15): `objectid`, `ntd_id`, `feed_id`, `stop_id`, `stop_name`, `location_type`, `parent_station`, `stop_type`, `stop_type_text`, `stop_lat`, `stop_lon`, `download_date`, `lon`, `lat`, `geometry`.
- Used by engine steps: eligibility, map.

## `zoning-proxy`

- Fetch: `b2p data fetch zoning-proxy`; coverage: 1 of 67 counties (11).
- Join key: parcel point (co_no + parcel_id) in FLU polygon, then layers/zoning-proxy/lookup.yaml by the parcel's DOR use code (NAL dor_uc): a use code with decides use_code sets the class; one with decides flu takes the class of the polygon holding the point, lowest objectid first, skipping polygons whose FLU_L2 has no class (UNK) and classes the use code excludes; with no usable polygon the use code class is the fallback (basis use_code_fallback); a parcel with neither (no use code in the lookup and no classed polygon at the point) gets no class and no confidence (basis none), NULL with a reason in the parcels view and left out of the proxy accuracy. The rule is proxy_class in fetch.py..
- Fields kept (11): `objectid`, `flu_id`, `jurisdict`, `county`, `flu_l2`, `flu_l2_desc`, `res`, `fluhorizon`, `zclass`, `confidence`, `geometry`.
- Used by engine steps: eligibility, map.

## `zoning-rules`

- Fetch: `b2p data fetch zoning-rules`; coverage: 1 of 67 counties (11).
- Join key: co_no + zone_code (the full zoning-verified ZONECODE, jurisdiction prefix plus district code) + field; a parcel takes the rules row of the zoning-verified polygon that holds it; a district whose zone_code is NULL has no polygon in the zoning-verified layer and joins nothing.
- Fields kept (20): `co_no`, `county_fips`, `jurisdiction_key`, `jurisdiction`, `district`, `district_name`, `zone_code`, `field`, `status`, `value`, `number`, `unit`, `ordinance_section`, `url`, `access_date`, `code_version`, `reason`, `checked_url`, `note`, `rechecked`.
- Used by engine steps: envelope, eligibility, pro_forma.

## `zoning-verified`

- Fetch: `b2p data fetch zoning-verified`; coverage: 1 of 67 counties (11).
- Join key: parcel point in polygon within the same co_no; when several polygons hold the point (overlap or shared edge), take the one whose zone code classes.yaml classes, then the smallest polygon area, then the lowest objectid; a parcel in no polygon or only in polygons whose code is NULL or not in classes.yaml has no verified class and falls back to zoning-proxy; the class, confidence and reason are all read from classes.yaml by that polygon's zone code when the store is built (the stored zclass is not used), so an edit of classes.yaml takes effect at the next build-store and cannot leave a class with the confidence or reason of another; when the classed polygons holding the point name different classes, the class still follows this rule but zoning_confidence is NULL with zoning_reason 'overlapping zoning polygons disagree (<classes>)'. The rule does not compare a polygon's JURIS with the parcel's place.
- Fields kept (8): `objectid`, `juris_code`, `juris_name`, `zone_code`, `zone_district`, `zone_desc`, `zclass`, `geometry`.
- Used by engine steps: map, eligibility.

# Known Limitations

Quoted from each layer manifest's known_limits.

## `acsc-boundaries`

- The layer held 5 areas when queried on 2026-10-04: APALACHICOLA (FRANKLIN), GREEN SWAMP (POLK,LAKE), FLORIDA KEYS (MONROE), KEY WEST (MONROE), BIG CYPRESS (COLLIER, MONROE, MIAMI-DADE). The fetch keeps every area whatever counties are asked for, so the layer is statewide.
- Vintage: every FGDLAQDATE is 2010-04-19 and the item credits the Florida Department of Community Affairs; the ArcGIS item a110f363200c49d7b12ac9b9d4ca0bc5 was last modified 2018-11-26 (read 2026-10-04). Later boundary changes are not in this layer.
- The APALACHICOLA polygon spans only lon -85.004 to -84.979, lat 29.712 to 29.747 (measured 2026-10-04), the City of Apalachicola, not Franklin County. That matches current law as stated by the Florida Senate staff analysis of SB 702 (2023-04-24, https://www.flsenate.gov/Session/Bill/2023/702/Analyses/2023s00702.fp.PDF, read 2026-10-04): "In 1993, all of that designation was repealed except for the City of Apalachicola." The FDEP item description also lists "City of Apalachicola".
- The KEY WEST polygon has a ring self-intersection in EPSG:4326 (shapely is_valid false, measured 2026-10-04); the fetch repairs any invalid area with shapely make_valid (structure method, collapsed parts dropped) in a child process stopped after 30 s or once it holds over 1,000,000,000 bytes of memory and refuses a result that is not a polygon. FLORIDA KEYS and KEY WEST touch along an edge with zero shared area.
- FDEP calls the boundaries approximate and for informational use only; in_acsc is a screening flag, not a legal determination.
- Alachua County (CO_NO 11) intersects no area (checked against the TIGERweb Alachua extent lon -82.6586 to -82.0491, lat 29.4171 to 29.9453 on 2026-10-04), so every Alachua parcel gets in_acsc false.

## `bebr-projections`

- A workbook whose XML parts declare a DTD or an entity is refused before openpyxl parses it, since its entities would expand past the unpacked size cap (no real workbook part carries one; added after a review on 2026-10-05). Cells are counted before openpyxl parses them, and a row of any sheet with more than 30 cells, or more than 60,000 cells and shared strings in all, is refused (the real workbooks hold 1,452 and 1,619, at most 12 in a row, counted 2026-10-05; chosen caps, not BEBR figures). A cell or shared string with more than 100 elements inside, or more than 200,000 elements of other kinds in all (rows and shared string runs included), is refused too (the real workbooks hold 752 and 847, counted 2026-10-05; chosen caps).
- Sources: Bulletin 203 workbook https://bebr.ufl.edu/wp-content/uploads/2026/02/projections_2026.xlsx (22,680 bytes, Last-Modified 2026-02-03) and Bulletin 202 workbook https://bebr.ufl.edu/wp-content/uploads/2025/12/households_2025.xlsx (26,957 bytes, Last-Modified 2025-12-10), both checked 2026-10-04. Both workbooks are deleted after conversion. The snapshot date is the later Last-Modified date of the two.
- ceiling_units_per_year is an estimate made here, not a BEBR figure: (medium_2030 - est_2025) / 5 / avg_household_size_2025, that is the projected medium-series population growth from the April 1, 2025 estimate to the April 1, 2030 projection, spread evenly over five years and turned into households with the 2025 average household size. It is NULL when any input is blank, never 0. Alachua: (314,600 - 298,485) / 5 / 2.32 = 1,389.2 units per year.
- BEBR publishes no household projections (Session 03 source check 2026-10-04), so the 2025 average household size is held constant to 2030; a falling household size would raise the ceiling. The household size is rounded to two decimals in the workbook.
- Bulletin 203 (p.1, read 2026-10-04): "We recommend using the medium series for most purposes; this series has historically provided the most accurate forecasts for Florida counties." The low and high series "provide an indication of the uncertainty surrounding the medium county projections" and "indicate the range into which approximately three-quarters of future county populations will fall" (p.3); they are kept but the ceiling uses medium only.
- 2025 is a BEBR estimate, not a projection; projections are for April 1 of 2030, 2035, 2040, 2045 and 2050 and refer to the resident population only, without temporary or seasonal residents (Bulletin 203 p.1).
- The column counts net new households from population growth only; the column ignores vacancy, second homes, replacement of lost units and pent-up demand, and a county whose medium 2030 projection is below its 2025 estimate gets a negative value (kept as computed, not set to 0). The engine does not use the column alone: b2p.ceiling multiplies it by (1 - GQ share) / (1 - v) and floors it at the observed BPS permits of the five full years before the origin (D-1.14, V20-check and V20-vac 2026-11-22; docs/method.md section 28).
- Alachua values read 2026-10-04: estimate 2025 298,485; medium 2030 314,600, 2035 326,500, 2040 334,700, 2045 340,500, 2050 345,200; households 2025 120,809; average household size 2025 2.32 (Census 2020 2.31). Alachua is one of the counties whose institutional population (students, inmates) BEBR projected separately (Bulletin 203 p.3).
- Sample fetch of 2026-10-04 (67 rows, snapshot 2026-02-03): no county had a blank input or a negative ceiling; the smallest ceiling was Calhoun (13,655 to 13,700, size 2.46, 3.7 units per year) and the largest Orange (1,536,045 to 1,652,800, size 2.68, 8,713.1 units per year); the ceilings sum to 123,789.3 units per year. The 67 county rows add up to the workbook's FLORIDA rows for est_2025 (23,379,261), medium_2030 (24,909,000), medium_2050 (28,250,100) and households_2025 (9,292,338); low and high series do not add up to the state low and high (low_2030 counties 23,427,700 against state 23,912,700), as BEBR builds them from county-level error ranges. The FLORIDA rows are not kept.
- The county names are matched to DOR county numbers by name (St. read as Saint, a trailing * footnote mark dropped); an unknown or repeated name, a missing county, changed projection years or a household table not dated April 1, 2025 stops the fetch and the old data is kept.
- source_url is the Bulletin 203 workbook the fetch downloads first; the Bulletin 202 household workbook is the second download (see the Sources limit). Landing page: https://bebr.ufl.edu/projections-of-florida-population-by-county-2030-2050-with-estimates-for-2025/, which links projections_2026.xlsx (opened 2026-10-05).

## `census-seq-vintages`

- Licence text: the three Census quotes of the reviewed rents-acs/census-vintages text word for word plus the keyless sequence-file sentence; confirmed by the lead (STATUS Decisions row "V20 ACS 2018-2020 (A2)", 2026-11-15).
- Why this layer: the table-based summary files of 2018, 2019 and 2020 answer HTTP 404 (census-vintages, V15) and the Census Data API refuses keyless calls (302 to api.census.gov/data/missing_key.html, 2026-11-15); no key is created or handled. b2p.vintage.census_for_origin reads an ACS vintage from here only when census-vintages lacks it, and refuses one listed in both.
- Files per year (www2.census.gov/programs-surveys/acs/summary_file/<year>/): documentation/user_tools/ACS_5yr_Seq_Table_Number_Lookup.txt (sequence and start position per table; the lookup of each year decides it: 2018 B25031 sequence 0113 and B25111 0118, 2019 0112 and 0117, 2020 0118 and 0123), data/5_year_seq_by_state/Florida/All_Geographies_Not_Tracts_Block_Groups/g<year>5fl.csv (the Alachua LOGRECNO: SUMLEVEL 050, component 00, STATE 12, COUNTY 001) and <year>5fl<seq>000.zip (e and m files). Each file about 1.6 to 3.6 MB (listing read 2026-11-15); a file over 100 MB is refused.
- Only the Alachua county row is kept; the lookup, geography file and zips are deleted after parsing. The sha256 of an entry is of its sequence zip as downloaded; the lookup and the geography file of each year have their own data.lock rows (sources census-seq-vintages-lookup-<year> and census-seq-vintages-geo-<year>, rows 0) with their raw sha256, also in the entry details.
- As-of: the HTTP Last-Modified of each sequence zip (folder listing 2019-11-27 for 2018, 2020-11-03 for 2019, 2022-03-17 for 2020, read 2026-11-15); the 2020 files were posted after January 1 2022, so origin 2022 names them as later inputs (pseudo-out-of-sample, D-1.8). A suppressed cell ('.' or empty) is NULL with its reason (value_text); jam values as in census-vintages.
- Alachua only (CO_NO 11). Each vintage object has its own data.lock row (source census-seq-vintages-acs5-<table>-<year>).

## `census-vintages`

- Licence text: the reviewed rents-acs text word for word (same agency, same Census quotes plus the Census Data API notice); proposed by the V15 builder, team lead to confirm (session-V15.md FOR THE TEAM LEAD).
- ACS (06-DESIGN D-1.38, rent = ACS 5-year ending t-2): the Alachua line (GEO_ID 0500000US12001) of acsdt5y<year>-b25031.dat and -b25111.dat in https://www2.census.gov/programs-surveys/acs/summary_file/<year>/table-based-SF/data/5YRData/, read by HTTP Range only (b2p.acs_summary), years 2018 to 2023. Table availability is checked at fetch: on 2026-11-09 the table-based files of 2018, 2019 and 2020 answered HTTP 404, so those vintages are skipped (NOT FOUND) and origins 2020 to 2022 have no ACS rent; the older sequence-based summary files are not read (NOT DONE in V15). Jam values are NULL with their reason (value_text). The sha256 of an ACS object is of the header row and the Alachua line as read, since the file is never read whole.
- BPS (D-1.38 as amended by the team lead 2026-11-09, STATUS Decisions "V15 BPS file": hard cost = BPS value per unit of t-1 from the county file year to date through November, labelled 11-month): https://www2.census.gov/econ/bps/County/co<yy>11y.txt for 2019 to 2024 (names checked on the folder listing, read 2026-11-09), survey date <year>11 on every line, parsed with the construction-cost-bps parser, Alachua rows only: bldgs, units, value_usd and value_per_unit per structure type. co1911y.txt, co2011y.txt and co2111y.txt list 26 of the 67 Florida counties and no Alachua line (read 2026-11-09), so those vintages are skipped NOT FOUND; co2211y.txt to co2411y.txt list all 67. Round 3 (team lead 2026-11-09, STATUS "V15 BPS 2020-2022"): origins 2020 to 2022 read the annual file co<yyyy>a.txt of t-1 (co2019a.txt to co2021a.txt, all 67 counties, kind bps-annual, labelled annual), named as a later input in their pseudo-out-of-sample label; origins 2023 to 2025 keep the 11-month file. The raw file is deleted after parsing; its sha256 is in data.lock (skipped files: in the skip reason).
- As-of: the HTTP Last-Modified date of each file, also kept in the catalogue field http_last_modified. It is the date the server copy was last written: it can fall before or after the Census first-release date (a re-post moves it later), and the release date is not read. A file re-posted after the origin labels that origin pseudo-out-of-sample (b2p.vintage.sample_label). The 11-month files of 2019 to 2024 were last modified 2019-12-23, 2020-12-23, 2021-12-21, 2022-12-21, 2023-12-21 and 2024-12-23 (folder listing, read 2026-11-09), each before January 1 of its origin. The annual files co2019a.txt, co2020a.txt and co2021a.txt were last modified 2020-05-01, 2021-05-03 and 2022-04-27 (fetch 2026-11-09), each after January 1 of its origin.
- Alachua only (CO_NO 11). Each vintage object has its own data.lock row (source census-vintages-<file>-<year>, file acs5-b25031, acs5-b25111, bps-11month or bps-annual).

## `construction-cost-bps`

- Low confidence proxy for hard construction cost, used only as an estimate. The Census BPS methodology page (https://www.census.gov/construction/bps/methodology.html, read 2026-10-04) says: "Detailed evidence is lacking as to how closely the valuation recorded for building permit purposes approximates the dollar amount of construction work involved." and "Because of the nature of the building permit application process, valuations may frequently differ from the true cost of construction."
- The definitions page (https://www.census.gov/construction/bps/definitions.html, read 2026-10-04) says: "The valuation is the estimated value of the residential structure as shown on the building permit." Neither that page, the methodology page nor the layout document cntyasc.pdf (dated February 9, 2022) states the unit; value_usd is read as whole US dollars per the column name "Value"; this layer applies no inflation adjustment.
- BPS excludes conversions. The definitions page (read 2026-10-04) says new residential construction statistics exclude "group quarters (such as dormitories and rooming houses), transient accommodations (such as transient hotels, motels, and tourist courts), "HUD-code" manufactured (mobile) homes, moved or relocated buildings, and housing units created in an existing residential or nonresidential structure."
- Only the "Estimates with Imputation" columns (fields 7 to 18 of the layout in https://www2.census.gov/econ/bps/Documentation/cntyasc.pdf, read 2026-10-04) are kept; the "Reported Only" columns 19 to 30 are dropped. The methodology page (read 2026-10-04) says missing valuations are "imputed based on the average cost per unit for the same type of structure and Census Region."
- value_per_unit is value_usd divided by units and is NULL (never 0) when a county reported 0 units of a structure type in a year.
- Eleven annual files co2015a.txt to co2025a.txt (366,773 to 375,314 bytes in the files opened on 2026-10-04) are downloaded whole, keep all 67 Florida counties, and are deleted after conversion. The files for 2015 and 2016 use CRLF line endings; every file has two header rows and a blank third line.
- County totals can be small and lumpy: for example Alachua (12001) 2024 shows 0 units of 3-4 units and 922 units of 5+ units at $75,360,470 (co2024a.txt, read 2026-10-04).

## `counties-census`

- The source zip covers the whole United States (83,989,800 bytes, Last-Modified 2025-09-23 when checked on 2026-10-03); only Florida rows (STATEFP 12) are kept and the zip is deleted after conversion.
- Geometry is in EPSG:4269 (NAD83 geographic degrees), so areas need a projected CRS.
- The snapshot date is the server Last-Modified date of the zip, not the date of the fetch.
- The 67 county names in the 2025 file were checked on 2026-10-03 against the DOR county number to FIPS rule in b2p.store.COUNTY_FIPS (12000 + 2 * (co_no - 10) - 1, Miami-Dade 12086); all 67 match, St. Johns and St. Lucie being spelled Saint in the DOR list.

## `databook-dor`

- Three workbooks per year folder are read, matched by name (just value, millage taxes levied, new construction; .xls or .xlsx; the names differ by year, so each data.lock row keeps the exact URL). A year without one is listed as skipped, NOT FOUND; two matches stop the fetch.
- Every sheet with a County header row gives its Alachua row only: one row per header column, measure "<file> \| <sheet> \| <header>", the number in value (a blank cell stays null, never 0) or the text in value_text, and the source cell. Statewide total rows are not kept: V15 rescales Alachua parcels to the Alachua county level, which needs no statewide row.
- The as-of date is per sheet (V11b review round, lead rule). A County sheet with its own "Data Extract: <Month> <Year>" line is dated the last day of that month (as_of_source "data extract line"; the 2019 millage sheet spells it Novmeber, read by its first three letters). A sheet with no line, or with a line whose month does not parse (the raw text is recorded), is dated by the modified date the official DOR portal listing gives the workbook (the SharePoint listing's TimeLastModified, UTC date; the catalogue cites the listing URL and the access date), an upper bound (as_of_source "portal modified date"). With neither the sheet is NOT FOUND: its rows are kept with as_of null and as_of_source "NOT FOUND", and b2p.vintage refuses them for every origin. Every tidy row carries its sheet's as_of and as_of_source; the catalogue keeps each sheet's date, source and evidence (Report Index gives no rows and is not dated). The workbook as-of (its data.lock date) is the max over its sheets, NOT FOUND when a sheet is. inputs_for_origin checks every sheet, named <input id>#<sheet> (for example databook-dor-2024-millage-taxes-levied#Taxes Levied), and a catalogue without per-sheet dates is refused. The HTTP Last-Modified header is kept as text only.
- data_year is the Data Book year of the folder (the roll year its sheets name). Sheet notes keep row 2 of each sheet, which says when a sheet reports another roll, for example "2019 Report - Collections of 2018 Tax Roll Levies".
- Old workbooks are .xls (BIFF), read with xlrd; newer ones .xlsx, read with openpyxl after the xlsx element caps. A workbook over 5,000,000 bytes is refused (the largest listed for 2014 to 2024 was 143,360 bytes on 2026-11-08).
- Alachua only (CO_NO 11). B2P_DATABOOK_YEARS (comma list) narrows the years fetched. Each workbook has its own data.lock row (source databook-dor-<year>-<file>); a re-fetch whose sha256 differs from the locked one stops the fetch and writes no row.
- V11b fetch on 2026-11-08 (b2p data fetch databook-dor --counties 11 into a scratch copy of the data folder): all 33 workbooks of 2014 to 2024 found, 1,298 tidy rows (29 just value, 43 millage and taxes, 36 to 56 new construction cells a year). 2014 to 2020 are .xls, 2021 to 2024 .xlsx. Per workbook URL, bytes, sha256 and as-of date are in docs/data.md and data.lock (sources databook-dor-<year>-<file>).
- Stated extract months vary: just value and millage in July, November or December of the year, new construction in July (November in 2019), and the 2023 millage workbook says March 2024 on its Millage Rates and Taxes Levied sheets (November 2023 on Tax Roll Reconciliation), so its as-of is 2024-03-31. The 2024 millage workbook's Taxes Levied sheet has no extract line (its other sheets say November 2024), so it is dated 2025-09-22, the portal modified date, and origin 2025 refuses that sheet only. The 2022 just value workbook's All Property, Real Property and Personal Property Just Value sheets have no line (Just Value All Property Types and Centrally Assessed say November 2022), so they are dated 2023-08-03, the portal modified date, and origin 2023 refuses them (re-fetch of 2026-11-09, same sha256 for all 33 workbooks). For origin 2024 the team lead chose option b: the 2023 millage workbook (Data Extract: March 2024) is read, labelled pseudo-out-of-sample (sample_label names its sheets); V15 builds that non-raising path, and inputs_for_origin still raises for it.
- The millage sheets repeat column names under the County-Wide Levies and Less Than County-Wide Levies headings; a repeated header gets its heading as a prefix ("County-Wide Levies / County Government Operating"), a unique one does not. Growth sheets give percent increases as fractions from 2016 on and as percent numbers in 2014 and 2015 (2.24 for 2.24 percent, read 2026-11-08); values are kept as written.

## `fit-vintages`

- Licence text: the Board website policy quote plus the reviewed nfip-policies text word for word; proposed by the V20 builder, the lead confirms it in STATUS Decisions.
- H.15 (06-DESIGN D-1.38, W1-12): series H15/H15/RIFSPBLP_N.M (Average majority prime rate charged by banks on short-term loans to business, monthly average, percent per year), the Monthly Averages package of the Data Download Program, last 96 months; origin t reads November of t-1 (the last month published before January 1 of t), stored as a ratio (percent / 100). The DDP builds the file on request (Last-Modified = request time) from the current revision, so the as-of is the fetch date and every origin names it as a later input (D-1.8).
- NFIP (W1-12): the nfip-policies query and window rule (V14b): policies effective in the 365 days up to December 31 of t-1 and terminating after it, censusGeoid 12001, aggregated per occupancy group by b2p.insurance.nfip_stats (rows, cost, units, per_unit = cost / units). OpenFEMA keeps one current dataset (policies can be restated after t-1), so the as-of is the fetch date and every origin names it as a later input (D-1.8). Selection bias as in nfip-policies.
- Negative NFIP rows (lead decision, STATUS Decisions row "V20 WP2 checks", 2026-11-15): rows with policyCost < 0 (or policyCount < 0) are left out of a fit-vintages window and counted as <group>_negative_rows (single_family_negative_rows, multi_unit_negative_rows); 1 of 2,781 rows in the 2019 window, -225 USD (read 2026-11-15); nfip-policies still refuses them (b2p.insurance.nfip_stats). Builder choice, `estimate`.
- Required OpenFEMA notice (terms page, read 2026-11-09): "This product uses the Federal Emergency Management Agency's OpenFEMA API, but is not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or analyses derived from these data after the data have been retrieved from the Agency's website(s)."
- The sha256 of an entry is of the values as read (H.15: the series id and the month line; NFIP: the policy rows, sorted, canonical JSON), so a re-fetch of the same revision gives the same sha.
- Alachua only (CO_NO 11). Each vintage object has its own data.lock row (source fit-vintages-h15-prime-<year> or fit-vintages-nfip-<year>).

## `flood-nfhl`

- Counties are selected by DFIRM_ID equal to the county FIPS code plus C (12001C for Alachua), which fits a countywide FIRM; a county whose FIRM uses another id makes the fetch raise and keeps the old data. On 2026-10-04 the query DFIRM_ID='12001C' counted 3,391 polygons (A 1,797; AE 382, 22 of them FLOODWAY; AO 2; X 1,210: 478 0.2 PCT ANNUAL CHANCE FLOOD HAZARD and 732 AREA OF MINIMAL FLOOD HAZARD). An envelope query over Alachua returns neighbouring counties too (9,090 per the S03 source check), so it is not used.
- static_bfe is NULL where the service sends -9999, the FIRM Database "Null" value for numeric fields (FIRM Database Technical Reference, November 2024, PDF page 21, https://www.fema.gov/sites/default/files/documents/fema_rm-firm-database-technical-reference-nov-2024.pdf, read 2026-10-04). On 2026-10-04, 3,167 of the 3,391 Alachua polygons had -9999. Units are those of the FIRM (LEN_UNIT, not kept).
- Layer 28 has no effective date field. The snapshot date is the latest of the FIRM panel effective dates (EFF_DATE, NFHL layer 3 FIRM Panels) and the effective LOMR dates (EFF_DATE where STATUS is Effective, NFHL layer 1 LOMRs) over the fetched counties, because the zone polygons already include those Letters of Map Revision (on 2026-10-05 the distinct SOURCE_CIT values of the 12001C zones included 12001C_LOMC1 through 12001C_LOMC29); dates of 9/9/9999 (the FEMA null date) are skipped. For 12001C the panels read on 2026-10-04 were dated 2006-06-16 (91 panels), 2018-11-02 (12) and 2021-09-24 (9); layer 1 on 2026-10-05 listed 13 LOMRs, 12 effective (latest 2026-01-05, 24-04-5305P, and 2026-04-20, 25-04-4427P) and 1 superseded, so the Alachua snapshot is 2026-04-20 (it was 2021-09-24 before LOMRs were counted, with the same 3,391 polygons). Most of the county's map still dates from 2006 panels; the snapshot is the newest change, not the age of every polygon.
- The source spatial reference is EPSG:4269 (NAD83); features are requested with outSR 4326 and stored as WKB lon, lat, so the server applies its own NAD83 to WGS84 transformation (not stated by the service).
- Columns kept: FLD_ZONE, ZONE_SUBTY, SFHA_TF, STATIC_BFE, DFIRM_ID; FLD_AR_ID, STUDY_TYP, DEPTH, V_DATUM, LEN_UNIT, VELOCITY, VEL_UNIT, the AR and BFE revert fields, DUAL_ZONE, SOURCE_CIT, GFID and GlobalID are dropped (field list of layer 28 read 2026-10-04).
- The Alachua sample fetched on 2026-10-04 held 3,384 Polygons and 7 MultiPolygons, 7 of them invalid by GEOS (shapely is_valid). The fetch stores each invalid shape repaired by shapely make_valid (linework method) in a child process stopped after 30 s or once it holds over 1,000,000,000 bytes of memory (checked every 0.05 s), and refuses the layer when the repair is not done within those limits. Measured on 2026-10-09, that child peaked at 227,082,240 bytes running make_valid on all 3,391 stored shapes; before the cap one 1,001-vertex self-intersecting star reached 2.56 GB in 20 s, and with it stars of 1,001 to 100,001 vertices are refused at 1.0 to 1.3 GB within 7 s; the parcel join refuses an invalid stored shape. Sample bounds lon -82.6586 to -82.0487, lat 29.4170 to 29.9454.
- The layer states maxRecordCount 2,000, but on 2026-10-04 a 2,000-feature page at offset 2000 of 12001C answered HTTP 500 (an HTML page, "Error performing query operation") on every try, while 500 and 1,000-feature pages answered 200; the fetch therefore reads pages of 500. Measured page sizes on 2026-10-04: offset 0 with 2,000 features 32,916,471 bytes, offset 3000 with 500 features 30,786,129 bytes, all under the 100 MB per download cap. Each page is deleted after reading.
- Real data is Alachua only (CO_NO 11) under the data rule of 2026-10-04; the statewide fetch is coded (counties omitted means all 67) but not run: statewide deferred by user decision.

## `housing-units-pep`

- Licence text: the three Census quotes of the reviewed rents-acs/census-vintages text word for word plus the keyless popest-tables sentence (STATUS Decisions row "V20 WP3 decisions" Q-W3-3, 2026-11-15: Census licence quotes as in census-vintages, permissive).
- Files: CO-EST2019-ANNHU-12.xlsx (Annual Estimates of Housing Units for Counties in Florida: April 1, 2010 to July 1, 2019; 17,857 bytes, Last-Modified 2020-05-21) and CO-EST2024-HU-12.xlsx (April 1, 2020 to July 1, 2024; 16,554 bytes, Last-Modified 2025-05-15), folder listings read 2026-11-15. A file over 100 MB is refused.
- Only the Alachua line (".Alachua County, Florida") is kept, and only the July 1 estimates of 2014 to 2024 (the fit years 2015 to 2019 and t-1 of the origins 2020 to 2025, with 2014 as the start stock); the April 1 census and base columns are not kept. The workbooks are deleted after parsing; each has its own data.lock row (source housing-units-pep-co-est2019-annhu-12, -co-est2024-hu-12) with its raw sha256.
- The two vintages are not one series: vintage 2019 is based on the 2010 Census and vintage 2024 on the 2020 Census, so 2019 and 2020 are not comparable as a change (the Census notes in each workbook say so). A reader takes each year from the one vintage that holds it.
- As-of: the HTTP Last-Modified of each workbook; both postdate the fit years and the 2019 vintage postdates origin 2020 (May 2020), so an origin reading it names it as a later input (pseudo-out-of-sample, D-1.8).
- Alachua only (CO_NO 11).

## `impact-fees`

- Coverage is seven counties (Alachua, Miami-Dade, Broward, Orange, Hillsborough, Pinellas, Leon) and 15 cities, researched 2026-10-04; every other county has no row, so the layer is partial.
- Status rules: found keeps the amount from the source and has at least one amount (a found group with every amount NULL is refused); none_levied is 0 only with a quoted official sentence that says no fee is levied; not_found has a NULL amount and a null_reason. A NULL is never coerced to 0, a found amount is never 0 or negative, and a found or none_levied row with no effective_date carries a date_note.
- none_levied (0) holds for three groups only, each with an official quote: City of Gainesville city fees (2024 AHAC report), City of St. Petersburg non-transportation city fees (stpete.org fees page) and Leon County Board of County Commissioners fees (Leon County Property Tax Amendment FAQs, PDF created 2026-08-18: "charges no impact fees", re-read verbatim 2026-10-04 at question 30; docs/plans/detailed/S03-sources.md dates the FAQ 2026-06-02, but the posted PDF cites events of Aug. 4 and Aug. 13, 2026, so the copy read is the August version). Each covers only the levying body named; GRU, St. Petersburg utility and school board fees are not inside these zeros.
- Changed to not_found in the 2026-10-04 review because the 0 rested on inference, not on a quoted sentence: City of Archer city fees (code review plus EDR revenue $0), Alachua and Pinellas school boards (EDR school revenue 0, which reports revenue, not the levy). A not_found row for the Leon County school board was added for the same reason. A total must treat these as unknown, not 0.
- Found rows with effective_date NULL (each with a date_note, none guessed): Miami-Dade fire and police; Broward school (one found group; the High Rise group is not_found since 2026-10-05) and regional parks. Treat a NULL date as unknown, not as current.
- Rows a checker refuted are not_found with the checker finding in note: City of Alachua multifamily water and sewer (0 of 2: charged per meter, no per-unit figure), Waldo all city fees (1 of 2: per-ERU capacity charges set by an unfound resolution), Tallahassee all impact fees (1 of 2) and Tallahassee water and sewer system charges (0 of 2: the 10/1/2023 sheet is out of date under the Code Sec. 21-151 CPI rule).
- NOT FOUND (amount NULL): Gainesville mobility fee (draft only), City of Alachua transportation and parks, Micanopy, La Crosse, Waldo water and sewer capacity amounts, Broward County road impact fee, Miami-Dade school (a compound $612 per unit plus $0.918 per gross sq ft, so no single amount; status was found with NULL amounts until the 2026-10-04 review, now not_found with both rates kept in tiers).
- Zone or district schedules keep the first column of the official table as amount, with every column in tiers: Alachua County mobility West districts ($3.42 per sq ft; East is $1.623), Miami-Dade Context Zone 1 and Park District 1, Orange Urban, Orlando Area 1A Downtown, Hillsborough Urban Zone and Northwest Service Area, Tampa Central Business District, Pinellas Schedule A (non-downtown). A parcel-level fee needs the zone map.
- Size and bedroom tiers use an assumed unit, named in page: sf about 1,500 to 2,499 sq ft (Newberry, Orange <2,000, Orlando 1,201-2,000, Hillsborough school 1,800-2,499 and parks 2,000-2,499, Fort Lauderdale 1,501-2,000, Pinellas 1,501-2,499, Tampa 1,500-2,499); multifamily units under 1,500 sq ft (Newberry), 501-1,000 sq ft (Fort Lauderdale), 900-1,299 sq ft (Hillsborough school), 1,000-1,249 sq ft (Hillsborough parks); Broward bedrooms 4 for sf and 2 or more for multifamily.
- Per-ERC water and sewer charges (High Springs, Hawthorne, City of Alachua, Hillsborough) are per equivalent connection, not per dwelling unit; multifamily ERCs come from flow tables or meter size. Water and sewer rows are utility capital charges, so a total of impact fees only must leave out categories water and sewer. The fee resolver b2p.fees (V13, 2026-11-08; it replaced the parcels view impact_fee_total_sf) does: it sums the categories all_city_impact_fees, all_impact_fees, fire, general_government, general_services, law_enforcement, mobility, other_city_impact_fees, parks, parks_regional, police, public_buildings, school, transportation, transportation_multimodal and transportation_parks_other, and a city or unincorporated area whose only rows of its own are water or sewer counts as not researched. In the real store rebuilt 2026-10-09 the 1,224 Hawthorne parcels (only water and sewer rows of their own) read city impact fees not researched, the High Springs, City of Alachua and Waldo reasons no longer list their utility rows; since V13 no Alachua parcel is fee-complete, since the countywide school row is not_found.
- Effective dates both checkers corrected are applied with the reason in date_note: City of Orlando parks 2024-12-08 (Sec. 56.40; the row said 2024-09-09, the adoption date) and Hillsborough fire 2019-10-01 (county notice; the row said 2022-10-01, the sheet date). Where only one checker disagreed (Hawthorne, Hillsborough school and parks) the row date is kept and the other reading is in date_note. Miami-Dade fire, police and school columns print no date (PDF dated 2024-11-04), so effective_date is NULL.
- St. Petersburg transportation rows are left out on purpose: the city collects the Pinellas countywide multimodal fee (stpete.org, read 2026-10-04), which the Pinellas County countywide rows already hold, so adding them would count the fee twice.
- No adu rows: no source in the research pass gave an ADU-specific fee.
- Housing types (chosen 2026-10-05, fetch.py HOUSING_TYPES): sf: a detached single family house holding one dwelling unit; mf_low: a rental apartment building of 2 floors above ground with 3 or more units, each unit on one floor (a garden or walk-up building); mf_mid: a rental apartment building of 4 to 10 floors above ground, not counting parking levels, with 10 or more units; mf_high: a rental apartment building of 11 or more floors above ground, not counting parking levels, with 10 or more units; adu: an accessory dwelling unit on a single family lot (no row has one yet). A 3-floor apartment building is none of these types, because the schedules split it differently (Orange and Hillsborough: mid-rise 3 to 10 floors; Newberry and Orlando: 1 to 3 floors). A fee row keeps an amount for a type only when its source class covers that building; otherwise the amount is NULL with a null_reason, never the nearest class.
- Multifamily amounts set to NULL in the 2026-10-05 review because the source class does not fit a housing type (the source rates stay in tiers): Miami-Dade mobility and City of Tampa transportation (rise classes with no floor count in the schedule), Broward school (Garden Apartment, Midrise and High Rise are defined by stories in the county code, but no official copy of the definition was read; the High Rise group is now not_found), City of Miami mf_low (classes by units per building, which mf_low does not fix) and Orange school mf_mid and mf_high (high rise needs 7 stories, 70 units per acre and a parking structure, one checker reading Sec. 23-121). Hillsborough County water and sewer mf_low, mf_mid and mf_high were set to NULL in the 2026-10-09 review: a multifamily unit pays the Master-Metered Residential rate only in a master-metered building and the single family rate when the county meters units individually (Resolution R25-111 footnotes 3 and 4), and the housing types do not fix metering.
- Not researched: Miami-Dade water and sewer connection charges; Fort Lauderdale, Orlando, Tampa and St. Petersburg utility charges; Gainesville GRU connection charges; Orange County Utilities capital charges; Pinellas Schedule B (downtown) rows.
- The Alachua County mobility rate and the City of Alachua utility charges rest on a county calculator (an estimate tool) and an OCR read of a scanned ordinance; both are worth a visual check before publication.
- place_geoid is checked only for the Florida 12 prefix, not against county_fips: a Census place GEOID does not encode its county and a place can span counties, so Task 13 must confirm the county when it joins rows to parcels (place inside the parcel county).
- fetch reads fees.yaml and downloads nothing; a request for a county with no rows is refused and the old data is kept.
- source_url is the Alachua County Impact Fee Calculator page (opened 2026-10-05; it says "Capacity Charges calculated are valid for permits submitted on or after March 1, 2026 through February 28, 2027"), the official county page behind the Alachua mobility row. The layer is a hand table of many documents, so each fee row carries its own source_url, page and quote in fees.yaml; no single file holds the whole layer.
- Reuse terms differ by host (see license, read 2026-10-05): the Municode Library footer link 'Terms of use' opens CivicPlus' Terms of Use, which allow non-commercial personal use and prohibit unauthorized reproduction or public exhibition; fees.yaml has 30 lines that cite library.municode.com (counted 2026-10-05). Whether public display of those quotes needs consent is an open item for the user before publication.

## `income-limits-fhfc`

- Not for republication without Florida Housing written consent. Written consent from Florida Housing is required before any public display of these limits (open item for the user, Session 14); until then the table stays in the local data folder.
- The source PDF was 1,195,146 bytes with 68 pages and Last-Modified 2026-05-21 when fetched on 2026-10-04. Its header reads "HUD release 5/1/2026, Effective 5/1/2026, HUD revised AIT limits 5/18/2026, Implement on/before 6/14/2026". It is deleted after conversion. Florida Housing publishes no XLSX of this table (S03-sources.md, 2026-10-04).
- The table header says it covers Florida Housing multifamily rental programs and the CWHIP homeownership program and "Does not pertain to CDBG-DR, HHRP, HOME, NHTF or SHIP" (2026 PDF, read 2026-10-04).
- The PDF notes that under the hold harmless provisions of IRC Section 142(d)(2)(E) a project with a building placed in service before the end of the 45-day transition period uses the greater of the current-year and preceding-year limits; only the 2026 limits are stored, so that rule is not applied.
- Page 1 holds the USDA-eligible rural address limits (per Section 42(i)(8), not applicable to MMRB) under the National Non-Metropolitan median; they belong to no county and are skipped.
- HERA Special Limits rows (categories 25% to 80% marked "- HS", for projects with at least one building placed in service on or before 12/31/2008) are printed for 19 of 67 counties in the 2026 PDF and kept with hera_special true; standard rows are 20% to 140% (17 categories) for every county (counted 2026-10-04).
- hud_area_name is NULL for the 22 counties whose page prints no area name under the county (counted 2026-10-04); a name wrapped over two rows (for example Palm Bay-Melbourne-Titusville MSA) is joined.
- The text is read with pypdf in plain mode; its layout mode ran two neighbouring rents together on 10 rows of the 2026 PDF (pages 8, 20, 23, 33, 43, 48, 54, 57, 61, 66; checked 2026-10-04). The fetch refuses any row without 10 incomes and 6 rents as separate comma-grouped figures, a page without a Florida county name, a county without a median or without its 80% and 120% rows, a county printed twice, and a PDF without all 67 counties; the old data is kept.
- county_fips comes from the Census Florida county code list https://www2.census.gov/geo/docs/reference/codes2020/cou/st12_fl_cou2020.txt (opened 2026-10-04); the PDF spells Saint Johns and Saint Lucie where the Census list has St. Johns and St. Lucie.
- The HUD MTSP FY26 file (https://www.huduser.gov/portal/datasets/mtsp/mtsp26/MTSP-Data-FY26.xlsx, 833,472 bytes, read 2026-10-04 per S03-sources.md) holds only 50% and 60% limits, so it cannot replace this table for 80% and 120%.
- Sample fetch on 2026-10-04 (b2p data fetch income-limits-fhfc --counties 11 into a scratch data folder, since deleted): 1,329 rows, which is 67 counties times 17 standard categories (1,139) plus 190 HERA rows for 19 counties; one effective date, 2026-05-01; snapshot date 2026-05-21 (the PDF Last-Modified); Parquet 77,818 bytes. The Alachua (Gainesville HMFA, median 99,100) 80% and 120% rows matched S03-sources.md exactly. The --counties option is ignored: the table always keeps all 67 counties.

## `millage-dor`

- County rows (kind 'county') come from the 'Millage Rates' sheet of the 2025 Data Book file millage_taxes_levied.xlsx (53,016 bytes, Last-Modified 2025-12-30, 'Data Extract November 2025', opened 2026-10-04). The fetch refuses the file unless it holds all 67 counties and every row adds up (county-wide parts to their subtotal, less than county-wide parts to theirs, the two subtotals to the total, to 4 decimals); all 67 rows added up on 2026-10-04.
- The county total is not the rate any one parcel pays. The sheet says aggregate millage rates are calculated by dividing total taxes levied by the county-wide taxable value, and school millages use the school taxable value. Alachua 2025 total 20.8894 while its TACD totals run from 18.9855 to 25.5196 (2025 Alachua TACD, read 2026-10-04).
- A blank levy cell in the county sheet is kept as null, never 0. The sheet spells Miami-Dade as Dade and marks Orange and Osceola with a footnote digit (Orange1, Osceola1); names are mapped to DOR county numbers 11 to 77.
- Per parcel rates (kind 'tacd') come from the per-county files in the DOR folder 'TACD History/2025 Taxing Authority Code Descriptions', which on 2026-10-04 held 67 files, 66 county files plus '2025 Orange County City TACD.XLSX', in mixed formats (pdf for most, xlsx for Brevard, Broward, Gadsden, Lee, Palm Beach, Sarasota and an Orange County City workbook, xls for Baker and Hernando). Only two layouts are read, the Alachua PDF layout (TAXAUTH, COUNT (RSID), Taxing Authority, millage parts, TOTAL) and the Lee workbook layout (District Code, District Name, Millage); .xls files and other layouts are refused with a message. In a fetch of named counties a refused file stops the fetch (old data kept); in a fetch of every county it is skipped with a warning and that county falls back to its county row. Liberty (co_no 49) had no TACD file there on 2026-10-04, so a fetch of Liberty stops with 'no TACD file for 49 Liberty' and a fetch of every county gives Liberty its county row. Only Alachua was fetched under the data rule.
- The 2025 Alachua TACD PDF (335,203 bytes, opened 2026-10-04) lists 15 codes; 3600 Gainesville totals 22.1474 and 3700 Gainesville 22.2493. Every row's parts must add to its TOTAL to 4 decimals or the fetch stops; all 15 Alachua rows and all 107 Lee rows added up on 2026-10-04.
- components keeps a tacd row's millage parts in published order and component_names names each one. In a PDF each part is named by the column header label it sits under, found from glyph positions (pypdf text pieces plus the font widths), joined to its group heading; the 2025 Alachua PDF (read 2026-10-04) has 13 labels, County Operating, County Children's Trust, County MSTU-Unincorp, County MSTU-Law, County MSTU-Fire, Library Operating, Library Debt, School Required Local, School Discretionary, School Debt, City Operating, WMD Suwannee, WMD Saint Johns, each group heading centered over its labels to 0.3 points. Every part there overlapped exactly one label (by 18.5 points at least) and the nearest other label was 4.2 points away or more; the fetch refuses a part under no label or two, two parts under one label, or a changed header. County MSTU-Law is 3.5678 in codes 0200, 0300, 0400, 0500, 2700, 4600, 9600 and 9700 and absent in the other 7 codes (verified from the PDF positions on 2026-10-04); County MSTU-Unincorp, County MSTU-Fire, Library Debt and School Debt are empty in every 2025 Alachua row. A label names the column, not the levying body, and the names are only checked for the 2025 Alachua layout. In the Lee workbook layout a part is named by its column's authority code and name (rows 1 and 2; the 2025 Lee TACD.xlsx, 24,663 bytes, Last-Modified 2026-02-05, sheet 'Auth Matrix' A1:CK110, read 2026-10-04).
- Numeric codes are zero padded to 4 characters (Lee's 001 becomes 0001). NAL TAX_AUTH_CD equals the TACD code for all 15 Alachua codes (NAL 2026P, checked 2026-10-04); for other counties the match is not verified.
- Roll years differ, the 2025 final TACD and county rates against the 2026 preliminary NAL, so a code created for 2026 falls back to the county row.
- parcel_count is the file's COUNT (RSID) column (Alachua only); it is a count from the 2025 roll, not the NAL row count.
- A fetch for some counties keeps the tacd rows of other counties from the earlier fetch.
- Alachua sample fetch on 2026-10-04 (b2p data fetch millage-dor --counties 11) wrote 82 rows, 67 county rows and 15 Alachua tacd rows, snapshot date 2026-02-05 (the TACD file's Last-Modified), 14,296 bytes of Parquet; TACD for the other 66 counties is NOT DONE, statewide deferred by user decision.
- Reading limits refuse a file rather than guess. TACD PDF at most 100 pages, 5,000,000 units of page content (decoded bytes, font work and one unit for each /XObject entry each time a page or form lists it; at most 1,335,912 in one 2025 file, Collier, measured 2026-10-05), 1,000,000 characters (counted while a page is read, so a page that draws a form XObject again and again stops at the cap), 1,000 form XObject calls (all 58 2025 TACD PDFs make 193 calls, at most 64 in one file, measured 2026-10-05), 4 filters on one stream, refused before it is decoded (pypdf applies every filter a stream lists; all 1,736 streams of the 58 2025 TACD PDFs and the 2026 FHFC PDF list at most 2, measured 2026-10-05), 300 characters per line (every line is checked before any pattern search runs on it) and 30 seconds of reading, checked per PDF operator, between pages, every 4,096 /XObject entries while a page is measured and before pypdf decodes any stream (b2p.pdf_forms), but not inside one decode, pypdf's parse of one page's content stream or its count of the page tree (a review on 2026-10-05 parsed a 4.9 MB stream of '<<' in 22 s, so the worst case is about 30 s plus that parse; the 2025 Alachua PDF had 1 page, 31,844 bytes of page content, 1,485 characters, lines up to 139, and read in 0.02 s); a line that starts with a digit but is not a row or the roll line stops the fetch instead of dropping a code; TACD workbook at most 5,000 rows read over 200 columns (the 2025 Lee sheet is A1:CK110); county sheet read over its first 15 columns and 201 rows; a non-finite or negative number, or one above 1,000 mills (a tax equal to the whole taxable value), is refused, in the workbooks and in the PDF rows; a workbook whose XML parts declare a DTD or an entity is refused before openpyxl parses it (no real workbook part carries one; added after a review on 2026-10-05); cells are counted before openpyxl parses them, and a workbook with a row of more than 1,000 cells, or more than 500,000 cells and shared strings in all, is refused (the 2025 workbooks hold at most 89 cells in a row, Lee, and 129,779 in all, Orange County City, counted 2026-10-05); a cell or shared string with more than 100 elements inside, or more than 200,000 elements of other kinds in all (styles, sheet entries, rows and shared string runs included), is refused (the 2025 workbooks hold at most 15 inside one shared string, the county file, and 58,540 others, Orange County City, counted 2026-10-05). These limits are chosen, not published by DOR.

## `nal-dor`

- Owner and fiduciary name and address columns (OWN_*, FIDU_*) are never written; the physical address (PHY_ADDR1, PHY_CITY, PHY_ZIPCD) is kept.
- On 2026-10-03 the NAL folder held 2026F (8 files) and 2026P (59 files), one zip per county for all 67. Seminole's file is named Seminole 58 Preliminary NAL 2026.zip although Seminole is county 69 (58 is Orange); its CSV NAL69P202601.csv holds CO_NO 69 on all 179,705 rows, so a known county name wins over the number in a file name. The 2026F St. Lucie file is spelled Saint Licie 66 Final NAL 2026.zip and is mapped by its number 66. Every file's CO_NO column must equal the county it was taken for.
- A county missing from the portal is read from a CSV or zip placed in the incoming/nal-dor folder under the data dir (matched by the CO_NO of its first row); otherwise the fetch prints the manual steps and keeps any earlier partition of that county.
- The 2026 Broward file name has no county number (Broward Preliminary NAL 2026.zip); it is mapped to county 16 by name.
- The Alachua 2026P zip was 8,621,291 bytes and held one CSV with 165 columns and 109,378 data rows when opened on 2026-10-03.
- homestead is true when EXMPT_01 is above 0. The Florida DOR 2026 NAL, SDF, NAP Users Guide (Fields 110 to 160, NAL Exemptions table, opened 2026-10-03) defines EXMPT_01 as the value of the homestead exemption, the first $25,000, s. 196.031(1)(a). In the Alachua 2026P file 54,593 of 109,378 rows have EXMPT_01 above 0.
- PARCEL_ID and DOR_UC are kept as text so leading zeros survive the join.
- On 2026-10-03 Alachua had no 2026F file, so its 2026P file (TimeLastModified 2026-07-27) was used. Joined to the 2025 parcel polygons on co_no + parcel_id, 117,398 of 117,543 polygon rows found NAL attributes, 145 did not, and 1,589 NAL rows had no polygon.

## `nal-prior-dor`

- Team lead written OK 2026-11-09 (STATUS Decisions "V15 prior NAL"): one statewide download only, 2023F.zip (listed 872,655,425 bytes), cap 900,000,000 bytes for this fetch only; a listed size other than 872,655,425 is refused. Other years wait for the statewide server (A3). B2P_STATEWIDE is never set.
- The zip (67 county CSVs, member 2023F\NAL_2023_11Alachua_F.csv for Alachua) is checked by b2p.zip_guard, the Alachua member is read from the zip without unpacking anything to disk, and the zip is deleted right after. Only CO_NO 11 rows are kept.
- Columns read: CO_NO, PARCEL_ID, ASMNT_YR, DOR_UC, JV, LND_VAL, LND_SQFOOT, TOT_LVG_AREA, ACT_YR_BLT, EFF_YR_BLT, NO_RES_UNTS, NO_BULDNG, TAX_AUTH_CD, JV_HMSTD, EXEMPTIONS. OWN_*, FIDU_*, S_LEGAL and every address are never read (D-2.3).
- The 2023 layout has no EXMPT_01 column; EXEMPTIONS holds "code;value;code;value..." (for example 01;25000;02;25000). homestead = a pair with code 01 at a pair start and a value above 0 (estimate: layout read from the file, the 2023 users guide not opened): 53,439 of 106,744 Alachua rows. The fetch of 2026-11-09 recorded an earlier, looser pattern in its catalogue details; on these rows both give the same 53,439.
- Fetch of 2026-11-09 (scratch copy of the data folder): 872,655,425 bytes in 4 min 19 s, raw zip sha256 8b2501ee1498cd693acf466a2ad0959857dcfd3d749ce71d7f465d3a0b0e9bba, HTTP Last-Modified 2026-11-03, 106,744 Alachua rows and ids, ASMNT_YR 2023 on every row, sum JV 36,824,872,155; the zip was deleted after reading.
- As-of: the zip member date of the Alachua CSV (2026-10-29 in the 2026-11-03 re-post), the earliest date the file gives; the DOR posting date of the 2023 Final roll before the re-post is NOT FOUND. So the strict D-1.38 rule refuses it for origin 2024, and the labelled path names it (pseudo-out-of-sample).
- Alachua only (CO_NO 11). One data.lock row for the vintage object (source nal-prior-dor-2023f, sha256 of the raw statewide zip).
- Re-read 2026-11-28: DOR moved the staging folder; ~NAL-Temp/NAL answers 404 and ~NAL-Temp2/NAL lists 2002F to 2026S. 2023F.zip there is 872,657,414 bytes (not the approved 872,655,425); its Alachua member is dated 2026-11-14 (was 2026-10-29) and holds 106,745 rows and ids (was 106,744), sum JV 36,825,108,581 (was 36,824,872,155), 53,440 homesteads (was 53,439), read from the member alone by HTTP range requests (13.3 MB), the zip not downloaded. Team lead OK 2026-11-28 ("Yes, accept it"): the re-post replaces the 2026-11-09 file; fetch.py approves 872,657,414 bytes and replaces a lock row holding the superseded sha256 8b2501ee...0b9bba once.

## `nfip-policies`

- Required OpenFEMA notice (terms page, read 2026-11-09): "This product uses the Federal Emergency Management Agency's OpenFEMA API, but is not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or analyses derived from these data after the data have been retrieved from the Agency's website(s)."
- Fields from the data dictionary of the NFIP Redacted Policies v3 data page (https://www.fema.gov/openfema-data-page/nfip-redacted-policies-v3, page last updated October 15, 2026, read 2026-11-09). policyCost is "Calculated in dollars by adding together calculated premium, reserve fund assessment, federal policy fee, and HFIAA surcharge"; policyCount is "Insured units in an active status"; censusGeoid is the 12-character block group code (state FIPS, county FIPS, tract, block group). There is no county field, so the fetch filters censusGeoid ge '<county FIPS>' and lt '<county FIPS + 1>'.
- Window rule (V14b) as fetched, policyEffectiveDate gt as_of minus 365 days and le as_of, and as read, policyTerminationDate gt as_of (policies in force on the as-of date among those that took effect in the year before it). A filter on policyTerminationDate in the API query timed out (HTML error page) on 2026-11-09, so that part runs in the engine.
- occupancyType codes (data dictionary) used by the engine (b2p.insurance), single-family group 1 and 11; multi-unit group 15 (RCBAP, policyCount = insured units) and 16 (one unit in a multi-unit building), a PROXY for apartments. Whole-building codes 2, 3, 12 and 13 carry policyCount 1 per building (data dictionary field policyCount, https://www.fema.gov/api/open/v1/OpenFemaDataSetFields, NfipPolicies v3, read 2026-11-09), so they are not used per unit (team lead, gate round 1, 2026-11-09); 4, 6, 14, 17, 18, 19 are not used.
- Selection bias, NFIP covers only insured buildings, so the average is an estimate of a new building's flood premium, never a measured one.
- Paging, $top 10000 (the OpenFEMA API page maximum, https://www.fema.gov/about/openfema/api, page last updated October 3, 2025, read 2026-11-09) with $skip, ordered by id.

## `oir-premiums`

- Table "Average Premiums Charged for Homeowners and Condominium Unit Owners", Property Insurance Stability Report, July 1, 2026, printed pages 19 to 21 (the design cites p.20; the Alachua row is on printed page 19). OIR text there, the average premium including wind is the total premium with wind coverage divided by the policies in force with wind coverage per county, Market Intelligence Report data as of March 31, 2026; "N/A" means no policies in force.
- The engine reads ho_avg_incl_wind (homeowners, traditional policies including wind) per dwelling as the wind and property part of annual insurance; it is a PROXY for every option (an average of the existing insured stock, and a homeowners policy for apartment units), swept by wind_insurance_multiplier (estimate).
- Fetch-only (R-3.15), the PDF and the derived table stay in the data folder; no OIR number is written to any repository file.
- The parser needs all 67 county rows of the state pack in the table, else the fetch fails (wind stays NOT FOUND).

## `parcels-fgio`

- Read from the parcels-fgio-rest layer (the same FGIO layer paged over REST, fetched first for a county it lacks) when B2P_FGIO_GDB is not set (A1-4, V25 row 18); with B2P_FGIO_GDB set, read from that File Geodatabase (B2P_FGIO_LAYER names the layer, default CADASTRAL_DOR). On real Alachua (REST snapshot 2026-11-16) the two paths gave the same 108,929 parcel ids with lot areas within 3e-10 relative and the same points; 9 ids were only in the geodatabase (another vintage).
- The native projection is EPSG:6439 (NAD83(2011) / Florida GDL Albers, metres); lot_area_m2 is computed in that projection, in square metres.
- The centroid lon and lat are reprojected to EPSG:4269 (NAD83 geographic degrees); the polygon geometry stays in the native projection.
- The FGIO FeatureServer layer CADASTRAL_DOR held 10,950,718 features, 118,535 of them in Alachua (CO_NO 11), when opened on 2026-10-03.
- The license text is a public records disclaimer; the Department does not generate or maintain the data, which each county property appraiser owns and maintains.
- lon and lat are the parcel centroid, or a point inside the parcel (GEOS point on surface) when the centroid falls outside it, as for U-shaped or multipart parcels; for a merged parcel both come from the union of its pieces.
- Without the NADCON5 grid file, PROJ converts NAD83(2011) to NAD83 with a null shift (EPSG operation NAD83 to NAD83(2011) (1), stated accuracy 1 m), so lon and lat are NAD83(2011) values labelled EPSG:4269.
- Invalid polygons are repaired with GEOS make_valid to compute lot_area_m2, the point and any union; a one-row parcel stores its source shape without Z and M. A parcel without any shape keeps null area, point and geometry.
- In the 2025 File Geodatabase CO_NO is a double, PARCEL_ID is text and the shapes are Measured 3D MultiPolygons; Z and M are dropped. A non-text PARCEL_ID field is refused so leading zeros are never lost.
- Merge rule. The source stores some parcels as several polygon rows with the same PARCEL_ID, so rows are grouped by CO_NO and PARCEL_ID into one row per parcel. The stored geometry is the union of the repaired pieces (a MultiPolygon), lot_area_m2 is the area of that union so a stacked copy is not counted twice, and polygon_rows says how many source rows were merged (1 when nothing was merged). A row without a PARCEL_ID is never merged.
- The 2025 File Geodatabase read on 2026-10-03 held 117,543 Alachua (CO_NO 11) rows with 107,934 distinct PARCEL_ID values; 7,906 ids repeat across 17,515 rows (at most 51 rows for one id) and are merged, giving 107,934 parcels.
- Each county is read with a CO_NO filter; the File Geodatabase has no index on CO_NO, so every county read scans the whole layer.
- Each part.parquet carries GeoParquet 1.1 metadata naming the native CRS as PROJJSON; the files are zstd compressed.
- The snapshot date is the modification date of the .gdb folder (2025-12-30 for the copy read on 2026-10-03), not a publication date stated by FGIO.
- Reading the 2025 File Geodatabase, GDAL warns that Measured shapes are read as MultiPolygon Z and that a polygon with more than 100 parts is slow to organize; neither changes the output.

## `parcels-fgio-rest`

- The layer is CADASTRAL_DOR of the FGIO item Florida Statewide Parcels (ArcGIS Online item efa909d6b1c841d298b0a649e7f71cf2, owner FloridaGIO), read 2026-11-08; the item page is https://geodata.floridagio.gov/datasets/FGIO::florida-statewide-parcels/about.
- One row per FeatureServer feature (one source polygon row); rows sharing a PARCEL_ID are not merged here, unlike parcels-fgio. objectid is the layer's OBJECTID.
- Only OBJECTID, CO_NO and PARCEL_ID are asked for (outFields allowlist); an answer carrying any other field, such as owner names or addresses, is refused.
- Geometry is asked in EPSG:6439 (outSR 6439), quantized upperLeft at 0.0001 m, the layer's own grid; a pbf fetch differed from an unquantized JSON fetch by at most the number measured in the V11b report.
- Shapes are stored as answered, as MultiPolygon WKB without Z or M; rings are grouped by orientation (Esri outer rings run clockwise) and are not repaired.
- The snapshot date is the FeatureServer layer's lastEditDate (UTC), not a publication date.
- The fetch pages by OBJECTID ranges planned from returnIdsOnly; it resumes from a checkpoint in data/tmp/arcgis-pbf after a stop. Other counties need B2P_STATEWIDE=1 on the statewide server (rule A3).

## `parcels-mapdata-dor`

- Parcel Shapefiles Readme (https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/Map%20Data/parcel%20shapefiles%20readme.pdf, 93,412 bytes, Last-Modified 2026-02-10, read 2026-11-08): PTO collects county GIS parcel shapefiles every April, "County parcel shapefiles are due to be delivered to PTO by April 1 each year", and PIN files hold FID, Shape and PARCELNO only, joined to NAL PARCEL_ID.
- The as-of date of a vintage is the later of the dbf header date (its last update, bytes 1 to 3) and the zip entry date of the .dbf, both written by the county export; the portal listing date and the Last-Modified header (2022-09 to 2022-11 for the 2014F to 2022F files, a portal upload) are kept as text only and never used. Neither readable gives NOT FOUND.
- Only PARCELNO and the shape are read (columns allowlist); every other dbf field is listed in the catalogue as seen and dropped, so no owner field can be kept (D-2.3).
- Geometry is the WKB GDAL reads from the shapefile, in the file's own CRS (its .prj; NAD83 State Plane Florida North, US feet, in the Alachua files checked 2026-11-08), not reprojected and not repaired; Z is dropped (2D), and the geometry type the file states (Polygon Z for 2016F to 2024F) is kept in the catalogue. One row per shapefile record (fid); rows sharing a PARCELNO are not merged.
- Alachua only (CO_NO 11); no other county's file is ever asked for, not even with B2P_STATEWIDE=1 (team lead approval TL10 part 1, 2026-11-08). A file listed over 100,000,000 bytes is not downloaded and is listed as skipped (the approval says ask first); the 2014F Alachua_pin.zip was listed at 678,994,212 bytes on 2026-11-08.
- A vintage whose file is not in its folder is listed as skipped, NOT FOUND, and no other vintage stands in. B2P_MAPDATA_VINTAGES (comma list like 2019F,2020F) narrows the vintages fetched.
- Each vintage has its own data.lock row (source parcels-mapdata-dor-<yyyy>f) with the file URL, the raw zip sha256 and the as-of date; a re-fetch whose zip sha256 differs from the locked one stops the whole fetch and writes no row.
- V11b fetch on 2026-11-08 (b2p data fetch parcels-mapdata-dor --counties 11 into a scratch copy of the data folder): 10 vintages 2015F to 2024F, 1,146,263 rows, 64 s; per vintage rows, distinct PARCELNO, zip bytes, raw sha256 and as-of date are in docs/data.md and in data.lock (sources parcels-mapdata-dor-2015f to -2024f). 2014F was not fetched (over the 100 MB cap). Every dbf held PARCELNO only, so no field was dropped.
- PARCELNO formats differ by vintage and are kept as written, never rewritten: 2015F writes 10864 031 000 (spaces; 109,598 rows) and 0 (9,400 rows), 2016F to 2024F write 07702-000-000. In 2015F, 101,315 of 101,419 distinct 13-character ids match a 2016F id once spaces become dashes (measured 2026-11-08; V15 decides any such rule). A few ids per vintage have another shape (for example the text Null, 015827-004-000, 02963-010-000.), and 0 to 26 rows per vintage have no PARCELNO.
- Rows with no shape: 2016F 259, 2017F 274, 2018F 722, 2019F 4, 2020F 17, 2021F 1, 2022F 2, 2023F 2, 2024F 2, 2015F 0 (kept as null geometry).
- 2024F PARCELNO join, distinct ids (measured 2026-11-08): 107,119 of 107,855 match parcels-fgio-rest PARCEL_ID (layer lastEditDate 2026-10-23), 107,126 match NAL 2026P PARCEL_ID, 107,240 match parcels-fgio; the formats are the same (00002-000-000).

## `permits-bps`

- Source files are https://www2.census.gov/econ/bps/County/co2015a.txt to co2025a.txt (11 files, 366,773 to 375,314 bytes each, every one HTTP 200 with 67 Florida county rows of 30 fields when read on 2026-10-04); they are deleted after conversion.
- period (V20-vac, 2026-11-22) is 'annual' on every row: each row comes from an annual county file co{YYYY}a.txt, a whole calendar year. b2p.ceiling counts a year in the D-1.14 demand-ceiling floor only when all its rows are annual, so a monthly or year-to-date file could never enter the window.
- Annual files only. The session file asks for monthly permits, but the monthly county files leave out counties that do not report that month: co1806c.txt held 26 Florida counties and no Alachua row, co2206c.txt held all 67 (read 2026-10-04). Monthly series: NOT DONE.
- bldgs and units are the "Estimates with Imputation" columns (fields 7 to 18), which the layout document https://www2.census.gov/econ/bps/Documentation/cntyasc.pdf (dated 2022-02-09, read 2026-10-04) says "includes reported data for monthly respondents and imputed data for nonrespondents"; bldgs_reported and units_reported are the "Reported Only" columns (fields 19 to 30), "includes only reported data for respondents".
- Scope per the same document: "building permit statistics on new privately-owned residential construction", "the County totals for all counties in which permit offices are requested to report". By that wording publicly owned construction and work that is not new construction are not counted.
- Valuation (the Value columns) is left out of this layer; construction-cost-bps carries it.
- Structure types are the document's codes 101 (1-unit), 103 (2-units), 104 (3-4 units) and 105 (5+ units); there is no separate ADU type.
- Alachua (12001) units, imputed, read from the files on 2026-10-04: 2024 1-unit 822, 2-units 6, 3-4 units 0, 5+ units 922; 2025 1-unit 689, 2-units 10, 3-4 units 8, 5+ units 2,629.
- The 2015 and 2016 files use Windows line endings; 2017 onward use Unix line endings; the header rows are otherwise identical.
- Status is connected because the one file holds all 67 Florida counties; the --counties option does not narrow it.

## `places-census`

- The source zip covers Florida places (7,068,141 bytes, Last-Modified 2025-09-22 when checked on 2026-10-03); it is deleted after conversion.
- Only incorporated municipalities are kept, by the rule CLASSFP starts with C and is not C9. Census class codes (https://www.census.gov/library/reference/code-lists/class-codes.html, read 2026-10-03) mark incorporated places with C codes, C9 as an inactive or nonfunctioning incorporated place, census designated places with U codes and military installations with M2; C8, the balance of a consolidated city, is kept.
- Geometry is in EPSG:4269 (NAD83 geographic degrees).
- A parcel whose centroid lies outside every municipality gets an empty place code (unincorporated).
- The 2025 file fetched on 2026-10-03 kept 411 incorporated places. In the Alachua sample run 9 of them (Gainesville, Alachua, Newberry, High Springs, Hawthorne, Archer, Waldo, Micanopy, La Crosse) hold parcel points and 53,862 of 117,543 parcel rows lie outside every place.

## `property-insurance`

- No statewide parcel-level insurance source chosen yet.

## `rents-acs`

- Sources: https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b25031.dat (38,058,191 bytes) and https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b25111.dat (59,772,844 bytes; Last-Modified 2026-01-29), both nationwide, pipe-delimited, header row first, sorted by GEO_ID, checked 2026-11-07. Only the county lines are read, with HTTP Range requests (b2p.acs_summary binary search); a server that ignores Range is refused, so the whole file is never downloaded (team lead rule A3). fetch_requests and fetch_bytes record the requests and body bytes of the fetch that wrote each row. County line GEO_ID is 0500000US plus the 5-digit county FIPS.
- Cell labels from the official table shells https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/documentation/ACS20245YR_Table_Shells.txt (Last-Modified 2026-01-22, read 2026-11-07), universe 'Renter-occupied housing units paying cash rent': B25031 'Median Gross Rent by Bedrooms' 001 'Total:', 002 'No bedroom', 003 '1 bedroom', 004 '2 bedrooms', 005 '3 bedrooms', 006 '4 bedrooms', 007 '5 or more bedrooms'; B25111 'Median Gross Rent by Year Structure Built' 001 'Total:', 002 'Built 2020 or later', 003 'Built 2010 to 2019', 004 'Built 2000 to 2009', 005 'Built 1990 to 1999', 006 'Built 1980 to 1989', 007 'Built 1970 to 1979', 008 'Built 1960 to 1969', 009 'Built 1950 to 1959', 010 'Built 1940 to 1949', 011 'Built 1939 or earlier'. Columns bNNNNN_eXXX are estimates and bNNNNN_mXXX margins of error (ACS margins are 90% intervals); whole US dollars per month.
- V20-vac (D-1.14 demand ceiling, team lead approval 2026-11-22): the same keyless summary-file folder, files acsdt5y2024-b25002.dat (23,400,695 bytes, Last-Modified 2026-01-29), acsdt5y2024-b25004.dat (35,329,608 bytes), acsdt5y2024-b26001.dat (7,328,564 bytes) and acsdt5y2024-b01003.dat (18,313,708 bytes), checked 2026-11-22; county lines only, by HTTP Range. Cell labels from the same table shells (Last-Modified 2026-01-22, read 2026-11-22): B25002 'Occupancy Status' (universe Housing units) 001 'Total:', 002 'Occupied', 003 'Vacant'; B25004 'Vacancy Status' (universe Vacant housing units) 001 'Total:', 002 'For rent', 003 'Rented, not occupied', 004 'For sale only', 005 'Sold, not occupied', 006 'For seasonal, recreational, or occasional use', 007 'For migrant workers', 008 'Other vacant'; B26001 'Group Quarters Population' (universe Population in group quarters) 001 'Total:'; B01003 'Total Population' 001 'Total'. b2p.ceiling reads v = (B25004_002 + 003 + 004 + 005) / (B25002_002 + that sum) and the GQ share B26001_001 / B01003_001 (D-1.14).
- Bedroom mapping (sourced, A54): rent_0br to rent_4br are B25031 cells 002 to 006 (no bedroom, 1, 2, 3, 4 bedrooms) with their margins in rent_Nbr_moe; rent_source is 'acs_b25031'. No bedroom split is estimated.
- Jam values are never numbers: -666666666, -999999999, -888888888 (estimates) and -222222222, -333333333, -555555555 (margins) become NULL with the meaning from 'Notes on ACS Estimate and Annotation Values' (https://www.census.gov/data/developers/data-sets/acs-1year/notes-on-acs-estimate-and-annotation-values.html, read 2026-11-07); any other negative cell is NULL too. An estimate whose margin is -333333333 is an open-ended interval bound (for example 3,500+), not a median, so it is NULL as well. cell_notes lists every NULL cell with its reason; rent_reason lists the NULL bedroom cells; a NULL rent reaches the pro forma as a missing input, never a substitute value.
- New-build premium (A53): premium_new_build = B25111_E002 / B25111_E001 - 1 (median gross rent of units built 2020 or later over all units). premium_low and premium_high are that value minus and plus MOE(R) = sqrt(M002^2 + R^2 x M001^2) / E001, the ratio formula of 'Understanding and Using American Community Survey Data: What All Data Users Need to Know' (Census Bureau, 2020), chapter 8 (https://www.census.gov/content/dam/Census/library/publications/2020/acs/acs_general_handbook_2020_ch08.pdf); the formula is for ratios of estimates and is applied to a ratio of medians as an approximation (estimate). A NULL E001 or E002 gives a NULL premium with premium_reason, never a made-up number.
- Vintage: ACS 5-year 2020-2024 (the 2024 5-year release); every row says vintage '2020-2024'. 5-year medians describe the five-year period, not 2024 alone, in 2024 inflation-adjusted dollars per the ACS 5-year convention (not re-checked on a Census page in V12: NOT VERIFIED).

## `roads-tiger`

- Walk network rule (06-DESIGN D-1.29): every TIGER/Line road segment except MTFCC S1100 (Primary Road, limited access) and S1630 (Ramp). Segments are kept whole; no sidewalk, crossing or path data is used, so the network is the road centre lines.
- County line buffer (FI-10): the county partition co_no=NN holds the county's own roads file plus the segments of every neighbouring county file that lie within 805 m of the county polygon (counties-census, measured in the state metric CRS EPSG:6439). Neighbours are the counties whose polygon meets that 805 m buffer; for Alachua they are 12007, 12019, 12023, 12041, 12075, 12083, 12107 and 12125, the eight files of the team lead approval. A segment in two county files (same LINEARID) is kept once, the county's own row first. source_fips names the file a segment came from.
- Data rule (A3): only Alachua (12001) and its eight neighbour files are fetched on this machine; raw zips are deleted after conversion. The fetch needs the counties-census layer for the county polygons.
- Geometry is WKB in EPSG:4269 (NAD83 geographic degrees), as the TIGER/Line file gives it; b2p.walknet projects it to the state metric CRS.
- Buffer reach (FI-10): the approved buffer is 805 m (team lead Decisions row "V22 roads (A3 exception)"), so every network distance up to 805 m is exact near a county line; a distance between 805 m and 1 mile (1,609.344 m) near a line can miss a stop across it or overstate the distance, because the path may leave the buffered roads.
- Snapping (06-DESIGN D-1.29): parcel points and stops snap to the nearest graph vertex, not onto a segment, so a distance is never below the straight line and can exceed the true walk by up to the two snap legs.
- Neighbour files for Alachua: https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_12007_roads.zip, https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_12019_roads.zip, https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_12023_roads.zip, https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_12041_roads.zip, https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_12075_roads.zip, https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_12083_roads.zip, https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_12107_roads.zip, https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_12125_roads.zip.
- V22 fetch on 2026-11-08, b2p data fetch roads-tiger --counties 11 into a worktree-local data dir: the nine zips answered with Last-Modified 2025-09-22 at the latest. Kept per file (MTFCC S1100 and S1630 dropped counts are of the whole file): 12001 16,044 (dropped S1100 2, S1630 83); 12007 146 (S1630 11); 12019 10; 12023 61 (S1100 4); 12041 68; 12075 68; 12083 276 (S1100 4, S1630 1); 12107 79; 12125 111. 47 neighbour rows repeat an Alachua LINEARID and are kept once, so co_no=11 holds 16,816 segments (16,044 Alachua, 772 neighbour). data.lock row roads-tiger 12001 (permissive): 16,816 rows, sha256 a516ed7ef9e5d6187753ad8cda021e14ee8eb402ec09746eb30532543aa9a781.

## `sdf-dor`

- Fields and qualification codes from the Florida DOR 2026 NAL, SDF, NAP Users Guide (https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/User%20Guides/2026%20Users%20guide%20and%20quick%20reference/2026_NAL_SDF_NAP_Users_Guide.pdf, opened 2026-11-09), Section 2 fields 1 to 23 and the Sale Qualification Codes table (Section 1 field 55 QUAL_CD1, printed pages 17-18). Codes 01 and 02 are "Real property transfers qualified and included in sales ratio analysis"; the engine uses only those two.
- The SDF holds only parcels that transferred during the year before the January 1 assessment date and sales after it up to the submission date (users guide Section 2 note). It exists on the portal for 2026 only (D-1.38), so backtest origins using it are pseudo-out-of-sample.
- Book, page and clerk numbers (OR_BOOK, OR_PAGE, CLERK_NO) are never written.
- On 2026-11-09 the 2026F folder listed Alachua 11 Final SDF 2026.zip, 407,513 bytes, TimeLastModified 2026-10-16T18:25:14Z.

## `transit-gtfs`

- Only Alachua (DOR county 11) has a listed feed, the Gainesville Regional Transit System (RTS) Fall 2026 GTFS zip linked from https://go-rts.com/rts-data/ (845,201 bytes, Last-Modified 2026-08-24, feed_info.txt feed_start_date 20260817 and feed_end_date 20270502, 972 rows in stops.txt, agency_id 4030, opened 2026-10-04). Other counties are not fetched under the Alachua-only data rule; statewide deferred by user decision.
- Mobility Database feed mdb-2412 (https://files.mobilitydatabase.org/mdb-2412/latest.zip) is inactive and still served Spring 2025 on 2026-10-04, so the RTS website zip is used instead.
- Only stops and platforms (GTFS location_type 0 or empty) are kept; stations, entrances, generic nodes and boarding areas are dropped (GTFS Schedule reference, https://gtfs.org/documentation/schedule/reference/, read 2026-10-04). In the RTS Fall 2026 feed all 972 stops.txt rows are location_type 0.
- Stops are not clipped to the county boundary; every stop of a county's feeds is kept so parcels near the county line see stops across it.
- A feed that fails to download or parse is printed by the fetch and must be listed here; the layer then stays partial. When every feed of a requested county fails the fetch raises and the old data is kept. No feed failed on the 2026-10-04 sample fetch.
- The fetch reads stops.txt row by row and refuses a feed past chosen caps of 100,000 stops.txt rows, 20,000,000 bytes for stops.txt, 1,000,000 bytes for feed_info.txt, 100 header columns in stops.txt or feed_info.txt (checked before any row is read) and 100,000,000 bytes for the whole zip unpacked. The RTS Fall 2026 zip unpacks to 7,477,081 bytes with a 106,795-byte stops.txt of 14 columns and an 8-column feed_info.txt (measured 2026-10-05).
- feed_start and feed_end come from feed_info.txt, which the GTFS reference calls recommended, not required; they are NULL for a feed without it.
- The 1 mile distance threshold of the join rule is the session plan value, not a statutory figure.
- GTFS coordinates are WGS84 decimal degrees; the parcel join reprojects them to EPSG:6439 meters.
- Alachua sample fetch on 2026-10-04, b2p data fetch transit-gtfs --counties 11 into a scratch data dir since deleted, wrote 972 stops written, all distinct stop_id, lat 29.600168 to 29.715036, lon -82.492428 to -82.263966, snapshot date 2026-08-24 (the zip Last-Modified), 0.74 s wall time, 38,932-byte co_no=11/part.parquet; status partial, 1 of 67 counties (11).
- Bus headway (D-1.37 (b)) needs a GTFS licence that allows derived use; layers/transit-gtfs/licences.yaml (read by b2p.gtfs_licences) lists every agency checked for Alachua with its licence quote, class and derived_use_allowed. No Alachua feed has derived_use_allowed true (RTS is unknown and fetch-only: the team lead ruled on 2026-11-07, STATUS Decisions row "RTS GTFS licence", that the stricter go-rts.com terms win over the portal "Public Domain" listing), so Alachua runs on rail stations only and its figure carries "major stops: rail only, bus headway not licensed".
- V11a fetch on 2026-11-07, b2p data fetch transit-gtfs --counties 11 into a worktree-local data dir, wrote the data.lock row transit-gtfs 12001 (fetch-only, real Alachua): 972 rows, 972 distinct stop_id, last edit date 2026-08-24, Parquet snapshot sha256 b4653de3d01e7fa9a1b86521efcc48b67a991ab518f84899cc199ec830748c74. The feed zip answered HTTP 200 with 845,201 bytes that day.
- Intercity feeds measured on 2026-11-07 by python -m b2p.gtfs_licences measure (zip deleted after; boarding stops counted inside the TIGERweb Alachua box, lon -82.658554 to -82.049052, lat 29.417057 to 29.945254, which also holds slivers of neighbouring counties). Flix North America (FlixBus and Greyhound) https://gtfs.gis.flix.tech/gtfs_generic_us.zip, 7,420,375 bytes, Last-Modified 2026-11-04, sha256 8c37fe07f1dd4de16e3b35b2534e0e873a68666d5e8ffd762e7aa957aac8924b, 1,026 boarding stops, 3 in the box. Megabus US 9,948,068 bytes, Last-Modified 2026-10-29, 998 stops, 0 in the box. Groome 1,391,504 bytes, Last-Modified 2021-12-14, 173 stops, 0 in the box. Megabus and Groome do not serve Alachua and are not locked. Polygon check on 2026-11-07 (one-off, same zip sha256): the 3 Flix box stops (High Springs 29.875599, -82.539515; Gainesville 29.646058, -82.322683; Gainesville Bus Stop 29.709902, -82.355887) all lie inside the Census TIGER 2025 Alachua county polygon (GEOID 12001, geo/fl/tl_2025_county.parquet), so 3 is the exact Alachua count; the code still counts by box (an upper bound for other feeds).
- The Flix feed is lock-only (D-2.3, unlicensed GTFS, never shipped). Its lock licence text was reviewed as fetch-only by the team lead (STATUS Decisions row "V11a licence classes", 2026-11-07), and python -m b2p.gtfs_licences lock --county 11 wrote the data.lock row transit-gtfs-flix-us 12001 on 2026-11-07 (zip sha256 8c37fe07f1dd4de16e3b35b2534e0e873a68666d5e8ffd762e7aa957aac8924b, 3 stops). Amtrak (18,624,370 bytes by HEAD on 2026-11-05) is listed but not fetched.

## `transit-ntad`

- Only the NTAD ArcGIS Online item 959b4adc3ff94bc6a46f2c1d515d09aa (https://www.arcgis.com/home/item.html?id=959b4adc3ff94bc6a46f2c1d515d09aa), CC-BY-3.0 US, is read; the CC-BY-NC bus atlas items are never used (06-DESIGN D-1.29). The license text names the item by its first eight characters (959b4adc) because the data.lock row stores that reviewed text unchanged.
- Query: every stop whose point meets the box of the county polygon buffered by 805 m (FI-10), envelope in EPSG:4326, paged with resultOffset at the layer maxRecordCount. Stops are not clipped to the county, so a stop just across the line counts.
- stop_type_text is kept exactly as the layer gives it; on 2026-11-08 its Alachua values were the text "Bus" with literal double quotes and blanks. lon and lat are the point geometry (outSR 4326); stop_lat and stop_lon are the layer fields as given.
- Snapshot date: the layer editingInfo lastEditDate, else the latest download_date (the day BTS read an agency feed).
- V22 fetch on 2026-11-08, b2p data fetch transit-ntad --counties 11 into a worktree-local data dir: 979 stops in the box lon -82.666873 to -82.040723, lat 29.409807 to 29.952479 (Alachua plus 805 m); stop_type_text "Bus" (with the quotes) 975 and blank 4; feed_id 40030_1 971, 40920_1 6, 40040_1 2; layer lastEditDate 2026-10-16 (latest download_date 2026-09-23). data.lock row transit-ntad 12001 (attribution): 979 rows, sha256 53f7289380f18128453376a86b4943da21c91258ac065be3d8e865bf948e0538.

## `zoning-proxy`

- Proxy only: Rule 12D-8.008(2)(a), F.A.C. (https://www.flrules.org/gateway/ruleNo.asp?id=12D-8.008, read 2026-10-04) says of the DOR use code: "This use will not always be the use for which the property is zoned or the use for which the improvements were designed". Future land use is a plan category, not a zone. No published DOR or FLU to zoning crosswalk was found.
- Every class and confidence in lookup.yaml is the builder's judgment, not measured; Session 06 proxy accuracy against zoning-verified (Alachua) is the first calibration. The parcels view says so on every proxy row (zoning_reason 'proxy: confidence is a lookup judgment, not measured; basis <basis>'). Measured on the real store rebuilt 2026-10-05 (Alachua, verified class not other), the proxy class matched the verified class for 0.736 of 67,187 parcels with basis use_code, 0.737 of 17,890 with basis flu and 0.006 of 178 with basis use_code_fallback; the 133 proxy rows of the view still carry their lookup confidence (0.3 to 0.8).
- The proxy never assigns two_family; the DOR guide has no duplex code (008 is "Multi-family - fewer than 10 units") and no FLU_L2 code separates duplexes.
- Source (A1-4, V11a 2026-11-07): the FLU_L2_2020 FeatureServer on services.arcgis.com answers HTTP 200 with error 499 "Token Required" (re-read 2026-11-07), so the fetch reads the keyless UF GeoPlan MapServer of the same layer (service description "ETDM service group tests", so it may move). The MapServer states no last edit date; the snapshot is dated by the FGDL pubdate 2022-04-27 only while the statewide count is 322,596 (FGDL ptvctcnt), else the fetch is refused. Alachua rows carry FLUHORIZON 2030 and latest UPDATEDAY 2019-10-27. Alachua County's own FluCountyWidePublic layer (5,973 features, edited 2026-08-26) is newer but uses local codes, has no licence text and is not used.
- The MapServer holds 322,596 polygons statewide and 4,370 with COUNTY 'ALACHUA' (counts read 2026-11-07). The old FeatureServer held 303,235 and 4,243 (read 2026-10-04).
- The service stores the Federal code as FED; the FGDL metadata XML lists the same definition under FEDERAL. RES is YES or null in the service (no NO values on 2026-10-04).
- Five COUNTY values name several counties (for example 'GILCHRIST, LEVY', 'FLAGLER, VOLUSIA'), so the where clause is COUNTY LIKE '%NAME%'; no county name is part of another. Such a polygon is written to every county it names.
- Polygons are kept in EPSG:4326 lon/lat as served (the layer's own reference is EPSG:3087). Overlapping or shared-edge polygons are resolved at join time by lowest objectid.
- 11 of the 4,243 Alachua polygons are not valid geometries (shapely is_valid, sample fetch 2026-10-04); the fetch stores them repaired by shapely make_valid (linework method) in a child process stopped after 30 s or once it holds over 1,000,000,000 bytes of memory, and the parcel join refuses an invalid stored shape.
- Data rule (2026-10-04): only Alachua (CO_NO 11) is fetched; the statewide fetch is coded but not run (statewide deferred by user decision).

## `zoning-rules`

- setbacks bound the footprint only where they are known (V11e, County Sec. 407.02(a)): the front, side and rear setbacks of the parcel's own district (a conditional text gives its smallest stated value; a text measured from the curb gives none) and the lot width and depth (parcel joins, minimum rotated rectangle of the polygon) bound the footprint with lot coverage; elsewhere units are bound by the per-lot cap, density, lot coverage x stories and the option maximum, as in V11d. ADU footprints take no setback.
- source_url names the hand table layers/zoning-rules/rules.yaml itself (team lead, 2026-11-07), because the layer is read from ten jurisdictions' codes, not one page. Jurisdictions and their code hosts: 0100 Alachua County (unincorporated), 0101 City of Alachua, 0102 Archer, 0103 Gainesville, 0104 Hawthorne, 0105 High Springs, 0106 La Crosse, 0107 Micanopy, 0108 Newberry, 0109 Waldo; codes on library.municode.com, Micanopy on its CivicPlus site and Waldo on municipalcodeonline.com. Every rules row keeps its own ordinance section, URL and access date.
- Alachua only (CO_NO 11): the county and its nine cities, 124 districts x 16 fields: 13 from the V11a-prep research (2026-11-05, prep_line is the CSV line of docs/reports/v2/V11a-prep/zoning-adu-parking.csv) and 3 from V11c (2026-11-10: max_units_by_right, lot_coverage_max, approval_by_right, read from Municode for 17 picked districts). A request for any other county is refused.
- Status rules (D-1.40): cited has value, ordinance section, URL and access date; NOT FOUND has no value and a reason. A NOT FOUND value falls back to the FLU_L2-band PROXY, labelled estimate ("today's zoning NOT FOUND for <jurisdiction>: PROXY"). A NOT FOUND adu_status reads as unknown and runs as the two-arm switch of D-1.40.
- ADU status is one of allowed, allowed with limits, not allowed, unknown, and only from a found ordinance. La Crosse has no code online, so its adu_status is NOT FOUND (unknown).
- Parking (D-1.22): Gainesville's 0 minimum holds for Gainesville only (Sec. 30-7.5 A) and not for transects U5 to U7, which keep 1 per 3 bedrooms (Sec. 30-4.15 A).
- Not re-opened 2026-11-07: the six lead-corrected rows (prep lines 713, 714, 886 to 889) and 17 of the 18 CANDIDATE rows cite library.municode.com or municipalcodeonline.com, which answered HTTP 403 (Municode) to the guarded script fetch, and no browser session was available; the prep citation is kept and each CANDIDATE row stays NOT FOUND. The La Crosse density row was re-opened (FLU map legend) and stays NOT FOUND (plan caps, not zoning values).
- Join to zoning-verified: 104 of 169 zoning-verified ZONECODEs have a rules row (counted 2026-11-07); commercial, industrial and public districts were not researched, and 25 researched districts have no polygon code in the layer (for example Gainesville U1, Newberry RMH-1).
- Each jurisdiction's zoning map layer (maps.alachuacounty.us Hosted Zoning<city> FeatureServer) has empty licence fields, class unknown, lock-only.
- fetch reads rules.yaml and downloads nothing.

## `zoning-verified`

- Data rule (user decision 2026-10-04): only Alachua (DOR CO_NO 11) is fetched. The endpoints for Miami-Dade, Broward, Orange, Hillsborough, Pinellas and Leon are recorded in fetch.py from S03-sources.md and are not fetched; a request for those counties or a statewide request is refused. NOT DONE: statewide deferred by user decision.
- Pinellas: no single endpoint URL is recorded in S03-sources.md (county plus 10 county-hosted city views plus four city services, about 82% of area); NOT FOUND as one URL.
- zclass comes from layers/zoning-verified/classes.yaml: all 169 distinct non-null Alachua ZONECODE values (read from the layer on 2026-10-04 by a group-by query) map to one of single_family, two_family, multifamily, mixed, commercial, industrial, agricultural, other, each citing a verbatim passage with its URL. 157 codes cite the adopting zoning code; the nine Waldo codes (0109AG, 0109CC, 0109COMM, 0109LIND, 0109PUB, 0109REC, 0109RESLOW, 0109RESMED, 0109W301) cite the Waldo Comprehensive Plan Future Land Use Element file instead, and three codes (0000ND, 0103RH1, 0103RH2) cite the layer's ZONEDEFIN name. The source of each passage is flagged adopting_code true or false in classes.yaml. Counts by class (2026-10-09, after 0101PD-COMM, 0103RH1 and 0103RH2 moved to other): single_family 35, commercial 31, other 29, mixed 27, industrial 19, multifamily 17, agricultural 10, two_family 1. A new code not in the table makes the fetch fail; the old data is kept.
- Only one district is two_family: Gainesville RC (Table V-4 note 1, no more than two dwelling units per building). Mobile home districts are single_family because their texts say single-family or one-family dwellings.
- Waldo regulates by Future Land Use district (Waldo LDC Article 2, Sec. 2.01.02), not by zoning. The Future Land Use Element was found on 2026-10-05 in the city site media library: https://waldo-fl.com/wp-content/uploads/Waldo-Comprehensive-Plan-Final-2009.pdf (file named Final 2009, server Last-Modified 2020-11-23, FLU Element Policy I.1.3; it is not linked from https://waldo-fl.com/comprehensive-plan/). Residential Low Density and Residential Medium Density are single_family (each "allows single-family dwelling units"), Center City is mixed, Agriculture, Commercial and Light Industrial follow their quoted category text, Public and Recreation are other, and the Waldo/301 Special Area Study is other (a light industrial and employment area that also allows residential uses without naming a dwelling type). Whether this file is the currently adopted plan was not confirmed with the city, so the plan file is not flagged as an adopting code and every Waldo code gets NULL zoning_confidence; the six Waldo codes of a class other than other (0109AG, 0109COMM, 0109LIND, 0109RESLOW, 0109RESMED, 0109CC) keep their class with the reason "class from a comprehensive plan file whose adoption was not confirmed with the city, not from an adopting zoning code". In the store rebuilt on 2026-10-05 the six codes cover 104 polygons (0109AG 22, 0109CC 34, 0109COMM 13, 0109LIND 2, 0109RESLOW 18, 0109RESMED 15) and 612 Alachua parcels carry that reason; verified parcels with confidence 1.0 went from 85,235 to 84,623 and verified parcels with NULL confidence from 22,566 to 23,178.
- Gainesville RH1 and RH2 appear in the layer but not in Sec. 30-4.1 of the Land Development Code read on 2026-10-04; by rule 5 of classes.yaml a district name decides the class only for agriculture, commercial or industrial, so they are other (until 2026-10-09 they were classed multifamily from the layer name, against that rule).
- Planned development districts (county PD, Gainesville PD, Alachua PUD, PD-R and PD-COMM, Hawthorne PUD, High Springs PD, Newberry PD) are other because each approved PD ordinance or master plan sets its own uses. City of Alachua PD-COMM was mixed until 2026-10-09; Sec. 3.6.3(D) (read 2026-10-09) says "The uses allowed in the PD-COMM district are identified in Table 4.1-1" and that its densities "shall be established in the PD Master Plan", and residential use is only "encouraged", so rule 4 makes it other.
- Newberry PRD and PRRD are multifamily, not other: their permitted principal uses (Sec. 4.20.2 and Sec. 4.18.2, read 2026-10-04) name single-family, duplex and multiple-family dwellings, and rule 2 of classes.yaml takes the most intensive type named.
- On 2026-10-04 the layer held 7,948 polygons and 39 of them (4 in Alachua city, 35 in Gainesville) had no ZONECODE; those keep zone_code and zclass NULL, never a guessed class.
- Layer read on 2026-10-04: SR 3857 (queried as EPSG:4326 lon/lat), maxRecordCount 2000, JURIS coded domain 0 Alachua County, 100 Alachua, 200 Archer, 300 Gainesville, 400 Hawthorne, 500 High Springs, 600 Lacrosse, 700 Micanopy, 800 Newberry, 900 Waldo, 1000 Undefined; juris_name is read from that domain at each fetch.
- ZONECODE is prefixed by the source jurisdiction (0100 county, 0101 Alachua, 0102 Archer, 0103 Gainesville, 0104 Hawthorne, 0105 High Springs, 0106 LaCrosse, 0107 Micanopy, 0108 Newberry, 0109 Waldo); some county codes (0100A and others) lie inside city limits, so the class follows the code, not JURIS.
- Alachua sample fetch on 2026-10-04 (scratch data dir, deleted after): 7,948 rows, snapshot 2026-08-26 (layer lastEditDate), 15.2 s wall time, 7.2 MB on disk. Rows by class: single_family 2,500, agricultural 1,908, other 1,106, mixed 780, commercial 767, multifamily 476, industrial 273, two_family 99, NULL 39.
- Geometry in that fetch: 7,393 Polygon and 554 MultiPolygon; 1 feature has no geometry (objectid 3474, 0100BW); 141 geometries are invalid by shapely is_valid and 820 polygon pairs overlap after make_valid. The fetch stores invalid shapes repaired by shapely make_valid (linework method) in a child process stopped after 30 s or once it holds over 1,000,000,000 bytes of memory; the parcels join refuses an invalid stored shape and applies the tie rule in join_key.
- Alachua real fetch on 2026-10-05 into the real data dir after the class table revision: 7,948 rows, snapshot 2026-08-26. Rows by class: single_family 2,701, agricultural 1,908, other 829, mixed 814, commercial 767, multifamily 518, industrial 273, two_family 99, NULL 39. Parcels (107,934 Alachua parcels) with verified class other: 23,786 before, 22,546 after; 21,928 of the 22,546 lie in planned developments (0100PD, 0103PD, 0101PUD, 0108PD, 0101PD-R, 0105PD, 0104PUD), whose uses are set per approved PD ordinance or master plan.
- Confidence in the parcels view (zoning_confidence, zoning_reason): a verified class gets 1.0 only where classes.yaml maps the zone code to a class other than other with a passage quoted from the adopting code (a source flagged adopting_code: true). Class other (which includes 0103RH1 and 0103RH2, named only in the layer's ZONEDEFIN because Sec. 30-4.1, read 2026-10-04, does not list them) and the six Waldo codes classed from the plan file (0109AG, 0109CC, 0109COMM, 0109LIND, 0109RESLOW, 0109RESMED) get NULL confidence with a zoning_reason. NULL means no stated confidence, not a low one. A 1.0 means the district is quoted from the adopting code, not that the class mapping was verified: placing that text in one of the classes is still this project's reading. code_confidence in fetch.py holds the rule. Where the classed polygons holding the parcel point name different classes, the confidence is NULL and the reason 'overlapping zoning polygons disagree (<classes>)' comes before any code reason (b2p/parcels.py); the real store rebuilt on 2026-10-05 has 3 such Alachua parcels (04624-100-035, 05859-007-000, 06982-001-000), so verified confidence 1.0 went from 84,623 to 84,621 parcels and NULL from 23,178 to 23,180.
- Alachua real fetch on 2026-10-09 after 0101PD-COMM, 0103RH1 and 0103RH2 moved to other: 7,948 rows, snapshot 2026-08-26; rows by class: single_family 2,701, agricultural 1,908, other 847, mixed 808, commercial 767, multifamily 506, industrial 273, two_family 99, NULL 39. Parcels view (107,934 Alachua parcels): verified other 22,546 -> 22,586, mixed 5,969 -> 5,949, multifamily 9,201 -> 9,181; verified confidence 1.0 84,621 -> 84,601 and NULL 23,180 -> 23,200; proxy agreement 63,268 of 107,801 (58.7%), 62,610 of 85,215 excluding verified other (73.5%). From this build the class, confidence and reason come from classes.yaml at build time.

# Restricted, Sensitive, or Personal Data

- The Florida DOR NAL roll is a public record with owner and fiduciary name and address
  columns. Its fetch never writes them (OWN_*, FIDU_*); it keeps the parcel's physical
  address (PHY_ADDR1, PHY_CITY, PHY_ZIPCD), per `layers/nal-dor/manifest.yaml`
  known_limits, and the vintage build reads the NAL by a column allow-list
  (engine/b2p/vintage_build.py, 06-DESIGN D-2.3). The kept fields of every layer are
  listed under Cleaning and Preparation.
- None of these sources, nor the run atom tables built from them, ship as release assets
  before counsel answers on republishing per-parcel values (AMENDMENT-A1 A1-d;
  `release.COUNSEL_PREFIXES` in engine/b2p/release.py). `make release` also refuses any
  asset whose Parquet has an owner, parcel id, situs or mailing column.
- Public pages show results by county and place only; the parcel view stays in the
  local workbench (README scope).
- OpenFEMA NFIP policies are FEMA's redacted public file, read as county totals.
- No sensitive, confidential, restricted-use or personally identifiable data is used
  beyond these public records.
