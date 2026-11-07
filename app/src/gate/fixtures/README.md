Synthetic Figure fixtures for the ARCH-17 runtime validator and refusal gate tests (app/src/api/validate.test.ts, app/src/gate/gate.test.tsx).
Session V09 made them with b2p.figure (the valid files pass the engine's pydantic AnswersFile and Figure); every number is synthetic, made up for tests, never real data, and none is Figma text.
Each planted file is the valid answers file with one change: schema_version 2.0.0, no coverage_tier on a county, no pooled_gate_passed on the state Figure, or no backtest_pass key on a county.
