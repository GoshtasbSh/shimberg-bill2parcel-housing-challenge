# Completeness worklist (2026-11-23)

This file turns every PARTIAL and NOT DONE row of the final report's Completeness section (`docs/reports/v2/FINAL-2026-11-22.md` section 7, main 3c9e3f79, audited on e620b318) into one work item: the missing part, its class, size, a proposed owner and the test that will prove it. Session F7 wrote it at the project lead's request; it changes no number and no code. Owners were proposals; the Assigned column is the project lead's assignment (2026-11-23); sizes are the writer's `estimate` (S under a day, M one to three days, L more).

Classes: **A** build before the final submission; **B** Phase S or statewide (Amendment A3, waits for TL-6); **C** post-competition by design (the design or amendment line that says so is cited); **D** blocked on a team-lead or counsel decision. A row with parts in two classes is listed once, under the class of the part that can be built now, and names the other part.

Owner key (project lead's proposal): V20 engine checks; V21 engine numbers and Figure fields; V23 PDF and release; V27 static site and sliders; V30 and V31 app views; F7 docs.

## Class A, sorted by judge impact

Rows 46 to 54 (added 2026-11-23) are limits the app does not show anywhere (final report section 6.1); they are display gaps, after the build rows.

Judge impact: first, what a judge sees on the judged site or in a real Alachua run; then what a reviewer checks in the method or code.

| # | Item | Missing part | Size | Owner | Test that will prove it | Assigned |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | D-1.27 | Parcel columns `available_parking_dist_m` and `in_tod_area` are not built, so a real Live Local run lists rules r008, r095, r009, r011, r023 and r026 as missing columns (`docs/reports/v2/session-V27a.md`) | M | V21 | A real-Alachua store test: both columns present and non-null for every parcel, and a livelocal run's missing-column list no longer names r008, r095, r009, r011, r023, r026 | V21 |
| 2 | D-3.18, D-3.4 | Coverage tier is always "not_computed" (`engine/b2p/aggregate.py:67-75`), so no real county shows a tier on the first map panel | M | V21 | Engine test: a county's tier is recomputed from data.lock shares z, f, p with the 0.80 / 0.20 cuts; app test: a real tier renders with its pattern | V21 |
| 3 | D-3.17 | Every level band is the fallback `parameter_uncertainty_only` (`engine/b2p/figure.py:587`); the count-predictive band (c) is not shown; no FI-6 test that year-k means sum to units x (1 - (1 - P)^5) | M | V21 | `test_figure.py`: band (c) on a level Figure when its inputs exist; FI-6 sum test at 1e-9 | V21 |
| 4 | D-3.5 | The engine never fills `flip_input`, `proxy_variance_share`, `oos_status`, `beta_source`, `floor_share`, `district_ids` | M | V21 | `test_figure_run.py`: each field filled on a real run's Figures, or set to its labelled NOT FOUND value | V21 |
| 5 | A1-1, A2-8 | Restrictive bills: rule types permit cap, moratorium, option_prohibited; field `direction`; computed `bill_direction` (`figure.py:141`); `newly_infeasible`; parcel card `direction` always null | L | V21 | Down-zoning, mixed and moratorium tests named in AMENDMENT-A1 A1-1; parcel card test asserts a non-null direction on a planted restrictive rule | V20 |
| 6 | D-3.16 | P(effect < -T) for restricting bills and both for mixed bills (`figure.py:550` computes d > T only); the relax-only cannot_say line is app-only | M | V21 (after A1-1) | `test_figure.py`: a planted restricting bill carries P(effect < -T); the engine writes the relax-only line | V20 |
| 7 | D-4.12, D-3.2 on the static site | Exact sliders on exported lever grids are not in the static build (V27-wp1c not merged; `engine/b2p/publish.py:66`) | M | V27 | Merge V25 then V27-wp1c; `app/e2e/static/static-site.spec.ts`: a slider point on the static site equals the job's bytes | V27 |
| 8 | A1-6 | Scoped bills: the "applies only to [jurisdiction]" Figure line, the hatched "not in scope" render, the "neighbours not modelled" line, seriousness metrics | M | V21 + V30 | Engine test: a city-scope bill's Figures carry the scope line; app test: out-of-scope parcels render hatched | V25 (engine), V30 (app) |
| 9 | D-3.10 | Who benefits: cannot_say line for the s.196.1978(3) exemption, the "up to 120% ... not low-income housing" line, the statute quote outside the gallery | S | V21 + V30 | `test_setaside_lines.py`: both lines on every Live Local Figure; app test: the quote renders on the results page | V25 (engine), V30 (app) |
| 10 | D-1.40 | The benchmark-1 local-option statement is not printed on its Figure or in the Overview; its counts are NOT FOUND (section "D-1.40 statement" below) | S (text), M (counts) | V21 (counts) + F7 (text) | `test_baseline_jurisdiction.py`: n, x, m, y computed from `assumptions/baseline-zoning.yaml` and the eligible lots; Figure test: the statement is on the benchmark-1 Figure | V25 (counts), V34 (text after V25 counts) |
| 11 | D-3.8 | The Housing Impact Note PDF is plain PDF 1.4, not tagged (no StructTreeRoot); no test of the 4-answer Q&A drill | M | V23 | A PDF test that finds StructTreeRoot and the heading tags; `note-rules.test.tsx`: the 4 answers | V23 |
| 12 | D-3.6 | Waterfall is in the gallery only; no binding-gate, "all five" joint or rank-flip view | L | V30 | App tests: each view renders from a published run's Figure, never a fixture | V30 |
| 13 | A2-M5, A2-M12 | "Variants run" ledger is a figma frame only (`Reproduce.tsx:128-130`); Method checks cards not shipped | M | V30 | `pages.test.tsx`: Variants run lists the run's variants from the published file; Method checks cards render | V30 |
| 14 | D-3.9 | No "< 1 in 1,024" SE text; no CI grep of outcome literals in the design HTML | S | V30 + V31 | App test of the SE text below 1 in 1,024; a CI grep test that fails on a planted outcome literal | V23 (SE text), V31 (CI grep) |
| 15 | D-3.11 | Demo script, zero-pass branch and proof-points slide text | S | F7 (this branch, `docs/demo/DEMO-SCRIPT.md`) | The script's every number cites a committed file; deck and video stay TL-2 and TL-3 | F7 (done, 5d6ded8f) |
| 16 | D-3.13 | FLU 3-run spread and `proxy_variance_share` not computed | M | V21 | Engine test: three FLU runs give the spread and the share on a real run | V21 |
| 17 | D-3.7 | No RPC or district Figures, bands or "k of n districts passed" | M | V21 | `test_districts.py`: district Figures carry per-draw bands; app test: the k of n line | V21 |
| 18 | A1-4 | Data screen has no add, remove or variant control and no delta view; the REST parcel fetch has no consumer (manual GDB step remains) | M | V30 (screen), V21 (REST consumer) | `app/e2e/data-layers.spec.ts`: removing a layer starts a variant run and shows its delta | V25 (REST consumer), V30 (screen) |
| 19 | D-1.32 | `fold_patterns` is not called in any run path; no binding gate, margin waterfall, distance-to-feasible, interaction term or rank-flip probability | L | V21 | Run test: a real run's atoms carry folded patterns; additivity holds on the run | V20 |
| 20 | D-1.4 | The "builder response (beta) taken from upzoning evidence" label and the p10 / p90, zero and reversed-sign fee results on fee and parking Figures | S | V21 | `test_figure_run.py`: the label and the three results on the fee and parking Figures | V25 |
| 21 | D-1.22 | No test that a parking cut changes at least 1 real Alachua parcel (the recorded run shows 0.0, 0.0 to 0.0, at beta 0) | S | V20 | A real-Alachua test that names the parcels a parking cut changes, or records that none change and why | V20 |
| 22 | D-1.21 | Utility allowance sweep (fixed at 0, NOT FOUND, `engine/b2p/setaside.py:10`); the 30-year term is recorded, not valued | S (sweep, once a source is found) | V20 | `test_setaside.py`: the sweep moves the capped rent; NOT FOUND kept until a cited source | F7: source NOT FOUND, kept at 0; the request to the housing authorities is class D (team lead) |
| 23 | D-1.17 | Gaussian copula rate / cap correlation sensitivity; `rate_cap_correlation` registered (`protocol.yaml:177`) but unused | M | V21 | A test that a planted correlation moves the joint draws and zero reproduces today's bytes | V21 |
| 24 | D-1.6 | protocol.yaml roles fit / validate / prior and the refusal of a key with two roles | S | V20 | `test_preregistration.py`: a planted key with two roles is refused (a protocol edit needs a new sha, so the team lead approves it) | V20 |
| 25 | D-1.7 | No test that Live Local is a prior only, never a validation check | S | V20 | A test that no passrule, rolling or backtest input names a Live Local source | F7 (moved from V20 by the lead 2026-11-23; done: engine/tests/test_live_local_prior_only.py) |
| 26 | D-1.34 | A dirty tree is recorded (`git_dirty`), never refused; no SR 11-7 risk register | S (refusal), S (register doc) | V20 + F7 | Run test: a planted dirty tree refuses a publish run; the risk register file exists and lists each model risk | V20 (refusal code), V34 (risk register file: built, `docs/reports/v2/RISK-REGISTER.md`) |
| 27 | D-1.11 | The s_FHFC internal check and its never-shipped test | S | V20 | A test that s_FHFC is computed and never reaches a shipped output | V20 |
| 28 | D-1.39 | The sensitivity-only allowance-use share u in (e) | S | V21 | A test that u moves only the sensitivity run, never the headline | V21 |
| 29 | D-1.42 | B14 reruns of the alpha fit and bill effect at L = 2 and 3 (deferred, `docs/reports/v2/session-V26-sobol.md` Q1) | M | V21 | A recorded run at L = 2 and 3 with its fit and effect rows | V21 |
| 30 | D-1.2 | The settle box is off for the default smooth_max rule (dense path) | M | V21 | `test_settle.py`: settled equals dense under smooth_max, or a recorded decision that dense stays (performance) | V21 |
| 31 | D-1.31 | The FDOH FLWMI NOT FOUND flag and the separate FLU-spread range | S | V21 | A test that the flag and the range reach the Figure | V21 |
| 32 | D-2.1 | The two-way NAL anti-join by DOR_UC and the 093 / 098 exclusion log; the real-Alachua id count (107,934 merged vs the design's 108,938 REST features) recorded | S | V20 | `test_parcels_chunks.py`: the anti-join counts and the exclusion log on a planted pair | V20 |
| 33 | D-2.6 (BUILT row, open note) | A per-county atom count in run.json is not confirmed | S | V21 | `test_v21_county_set.py`: run.json lists the atom count per county | V25 |
| 34 | D-4.2 | No separate tool lane (one JobRunner thread runs compile and run, `api/b2p_api/jobs.py`) | M | V27 | `api/tests`: a compile job does not delay a queued run past its start time | V27 |
| 35 | D-4.8 | The county shrinkage pass (described only, `engine/b2p/passrule.py:170`) | S | V20 | `test_passrule.py`: shrinkage moves a planted county's score toward the pool | V20 |
| 36 | D-4.9 | The Alachua from-atoms test is local-only (skipped in CI) | S | V23 | A CI job that builds a REST-fetched Alachua store and runs from-atoms, or a recorded decision that it stays local (data size) | V23 |
| 37 | A1-5 | No test fails an uncited method-doc equation (only presence is checked) | S | V20 | `test_make_docs.py`: a planted equation without `source` fails the gate | F7 (moved from V20 by the lead 2026-11-23; done: tools/make_docs.py equation gate, engine/tests/test_make_docs.py) |
| 38 | A1-8 | Statewide baseline and benchmarks (Phase S); demo TL-2, TL-3 | - | see B and D | - | see classes B and D |
| 39 | A2-11 | T6 click test (Y11), simulated, only if A2-8 ships (AMENDMENT-A2.md:111) | S | V31 | `app/e2e/study`: task T6, labelled simulated, n stated | V31 |
| 40 | A2-M1 | `beta_source` is a protocol label, not a registry slot (V20 deviation, `docs/reports/v2/session-V20.md:104`; AMENDMENT-A2.md:146 allows a relabel) | - | none | Closed as a recorded deviation, no build (lead approved 2026-11-23) | closed: recorded deviation (lead approved 2026-11-23) |
| 41 | A2-M9 | No published none vs bebr_identity delta card (no measured V25b run) | S | V27 | A published variant run and its card on the static site | V27 |
| 42 | D-1.24 | The 3-cell split, PD Beta draw, Dirichlet posterior, block bootstrap; the [0.558, 0.815] interval removed (lead decision 2026-11-22); leave-county-out classifier is Phase S | M | V21 | `test_parcel_accuracy.py`: the 3-cell counts and the posterior draw on a planted table | V21 |
| 43 | D-1.23 | Moran's I and the kNN-4 check; a stored shock matrix with a replay test; ANOVA shares are Phase S | M | V21 | A replay test: the stored shock matrix equals the generated one; Moran's I on a planted pattern | V21 |
| 44 | D-1.19 | The FHFC 16% PROXY source for the builder margin is not used: `builder_margin` is 0.15 `estimate` with ref null (`assumptions/fl-2026q3-v2.yaml:132`), swept 0.10 to 0.20 | S | V20 (source), team lead (value change) | A test that the margin's ref cites the opened FHFC source; any value change is a team-lead decision, not made here | F7: closed as a recorded deviation (lead decision 2026-11-23): `builder_margin` stays `estimate`, rule 67-48.0072(16)(a) F.A.C. noted in `docs/method.md` as not its source |
| 45 | D-1.20 | TAX_AUTH_CD stacking, the s.163.31801 "reported" path, the LOO table; the state-median fallback is Phase S (`engine/b2p/fees.py:12-14`) | M | V20 | `test_fees.py`: a planted TAX_AUTH_CD stack and the reported path | V20 |
| 46 | D-2.7 display | The app says nothing about the missing Connecticut test of the method's error | S | V30 | App test: the Utah page or How it works names the missing Connecticut check | V30 |
| 47 | A2-9 display | The app says nothing about the missing jurisdiction x zoning change table | S | V30 | App test: the why page says the table is not shown until k is set | V30 |
| 48 | A2-M10 display | The Methods tab does not say the MNL alternative is not available | S | V30 | App test: the Methods tab names the option rule alternative as not registered | V30 |
| 49 | A2-11 Y12 display | Nothing says the review-hours log is not recorded | S | V30 | App test: the compiler evaluation block says the review hours are not recorded until the team lead's log exists | V30 |
| 50 | D-4.9 display | The reproduce page does not say the atom tables are withheld | S | V30 | App test: the reproduce page says reproduce-from-atoms needs atom tables that the release withholds | V30 |
| 51 | D-1.21 display | The utility allowance label (`engine/b2p/setaside.py`, `UTILITY_ALLOWANCE_LABEL`) never reaches a Figure or page | S | V21 (Figure line), V30 (page) | `test_setaside_lines.py`: every Live Local Figure carries the utility allowance NOT FOUND line; app test that it renders | V21, V30 |
| 52 | R10 display | The run's `git_dirty` flag is not on any page | S | V30 | App test: the reproduce page shows when a run was made from uncommitted code | V30 |
| 53 | R17 display | Nothing says bills that tighten rules are not modelled | S | V21 (cannot_say), V30 (page) | Engine test: a cannot_say line names restrictive rule types as not modelled; app test that it renders | V21, V30 |
| 54 | R18 display | The run's missing parcel columns (`run.json` `rule_flags.missing_columns`) are not on any page | S | V30 | App test: the why page lists the rules that did not run for a missing column | V30 |
| # | Item | Missing part | Size | Owner | Test that will prove it |
| --- | --- | --- | --- | --- | --- |
| 1 | D-1.27 | Parcel columns `available_parking_dist_m` and `in_tod_area` are not built, so a real Live Local run lists rules r008, r095, r009 and r023 as missing columns **V26-sobol 2026-11-23 (lead decision B):** both columns stay NOT FOUND. The run now names every rule each one blocks (d025, d026: available_parking_dist_m; d027 to d030: in_tod_area) in rules_simulated.missing_columns with the reason, and every Figure of the scenario prints it as a cannot_say line. in_tod_area stays null for every parcel, never False: Alachua County ULDC Sec. 403.02.5 and Sec. 407.65 (https://library.municode.com/fl/alachua_county/codes/code_of_ordinances?nodeId=PTIIIUNLADECO_TIT40LADERE_CH407GEDEST_ARTVIITRNETRORDE_S407.65TRORDE, accessed 2026-11-23) recognize a TOD as an approved project (15 acres or more, contiguous to a rapid or express transit corridor), with no map; the Gainesville Code of Ordinances has no hit for "transit oriented" or "transit-oriented" (Municode search, accessed 2026-11-23), but the Transportation Mobility Element (Policy 10.1.16, https://www.gainesvillefl.gov/files/assets/public/sustainable-development/planning-department/documents/currently-adopted-comp-plan/goals-objectives-and-policies-transportation.pdf, accessed 2026-11-23) credits TOD-form development, so no source shows that a city or county recognizes no TOD area. The other eight municipalities were not opened. available_parking_dist_m: no DOR 028 estimate (lead), no on-street layer, OSM blocked by D-2.4. Still NOT FOUND: both columns. | M | V21 | A real-Alachua store test: both columns present and non-null for every parcel, and a livelocal run's missing-column list no longer names r008, r095, r009, r023 |
| 2 | D-3.18, D-3.4 | Coverage tier is always "not_computed" (`engine/b2p/aggregate.py:67-75`), so no real county shows a tier on the first map panel | M | V21 | Engine test: a county's tier is recomputed from data.lock shares z, f, p with the 0.80 / 0.20 cuts; app test: a real tier renders with its pattern |
| 3 | D-3.17 | Every level band is the fallback `parameter_uncertainty_only` (`engine/b2p/figure.py:587`); the count-predictive band (c) is not shown; no FI-6 test that year-k means sum to units x (1 - (1 - P)^5) | M | V21 | `test_figure.py`: band (c) on a level Figure when its inputs exist; FI-6 sum test at 1e-9 |
| 4 | D-3.5 | The engine never fills `flip_input`, `proxy_variance_share`, `oos_status`, `beta_source`, `floor_share`, `district_ids` | M | V21 | `test_figure_run.py`: each field filled on a real run's Figures, or set to its labelled NOT FOUND value |
| 5 | A1-1, A2-8 | Restrictive bills: rule types permit cap, moratorium, option_prohibited; field `direction`; computed `bill_direction` (`figure.py:141`); `newly_infeasible`; parcel card `direction` always null | L | V21 | Down-zoning, mixed and moratorium tests named in AMENDMENT-A1 A1-1; parcel card test asserts a non-null direction on a planted restrictive rule |
| 6 | D-3.16 | P(effect < -T) for restricting bills and both for mixed bills (`figure.py:550` computes d > T only); the relax-only cannot_say line is app-only | M | V21 (after A1-1) | `test_figure.py`: a planted restricting bill carries P(effect < -T); the engine writes the relax-only line |
| 7 | D-4.12, D-3.2 on the static site | Exact sliders on exported lever grids are not in the static build (V27-wp1c not merged; `engine/b2p/publish.py:66`) | M | V27 | Merge V25 then V27-wp1c; `app/e2e/static/static-site.spec.ts`: a slider point on the static site equals the job's bytes |
| 8 | A1-6 | Scoped bills: the "applies only to [jurisdiction]" Figure line, the hatched "not in scope" render, the "neighbours not modelled" line, seriousness metrics | M | V21 + V30 | Engine test: a city-scope bill's Figures carry the scope line; app test: out-of-scope parcels render hatched |
| 9 | D-3.10 | Who benefits: cannot_say line for the s.196.1978(3) exemption, the "up to 120% ... not low-income housing" line, the statute quote outside the gallery | S | V21 + V30 | `test_setaside_lines.py`: both lines on every Live Local Figure; app test: the quote renders on the results page |
| 10 | D-1.40 | The benchmark-1 local-option statement is not printed on its Figure or in the Overview; its counts are NOT FOUND (section "D-1.40 statement" below) | S (text), M (counts) | V21 (counts) + F7 (text) | `test_baseline_jurisdiction.py`: n, x, m, y computed from `assumptions/baseline-zoning.yaml` and the eligible lots; Figure test: the statement is on the benchmark-1 Figure |
| 11 | D-3.8 | The Housing Impact Note PDF is plain PDF 1.4, not tagged (no StructTreeRoot); no test of the 4-answer Q&A drill | M | V23 | A PDF test that finds StructTreeRoot and the heading tags; `note-rules.test.tsx`: the 4 answers |
| 12 | D-3.6 | Waterfall is in the gallery only; no binding-gate, "all five" joint or rank-flip view | L | V30 | App tests: each view renders from a published run's Figure, never a fixture |
| 13 | A2-M5, A2-M12 | "Variants run" ledger is a figma frame only (`Reproduce.tsx:128-130`); Method checks cards not shipped | M | V30 | `pages.test.tsx`: Variants run lists the run's variants from the published file; Method checks cards render |
| 14 | D-3.9 | No "< 1 in 1,024" SE text; no CI grep of outcome literals in the design HTML | S | V30 + V31 | App test of the SE text below 1 in 1,024; a CI grep test that fails on a planted outcome literal |
| 15 | D-3.11 | Demo script, zero-pass branch and proof-points slide text | S | F7 (this branch, `docs/demo/DEMO-SCRIPT.md`) | The script's every number cites a committed file; deck and video stay TL-2 and TL-3 |
| 16 | D-3.13 | FLU 3-run spread and `proxy_variance_share` not computed | M | V21 | Engine test: three FLU runs give the spread and the share on a real run |
| 17 | D-3.7 | No RPC or district Figures, bands or "k of n districts passed" | M | V21 | `test_districts.py`: district Figures carry per-draw bands; app test: the k of n line |
| 18 | A1-4 | Data screen has no add, remove or variant control and no delta view; the REST parcel fetch has no consumer (manual GDB step remains) | M | V30 (screen), V21 (REST consumer) | `app/e2e/data-layers.spec.ts`: removing a layer starts a variant run and shows its delta |
| 19 | D-1.32 | `fold_patterns` is not called in any run path; no binding gate, margin waterfall, distance-to-feasible, interaction term or rank-flip probability | L | V21 | Run test: a real run's atoms carry folded patterns; additivity holds on the run |
| 20 | D-1.4 | The "builder response (beta) taken from upzoning evidence" label and the p10 / p90, zero and reversed-sign fee results on fee and parking Figures | S | V21 | `test_figure_run.py`: the label and the three results on the fee and parking Figures |
| 21 | D-1.22 | No test that a parking cut changes at least 1 real Alachua parcel (the recorded run shows 0.0, 0.0 to 0.0, at beta 0) | S | V20 | A real-Alachua test that names the parcels a parking cut changes, or records that none change and why |
| 22 | D-1.21 | Utility allowance sweep (fixed at 0, NOT FOUND, `engine/b2p/setaside.py:10`); the 30-year term is recorded, not valued | S (sweep, once a source is found) | V20 | `test_setaside.py`: the sweep moves the capped rent; NOT FOUND kept until a cited source |
| 23 | D-1.17 | Gaussian copula rate / cap correlation sensitivity; `rate_cap_correlation` registered (`protocol.yaml:177`) but unused | M | V21 | A test that a planted correlation moves the joint draws and zero reproduces today's bytes |
| 24 | D-1.6 | protocol.yaml roles fit / validate / prior and the refusal of a key with two roles | S | V20 | `test_preregistration.py`: a planted key with two roles is refused (a protocol edit needs a new sha, so the team lead approves it) |
| 25 | D-1.7 | No test that Live Local is a prior only, never a validation check | S | V20 | A test that no passrule, rolling or backtest input names a Live Local source |
| 26 | D-1.34 | A dirty tree is recorded (`git_dirty`), never refused; no SR 11-7 risk register | S (refusal), S (register doc) | V20 + F7 | Run test: a planted dirty tree refuses a publish run; the risk register file exists and lists each model risk |
| 27 | D-1.11 | The s_FHFC internal check and its never-shipped test | S | V20 | A test that s_FHFC is computed and never reaches a shipped output |
| 28 | D-1.39 | The sensitivity-only allowance-use share u in (e) | S | V21 | A test that u moves only the sensitivity run, never the headline |
| 29 | D-1.42 | B14 reruns of the alpha fit and bill effect at L = 2 and 3 (deferred, `docs/reports/v2/session-V26-sobol.md` Q1) | M | V21 | A recorded run at L = 2 and 3 with its fit and effect rows |
| 30 | D-1.2 | The settle box is off for the default smooth_max rule (dense path) | M | V21 | `test_settle.py`: settled equals dense under smooth_max, or a recorded decision that dense stays (performance) |
| 31 | D-1.31 | The FDOH FLWMI NOT FOUND flag and the separate FLU-spread range | S | V21 | A test that the flag and the range reach the Figure |
| 32 | D-2.1 | The two-way NAL anti-join by DOR_UC and the 093 / 098 exclusion log; the real-Alachua id count (107,934 merged vs the design's 108,938 REST features) recorded | S | V20 | `test_parcels_chunks.py`: the anti-join counts and the exclusion log on a planted pair |
| 33 | D-2.6 (BUILT row, open note) | A per-county atom count in run.json is not confirmed | S | V21 | `test_v21_county_set.py`: run.json lists the atom count per county |
| 34 | D-4.2 | No separate tool lane (one JobRunner thread runs compile and run, `api/b2p_api/jobs.py`) | M | V27 | `api/tests`: a compile job does not delay a queued run past its start time |
| 35 | D-4.8 | The county shrinkage pass (described only, `engine/b2p/passrule.py:170`) | S | V20 | `test_passrule.py`: shrinkage moves a planted county's score toward the pool |
| 36 | D-4.9 | The Alachua from-atoms test is local-only (skipped in CI) | S | V23 | A CI job that builds a REST-fetched Alachua store and runs from-atoms, or a recorded decision that it stays local (data size) |
| 37 | A1-5 | No test fails an uncited method-doc equation (only presence is checked) | S | V20 | `test_make_docs.py`: a planted equation without `source` fails the gate |
| 38 | A1-8 | Statewide baseline and benchmarks (Phase S); demo TL-2, TL-3 | - | see B and D | - |
| 39 | A2-11 | T6 click test (Y11), simulated, only if A2-8 ships (AMENDMENT-A2.md:111) | S | V31 | `app/e2e/study`: task T6, labelled simulated, n stated |
| 40 | A2-M1 | `beta_source` is a protocol label, not a registry slot (V20 deviation, `docs/reports/v2/session-V20.md:104`; AMENDMENT-A2.md:146 allows a relabel) | - | none: deviation recorded | Close as a recorded deviation, no build |
| 41 | A2-M9 | No published none vs bebr_identity delta card (no measured V25b run) | S | V27 | A published variant run and its card on the static site |
| 42 | D-1.24 | The 3-cell split, PD Beta draw, Dirichlet posterior, block bootstrap; the [0.558, 0.815] interval removed (lead decision 2026-11-22); leave-county-out classifier is Phase S | M | V21 | `test_parcel_accuracy.py`: the 3-cell counts and the posterior draw on a planted table |
| 43 | D-1.23 | Moran's I and the kNN-4 check; a stored shock matrix with a replay test; ANOVA shares are Phase S | M | V21 | A replay test: the stored shock matrix equals the generated one; Moran's I on a planted pattern |
| 44 | D-1.19 | The FHFC 16% PROXY source for the builder margin is not used: `builder_margin` is 0.15 `estimate` with ref null (`assumptions/fl-2026q3-v2.yaml:132`), swept 0.10 to 0.20 | S | V20 (source), team lead (value change) | A test that the margin's ref cites the opened FHFC source; any value change is a team-lead decision, not made here |
| 45 | D-1.20 | TAX_AUTH_CD stacking, the s.163.31801 "reported" path, the LOO table; the state-median fallback is Phase S (`engine/b2p/fees.py:12-14`) | M | V20 | `test_fees.py`: a planted TAX_AUTH_CD stack and the reported path |

## Class B, Phase S or statewide (waits for TL-6)

| Item | Missing part | Owner (Phase S) |
| --- | --- | --- |
| D-1.8 | Real backtest scoring on the sealed statewide read (code built, synthetic tests) | V26 WP2 |
| D-1.9 | Leave-county and region-out, RPC folds, residual Moran's I with Holm | V26 / V35 |
| D-2.7 | Connecticut truth lab and its error carried to Utah | V33 |
| D-2.8 | Utah thin-data method | V33 |
| A1-3 | 67-county run at 1, 2, 4 workers | V24-S |
| Phase S parts of rows above | D-1.1 Utah model; D-1.3 shrinkage; D-1.20 state median; D-1.23 ANOVA; D-1.24 hold-out; D-1.26, D-1.29, D-1.31, D-1.37, D-1.38, D-1.40 other counties; D-2.1, D-2.5, D-2.6, D-4.1, D-4.2, D-4.4, D-4.5, D-4.6 statewide scale; D-3.15 UT and NTAD rows; A2-M4 V35 defaults check | V24-S, V35 |

## Class C, post-competition by design

| Item | Missing part | Design or amendment line |
| --- | --- | --- |
| D-1.5 | Bayesian beta challenger | AMENDMENT-A2.md:167 (A2-M4 (e)): "Promotion follows D-1.5 on held-out years not yet read; the 2020-2025 window is spent in V26, so promotion is post-competition by construction." |

## Class D, blocked on a team-lead or counsel decision

| Item | Missing part | Decision |
| --- | --- | --- |
| A2-9 | Jurisdiction x zoning class change table (figma placeholder, `Why.tsx:237`) | Not shipped while k is not set (`docs/reports/v2/session-V30.md:238`): k with counsel |
| A2-M10 | MNL option rule as a registered alternative | Contingent on the V17 gate 3 (AMENDMENT-A2.md:193); STATUS TL13 "A2-e: n/a" |
| A2-11 Y12 | Review-hours log for livelocal.yaml | Team-lead log (AMENDMENT-A2.md:112, lane L0a / L0b) |
| D-4.9 atom tables | Atom tables withheld from the release | Counsel (release checklist item 5) |
| D-3.11 deck and video | Slides and demo video | TL-2, TL-3 (script text drafted on this branch) |
| D-1.21 utility allowance | An official Alachua or Gainesville, FL utility allowance (HUD-52667 schedule, or an energy-consumption-model estimate) | Outbound request to the Gainesville Housing Authority (FL) or the Alachua County Housing Authority: team lead (worklist row 22; sources tried below) |

## D-1.40 statement

The design wording (06-DESIGN D-1.40): "Florida ADUs are a local option (s.163.31771(3)); today = the local ordinance where found, else unknown, shown both ways; ADUs not allowed in n jurisdictions covering x% of eligible lots, unknown in m covering y%."

What the repo holds: `assumptions/baseline-zoning.yaml` gives `adu_status` per jurisdiction and zoning-class row (46 rows), and the status differs between rows of one jurisdiction (for example `11-0100` has rows `allowed with limits`, `not allowed` and `unknown`). So "n jurisdictions where ADUs are not allowed" is not one count per jurisdiction, and no committed file gives the share of eligible lots (DOR use code 001, D-1.28) per status.

Statement as it can be printed today: "Florida ADUs are a local option (s.163.31771(3)); today = the local ordinance where found, else unknown, shown both ways; ADUs not allowed in n jurisdictions covering x% of eligible lots, unknown in m covering y%: n, x, m and y NOT FOUND (the status is recorded per jurisdiction and zoning class in `assumptions/baseline-zoning.yaml`, and no committed count of eligible lots by status exists)." The counts are class-A row 10 (owner V21).

## Sources checked (rows 22 and 44, 2026-11-23)

Access date 2026-11-23 for every page. No file was downloaded beyond the pages read.

**Row 22, D-1.21 utility allowance for Alachua County or Gainesville, FL: NOT FOUND.** The allowance stays 0 (`engine/b2p/setaside.py`, `UTILITY_ALLOWANCE_LABEL`), labelled `estimate` and NOT FOUND.
- Florida Housing Finance Corporation, Utility Allowance page, https://www.floridahousing.org/owners-and-managers/compliance/utility-allowance: titled "Energy Consumption Model Procedures And Forms"; it lists the energy-consumption-model provider list (rev. 04/08/2026) and an estimate and certification form. The page gives no allowance amounts and does not say which source a Live Local property must use.
- Gainesville Housing Authority (Florida): no online HUD-52667 schedule found by web search. The site gainesvillehousing.org is the Gainesville, Georgia authority (750 Pearl Nix Pkwy, Hall County), so it does not apply.
- Alachua County Housing Authority: no online HUD-52667 schedule found by web search.
- Next source to ask: the Gainesville Housing Authority (FL) or the Alachua County Housing Authority for their current HUD-52667 schedule, or an energy-consumption-model estimate from an FHFC-listed provider for a specific property. Until then the sweep is not wired.

**Row 44, D-1.19 builder margin source: FOUND; closed as a recorded deviation (lead decision 2026-11-23: leave `estimate` with the rule noted in `docs/method.md`; the assumption files are not touched).**
- Rule 67-48.0072(16)(a), F.A.C. (Florida Housing Finance Corporation, credit underwriting), in force from 8/13/2026 (https://flrules.org/gateway/ruleNo.asp?id=67-48.0072; rule text https://flrules.org/gateway/readFile.asp?sid=0&tid=31164177&type=1&file=67-48.0072.doc): "the Developer Fee shall be limited to 16 percent of Development Cost", excluding land, operating deficit reserves and acquisition cash reserves or deposits; up to 21 percent for some Competitive Housing Credit developments; general contractor fee (16)(b) at most 14 percent of the actual construction cost. The version effective until 7/10/2025 (Cornell LII copy) has the same 16 percent.
- Not the same quantity as the model's margin: the rule caps a developer fee as a share of Development Cost excluding land; `builder_margin` (0.15, `estimate`, swept 0.10 to 0.20) is the builder's margin on the whole cost total in the pro forma. Citing the rule as its source would mislabel the key (lead decision 2026-11-23).
- Why the ref is not edited on this branch: `assumptions/fl-2026q3-v2.yaml` is generated from `assumptions/fl-2026q3.yaml` by `derive_v2` and carries the v1 file's sha (`engine/tests/test_v21_assumptions_v2.py::test_v2_is_derived_from_the_latest_1_x_and_cannot_drift`), and the set enters every run's input hashes (`engine/b2p/runs.py`, role "assumptions"). Editing the ref, with no value change, would change the assumption sets' hashes and so the run_hash of every new run, while the published runs keep theirs. The lead decided not to make that edit.

