# Session 06 report: calibration, evidence library, limitations

Branch `s06-calibration-evidence` (from main 544efbe). Ff merge to main after CI green (lead assumption D8, user "do the best", 2026-10-11).

## DONE

Evidence library -> per-option take-up priors -> backtest vs Census permits -> proxy zoning accuracy -> limitations -> `b2p calibrate --run <folder>` writes `calibration.json` next to run.

- `evidence/studies.yaml` (WP1, version 1.0.0): 15 studies, 9 limitations. Per study: id, title, place, years, reform type, measured effect (only text opened source states), implied %/yr low-high + eligible base (when derivable), derived flag, informs (prior groups), confidence, https url, opened date, verified/estimate tag (= graph tag), research ref, note.
- `engine/b2p/evidence.py` (WP1, WP2): strict models `Study`, `Limitation`, `EvidenceLibrary`; `load_evidence()`; `derive_prior(lib, group)` = min low, max high over verified studies informing group (percent -> fraction); `priors_payload(lib, set)` = Evidence screen payload (key, group, value, p10, p90, evidence bounds, source tag, studies id/title/tag/url). Schema `docs/schemas/evidence-studies.schema.json` (`b2p schemas export` now 7 files).
- Take-up split (WP2): `annual_take_up_rate` -> `take_up_rate_adu`, `take_up_rate_missing_middle`, `take_up_rate_multifamily`. New distribution `lognormal_bounds{p10, p90}` (reviewers edit bounds directly). `draws.py`: `TAKE_UP_GROUPS`, `take_up_group(option)`, frame take_up shape (draws, 3). `simulate.py`: effective units = sum over options of units x group rate; ramp, veto, county ceiling on sum; lag split by rate-weighted share. `aggregate.py` tornado on 10 stochastic keys. `assumptions/fl-2026q3.yaml` 1.5.0 -> 1.6.0.
- `engine/b2p/backtest.py` (WP3): `observed_permits(con, fips, first, last)` from `permits` view; `backtest(...)` per county modeled annual (today level / horizon) vs observed BPS mean, error, pct error, abs pct error, reasons ("no estimate", "no observed permits", "observed mean is zero", "run metric is <m>; the backtest needs permits_authorized"); state block + mean abs pct error. Keys `backtest_first_year` 2015, `backtest_last_year` 2025 (new `CALIBRATION_KEYS`).
- `engine/b2p/calibrate.py` (WP4): `calibrate(run_dir, data, evidence)` -> `calibration.json` atomic, canonical. Sections: run_id, label, evidence_version, priors, backtest, proxy_accuracy (reuses `parcels_view.proxy_accuracy`), compiler_accuracy null + note "filled by Session 07", limitations, studies. Refuses: symlink folder/files, no manifest, missing or changed counties.json (hash), changed assumption set, input paths outside repo/data root. CLI `b2p calibrate --run <folder> [--data]`; `make calibrate`; `make reproduce-sample` now calibrates before reproduce (CI proves reproduce ignores calibration.json).
- Docs: `docs/method.md` sections 13 (three rates), 17 evidence library, 18 backtest, 19 calibration file; `docs/defaults-review.md` sections 12 (take-up priors), 13.10 (backtest window), 15 (studies + limitations, how to change), 16 (calibration file, how to change), answer-sheet rows.
- Tests: `test_evidence.py` (14), `test_backtest.py` (17), `test_calibrate.py` (17), new take-up tests in `test_assumptions.py`, `test_draws.py`, `test_simulate.py`, `test_simulate_property.py`, `test_aggregate.py`, `test_cli.py`.

Commits: ab3dc75 WP1, f74d5da WP2, 21e542e WP3, 1c0fb80 WP4, a046f1d final fix, then report/graph commit.

Studies and tags (tag = graph tag; all opened 2026-10-11):

