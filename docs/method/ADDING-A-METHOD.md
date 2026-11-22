# Adding a method

This guide lists the steps to add a method to a built slot of the engine's methods registry (AMENDMENT-A2 A2-M8). It describes only the slots that exist in code. It is generated from code by tools/make_docs.py; run make docs, do not edit (Session V34).

## Steps

1. Open and quote the source (AMENDMENT-A1 A1-5): page, table or equation, with the URL and the access date. If there is none, say so: the entry then carries the label 'design choice, no published source'.
2. Write the callable in `engine/b2p/methods.py` to the slot's contract below (vectorised over draws and atoms; no branch per atom or draw).
3. Add the registry row (`MethodSpec` in the slot's table) and the citation row (`CITATIONS` in the same file), with its contract, formula, tests and bench row.
4. Declare `monotone_in_z` (permits the ARCH-12 settle) and `needs_refit` (the method needs its own alpha fit).
5. Pass the conformance suite (`engine/tests/test_methods.py`, `engine/tests/test_hazard.py`) and the registry gate of `make docs`.
6. Bench before and after (`make bench`); revert the change on a confirmed regression.
7. Run a method variant on Alachua (`b2p run variant`, once built) and report it.
8. Never edit the defaults (`DEFAULTS`, AMENDMENT-A2 A2-M4): a new method is an option, fixed in advance, never a silent switch.

Never registered (A2-M14, enforced by the registry gate): the old margin g = (RLV - acquisition) / cost, the retired take_up_rate keys, the veto keys and the 55-60% carry balance. No free-text formula field and no runtime plugin loading.

## Built slots

| slot | default | registered methods | contract |
|---|---|---|---|
| option_rule | smooth_max@2.0.0 | max_g@1.0.0, smooth_max@2.0.0, max_units@1.0.0 (no callable) | fn(g, alpha, shock, beta, county, units, cls, valid) -> (by_class, keep). g (d, m, k) float64 margin per option, -inf in an invalid slot; alpha (d, counties, c) the class intercepts and shock (d, counties) the draw's shock; beta (d,); county (m,) int64; units (m, k) float64 (the lot's units x the atom's parcels); cls (m, k) int64 class index; valid (m, k) bool. by_class (d, m, c) is the expected five-year units per class; keep (d, m) the probability that a lot is not redeveloped in five years. |
| demand_ceiling | bebr_identity@1.0.0 | bebr_identity@1.0.0, none@1.0.0 | fn(total, ceiling) -> capped. total (rows, d) float64 five-year units; ceiling (rows,) float64 five-year ceiling per row; capped (rows, d). |

## Registered methods

| slot | method | version | default | callable | monotone_in_z | needs_refit | citation | tests | bench row |
|---|---|---|---|---|---|---|---|---|---|
| option_rule | max_g | 1.0.0 | no | `b2p.methods.max_g` | yes | no | design choice, no published source | `engine/tests/test_hazard.py::test_max_g_matches_the_v16_oracle`; `engine/tests/test_hazard.py::test_atoms_match_brute_force_per_parcel` | hazard_evaluate |
| option_rule | smooth_max | 2.0.0 | yes | `b2p.methods.smooth_max` | no | yes | design choice, no published source | `engine/tests/test_v21_smooth.py::test_the_rule_matches_a_per_atom_oracle_loop`; `engine/tests/test_v21_smooth.py::test_engine_class_units_match_b2p_smooth_with_no_shock` | hazard_evaluate |
| option_rule | max_units | 1.0.0 | no | `none` | no | yes | design choice, no published source | `engine/tests/test_methods.py::test_the_legacy_max_units_choice_has_no_hazard_callable` | none |
| demand_ceiling | bebr_identity | 1.0.0 | yes | `b2p.methods.bebr_identity` | yes | no | A1-5a-6: BEBR Estimates of Population 2025 p.6 (P = H x PPH + GQ); Census HVS definitions p.5; CRS IN12628 (2025) p.1 | `engine/tests/test_hazard.py::test_demand_ceiling_caps_the_sum` | hazard_evaluate |
| demand_ceiling | none | 1.0.0 | no | `b2p.methods.none` | yes | no | design choice, no published source | `engine/tests/test_hazard.py::test_no_ceiling_passes_the_sum` | hazard_evaluate |
