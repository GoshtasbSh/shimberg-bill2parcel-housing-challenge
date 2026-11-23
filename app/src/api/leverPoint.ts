// The lever point schema the engine writes (engine/b2p/levers.py POINT_SCHEMA). /3 added each Figure's no-feedback line and /4 each
// difference Figure's chance SEs; both only add fields. The workbench slider (W6) and the published site read points through this one
// value, and lever-point-schema.test.ts fails when it differs from the engine's (lead 2026-11-23: the app still read /2, so every slider
// move answered "the point has another schema").
export const LEVER_POINT_SCHEMA = "b2p.lever_point/4";