| id | tag | implied %/yr (base) | informs | url |
|---|---|---|---|---|
| ca_adu_2016_2025 | verified | 0.48-0.56 (CA SF parcels, about 7.5M) | adu | https://www.hcd.ca.gov/sites/default/files/docs/policy-and-research/adu-handbook-update.pdf |
| ca_sb9_2021_2025 | verified | 0.15 (SB 9 net new feasible units, 714,000) | missing_middle | https://ternercenter.berkeley.edu/wp-content/uploads/2021/07/SB-9-Brief-July-2021-Final.pdf |
| vancouver_laneway_2009 | verified | 0.5-0.7 (eligible lots, about 68,000) | adu | https://council.vancouver.ca/20180619/documents/rr1c.pdf |
| edmonton_zbr_2024 | verified | 0.15 (mature-neighbourhood lots) | missing_middle | https://edmonton.taproot.news/news/2025/05/28/one-year-after-zoning-reform-housing-surges-but-sprawl-continues |
| auckland_aup_jue_2023 | verified | none | none | https://cowles.yale.edu/sites/default/files/2024-02/p1863.pdf |
| auckland_synthetic_2026 | verified | none | none | https://econpapers.repec.org/article/eeeecmode/v_3a160_3ay_3a2026_3ai_3ac_3as0264999326001215.htm |
| auckland_implied_rate | estimate (derived) | 0.35-0.65 (upzoned parcels) | multifamily (context) | https://cowles.yale.edu/sites/default/files/2024-02/p1863.pdf |
| seattle_adu_2019 | verified | 0.70 (SF lots, about 130,000) | adu | https://seattle.gov/documents/Departments/OPCD/OngoingInitiatives/EncouragingBackyardCottages/OPCD-ADUAnnualReport2024.pdf |
| portland_rip_2021 | verified | 0.08 (single-dwelling lots, middle housing) | missing_middle | https://efiles.portlandoregon.gov/record/17159748/file/document |
| dong_2021_portland | verified | none | none | https://doi.org/10.1177/0739456X21990728 |
| minneapolis_2040 | verified | 0.02 (SF parcels, about 75,000) | missing_middle | https://www.minneapolisfed.org/article/2026/minneapolis-2040-plan-indicators-point-to-stable-rents-stalled-development |
| houston_lot_size_1998 | verified | 0.04 (SF lots) | missing_middle | https://www.mercatus.org/publications/subdividing-unzoned-city |
| live_local_2023_2026 | verified | none | none (multifamily context) | https://www.taxcreditadvisor.com/articles/live-local-act-2026-update/ |
| fl_missing_middle_certs | verified | none | none | https://floridahousing.org/live-local-act/multifamily-middle-market-certification |
| ca_sb35_sb423 | verified | none | none | https://ternercenter.berkeley.edu/wp-content/uploads/2023/08/Terner-Center-SB-35-Paper-August-2023-Final.pdf |

Limitations (each names results it affects): feasible_not_realized, permits_exclude_adus, veto_endogenous, proxy_zoning, no_parcel_forecasts, insurance_not_modeled, macro_timing, infill_only, base_mismatch.

## NOT DONE

- Statewide backtest error: statewide deferred by user decision (data rule). Alachua sample only; state block = Alachua.
- Proxy accuracy for other six verified counties: statewide deferred by user decision (data rule). Alachua only.
- Seattle MHA: not in graph -> NOT FOUND, left out (Seattle entry = ADU 2019).
- Compiler accuracy: null placeholder until Session 07.
- Backtest uninformative on Alachua: modeled today median 0 (no parcel feasible at S04 default costs) -> -100% error. Coverage gap, not fit. No default tuned (D6). Hard cost 200/sqft, margin 0.15 still waiting for expert review.
- Graph rates vs opened sources: 13 of 15 opened sources do not print at least one graph per-lot rate (rates were derived in research notes from counts). Counts confirmed exactly in sources (Seattle 245 -> 913, Edmonton 16,519 and 1,216, Auckland 21,808 and 4.11%, SB 9 714,000, SB 35 161 / 18,819). Each such study has note "source opened did not show X; graph [V] from <ref>". Tag kept per hard rule.
- Primary sites refused bots -> secondary source urls: Edmonton (Taproot on city report), Live Local (Tax Credit Advisor), Houston (Mercatus abstract), Dong (DOI, abstract via Crossref).
- No calibration.schema.json (calibration.json built as dict, no pydantic model). Session 12 may add one.
- Parked minors (hardening, no wrong output on real inputs): deep-nested manifest -> RecursionError traceback in calibrate and reproduce; duplicate counties in hand-edited manifest not deduplicated; proxy_zoning limitation text says "In this Alachua sample" (reword before statewide); test name `..._seven_spec_items` pins nine; defaults-review 12.2 has no 12.1; calibrate imports private `runs._resolve`.
- Pre-existing flake: `test_cli.py::test_console_script_b2p_validate_runs` SIGSEGV (rc -11) when run right after `test_simulate.py` in a partial session; also at base. Passes alone and in full suite order. Session 13.

## BUGS

- Backtest ignored run outcome metric -> `--metric stock` run calibrated as "permits_authorized" (synthetic p90 0.0856 vs 0.1199 permits run) -> backtest hardcoded metric, calibrate never read `manifest.outcome_metric` -> non-permits run compares nothing, every county reason "run metric is <m>; the backtest needs permits_authorized", metric field = run metric -> `test_a_run_whose_metric_is_not_permits_is_not_compared[stock|completions]`, `test_backtest_of_a_stock_run_names_its_metric_and_compares_nothing` (a046f1d). Found by final reviewer.
- `years: 2024` in YAML parsed as int -> study load failed -> accept numeric year as text -> `test_a_single_year_typed_as_a_number_reads_as_text` (ab3dc75). Found by WP1 builder.
- Observed mean 0 -> division by zero risk -> pct error null, reason "observed mean is zero" -> covered in `test_backtest.py` (21e542e). Found by WP3 builder.

## NUMBERS

Tests (lead, 2026-10-11, `make test` on a046f1d):
```
pytest: 2274 passed in 318.05s (0:05:18)
vitest: Test Files 7 passed (7), Tests 128 passed (128)
playwright: 32 passed (12.9s), 22 skipped (by design)
make lint: rc 0; All checks passed!; 230 files already formatted; mypy Success: no issues found in 41 source files; tsc clean
make sbom: rc 0
```
- Tests 2208 (S05) -> 2274 (+66).
- New engine .py files: 3 (evidence 131 lines, backtest, calibrate). Budget 3. draws.py about 380, simulate.py about 390 lines (over 300 before too; performance first).
- Evidence checker (3 urls at random): seattle_adu_2019 table 245 (2018) ... 913 (2024) MATCH; minneapolis_2040 "317 new units in duplexes, triplexes, and fourplexes" 2020-2025 MATCH; ca_sb35_sb423 "161 projects ... 18,819 proposed new housing units", 62% MATCH. Mismatches 0 of 3. Tags 15 of 15 equal graph (14 verified, 1 estimate).
- Prior bounds (fractions/yr of feasible units): ADU p10 0.0048 / value 0.0058 / p90 0.0070 (= derive_prior adu); missing middle 0.0002 / 0.00055 / 0.0015 (= derive_prior missing_middle); multifamily 0.0041 / 0.01 / 0.0245 (estimate, research prior median 1%/yr sigma 0.7; checker hand check 0.00408 / 0.02452). Lognormal_bounds hand check ADU u 0.1/0.5/0.9 -> 0.0048 / 0.00579655 / 0.0070.
- Draw percentiles, 1,000 draws seed 42 (p10/median/p90): adu 0.004798 / 0.005796 / 0.006994; missing middle 0.000200 / 0.000548 / 0.001492; multifamily 0.004095 / 0.010025 / 0.024470; cost mult 0.803 / 0.999 / 1.198; rent 0.891 / 1.000 / 1.136; veto 0.02 / 0.10 / 0.18.
- Perf, Alachua sample, `/usr/bin/time -l make run`, 3 runs (WP2 builder): before wall 6.87 / 9.62 / 5.39 s, in-run 4.148 / 5.153 / 3.816 s, RSS 1.94 / 1.85 / 1.85 GB; after wall 4.54 / 4.97 / 4.91 s, in-run 2.894 / 3.436 / 3.502 s, RSS 1.82 / 1.71 / 1.72 GB. Draws + simulation 0.032-0.035 -> 0.028-0.029 s (0.084 first-run outlier). Aggregation + tornado 0.015-0.017 -> 0.020-0.024 s (10 keys vs 8). No regression.
- Results change, Alachua sample, five-year permits authorized, seed 42, 1,000 draws (outcome median / p10 / p90; S05 -> S06): adu 0 / 0 / 0.00709 -> 0 / 0 / 0.01874; fees 0 / 0 / 200.71 -> 0 / 0 / 273.38; parking 0 / 0 / 0.00709 -> 0 / 0 / 0.01874; missing middle and transit 0 / 0 / 0 both. Today p90 15.27 -> 48.23 (draw-feasible today units mostly multifamily; rate median 0.004 -> 0.01). Fees bill p90 256.61 -> 353.67. Top driver fees: hard_cost_per_sqft (bar 214.3 -> 310.6). All medians 0.
- Backtest, Alachua sample (run 20261011T170200205000Z-b2e31b7d, 2015-2025): observed 1,971.0 units/yr over 11 years (1-unit 779.73, 2-units 4.91, 3-4 units 1.64, 5+ units 1,184.73); modeled today annual median 0.0 (p10 0.0, p90 9.65); error -1,971.0, -100.0%, mean abs pct error 100.0, counties compared 1.
- Proxy accuracy, Alachua sample: 63,268 of 107,801 parcels match = 58.7%; excluding verified "other" 62,610 of 85,215 = 73.5%; 1,000 verified two_family parcels never match (proxy has no two_family). Spec prototype "84% accuracy" stays unverified; measured Alachua lower.
- calibrate: 1.6 s wall incl. uv start; twice -> same sha256; `make reproduce` after calibrate matches (14 output hashes).
- Security checker: 20+ attacks on throwaway copies (symlink folder/manifest/counties/output, missing files, NaN, 3 MB garbage, /etc/passwd and ../ input paths, read-only folder, output as directory): all refused, one line, exit 1, no write outside folder. Two minors parked (above).
- Agents: 1 workflow, 13 agents (4 builders, 6 checkers, final review, final fix, re-review), about 1.12M subagent tokens, about 1 h 47 min. Plus 1 scout agent.

## CHECKS

- [x] make test pass (above).
- [x] make lint clean (rc 0).
- [x] Screens: none touched.
- [x] No unlabeled fixture numbers: real figures labeled Alachua sample; synthetic labeled illustrative; priors labeled estimate (source kind estimate, verified false).
- [x] No unverified figure in docs: study figures tag-matched to graph; source mismatches noted per study, not hidden.
- [x] No dataset committed (git ls-files data-extension check empty).
- [x] CI green on branch head (report commit): run 38160970884 test, reproduce (now runs calibrate before reproduce), secrets success. https://github.com/GoshtasbSh/bill2parcel/actions/runs/38160970884. Main CI after ff merge: see final lead reply.
- [x] SBOM: make sbom rc 0. CodeQL off while private (as S00-S05); Dependabot unchanged.
- [x] Graph updated (2026-10-11): `graphify update .` (AST, WP3/WP4/fix code) 9,891 -> 9,901 nodes, 24,060 edges; semantic pass on session-06 report, studies.yaml, method.md 17-19, defaults-review 12/13.10/15/16, S06 plan (164 nodes, 246 edges, 3 hyperedges) merged -> 10,065 nodes, 24,306 edges, 517 communities; mirrored to docs/graph (byte-identical). Query "session 06 calibrate entry point" returns this report's NEXT.
- [x] Report written.
- [x] Simplicity: 3 new engine files, 1 YAML evidence file, 1 CLI command.

Session evaluation script:
1. [x] Three study URLs opened at random, effect confirmed (0 mismatches).
2. [x] Calibrate on sample run: sections exist (priors, backtest, proxy_accuracy, compiler_accuracy null, limitations, studies), label "Alachua sample".
3. [x] Limitations plain language, each names affected results (test `test_every_limitation_names_at_least_one_affected_result`).

## DECISIONS

User 2026-10-11: "do the best", write defaults in report, easy to change if housing members asked. -> lead assumptions D1-D8 taken:
- D1 URLs: builder web-searched, opened sources, recorded open date; tag from graph.
- D2 Extra studies: Dong 2021, SB 35/423, FHFC certificates, Auckland in three entries.
- D3 Seattle = ADU 2019; MHA NOT FOUND.
- D4 Tag [V] -> verified, else estimate; confidence high = counterfactual design, medium = verified descriptive, low = estimate.
- D5 Take-up split in three keys, lognormal_bounds p10/p90.
- D6 Backtest = coverage gap, no tuning.
- D7 Proxy accuracy Alachua only.
- D8 calibration.json in run folder, reproduce ignores; branch + ff merge after CI.

Lead rulings (cost if wrong):
- R1 Studies in percent, keys in fractions [unit slip if edited carelessly; tests guard].
- R2 Ninth limitation base_mismatch [none].
- R3 Backtest window as YAML keys under 1.6.0 (hash changed, version same, unreleased) [old 1.6.0 runs need re-run before calibrate].
- R4 derive_prior None for multifamily (no verified rate) [multifamily prior stays research estimate].
- Minneapolis 0.02%/yr and Portland 0.08% kept from graph although opened sources suggest about 0.07%/yr (units) and 2 to 4 middle housing units per 1,000 lots a year (0.2-0.4%) [missing-middle p10 0.0002 may be low; one YAML edit].
- Label "Alachua sample" only for Alachua-only run, "sample (N counties)" otherwise, "statewide" for all 67 [none].
- Stock/completions run: backtest compares nothing with reason (not refused) [none].
- Parked minors listed under NOT DONE [cosmetic].

NEW S06 DEFAULTS (all editable YAML, no code; how-to in `docs/defaults-review.md`):
- `take_up_rate_adu`: value 0.0058, `lognormal_bounds` p10 0.0048, p90 0.0070, share of feasible units per year (studies ca_adu_2016_2025, vancouver_laneway_2009, seattle_adu_2019). Section 12.
- `take_up_rate_missing_middle`: value 0.00055, p10 0.0002, p90 0.0015 (ca_sb9_2021_2025, edmonton_zbr_2024, portland_rip_2021, minneapolis_2040, houston_lot_size_1998). Section 12.
- `take_up_rate_multifamily`: value 0.01, p10 0.0041, p90 0.0245 (estimate: research prior median 1%/yr, sigma 0.7; context live_local_2023_2026, auckland_implied_rate). Section 12.
- Removed `annual_take_up_rate` 0.004.
- `backtest_first_year` 2015, `backtest_last_year` 2025. Section 13.10.
- `evidence/studies.yaml` 1.0.0: 15 studies (rates, bases, informs, confidence, tags), 9 limitation texts. Section 15.
- Fixed texts (code, not values): calibration labels, reasons, compiler note. Section 16.
- How to change a prior: edit p10 and p90 in `assumptions/fl-2026q3.yaml`, set value near sqrt(p10 x p90), bump version + changelog line, `uv run b2p validate`, `make run`, `make calibrate`. To change which studies feed a prior: edit `informs` in `evidence/studies.yaml`; test `test_default_adu_take_up_bounds_equal_the_adu_prior_from_the_library` then flags the mismatch until the YAML bounds follow.

PROVISIONAL DEFAULTS FROM S04/S05 still open (unchanged; `docs/defaults-review.md` 5-13): opex 0.30, vacancy 0.05, demolition 0, parking 6,600 / 35,500, review cost 6,942, unit sizes 600 / 1,000, fees 50,000/unit, hard cost 200/sqft, margin 0.15, break-even clip 0.1-10, lot coverage 0.5, simulation settings (draws 1,000, seed 42, max 100,000, horizon 5, chunk 4, bins 200, option_choice_max_surplus true, veto_expected_value true, no_estimate_county_share 0.5), take-up ramp 0.2/0.5/0.8/1.0/1.0, lags 1/2/3 years, veto 0.10.

Questions for user and housing members (lead best answers; team may revise later):
1. Multifamily take-up 1%/yr (estimate, no verified per-year study). Keep?
   - Answer: keep for now; it triples today p90 (15 -> 48). Live Local shows about 14% of proposed units started in 3 years, far below 1%/yr of feasible universe, so experts may lower it. One YAML edit.
2. Missing-middle p10 0.02%/yr rests on Minneapolis graph figure; Fed page suggests about 0.07%/yr in units. Raise p10?
   - Answer: keep graph figure (rule 5, no silent change); experts decide.
3. Backtest -100% at default costs. Calibrate hard cost / margin now?
   - Answer: no; needs expert cost review first (S04 Q2). Backtest also cannot match greenfield permits (limitation infill_only). Suggest comparing only 2-4 unit permits (6.55/yr Alachua) after costs reviewed.
4. Proxy accuracy 58.7% (73.5% excl. other) vs prototype 84%. Update prototype copy?
   - Answer: yes in Session 12, show measured Alachua figure with label.
- If needed, user has asked other team members to look at these questions; answers may be revised in future sessions. Answer sheet: `docs/defaults-review.md` section 14.

## NEXT

Session 07 (compiler) ran earlier in a parallel wave (`docs/reports/session-07.md`); its `b2p compile-eval` fills `compiler_accuracy`. First unrun session after this: 08. Entry point: `make run` -> `workspace/runs/<run_id>/`; `make calibrate` -> `workspace/runs/<run_id>/calibration.json` (`compiler_accuracy` null, Session 07 fills it from `b2p compile-eval`). Library: `b2p.calibrate.calibrate(run_dir, data, evidence)`, `b2p.evidence.load_evidence()`, `priors_payload(lib, set)`, `b2p.backtest.backtest(...)`. Read `docs/method.md` sections 13, 17-19. Session 12 renders Evidence screen from `calibration.json` (priors, studies, backtest, proxy_accuracy, limitations).

READY FOR SESSION 07
