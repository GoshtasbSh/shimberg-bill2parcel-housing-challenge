// The edit panel's meaning controls: which model field the rule sets, how it applies (only the ops that field allows; a reference op
// reads the field's own local table, named here, never typed), the zoning classes it is limited to (the engine's own classes) and,
// for a parking cut, the parcel distance column it reads. Choices come from GET /rules/options. Made by the lead for step 7 of the
// extraction proof plan (2026-11-24).
import { useId, useState } from "react";
import type { Rule, RuleOptions } from "../api/workbench";
import type { Meaning } from "./review";

const OP_TEXT: Record<string, string> = {
  set: "Sets the value",
  at_least: "At least (a floor on today's local value)",
  at_most: "At most (a cap on today's local value)",
  reference: "The highest value local code allows (its local table)",
  scale_of_reference: "A multiple of the highest value local code allows",
};
const DISTANCE_FIELD = "parking_cut_transit_m";

type Props = { rule: Rule; options: RuleOptions; onChange: (meaning: Meaning, unit: string | null) => void };

export function MeaningFields({ rule, options, onChange }: Props): React.JSX.Element {
  const fieldId = useId();
  const opId = useId();
  const distId = useId();
  const [meaning, setMeaning] = useState<Meaning>({});
  const field = meaning.field ?? rule.field;
  const spec = options.fields.find((f) => f.name === field) ?? null;
  const ops = spec ? spec.ops : ["set", "at_least", "at_most"];
  const op = meaning.op ?? rule.op ?? "set";
  const zones = meaning.zoning_classes ?? rule.narrowing?.zoning_classes ?? [];
  const distance = meaning.distance_column ?? rule.distance_column ?? "";

  const update = (next: Meaning): void => {
    const clean = Object.fromEntries(Object.entries(next).filter(([, v]) => v !== undefined)) as Meaning;
    setMeaning(clean);
    const unit = clean.field && clean.field !== rule.field ? (options.fields.find((f) => f.name === clean.field)?.unit ?? null) : null;
    onChange(clean, unit);
  };
  const onField = (name: string): void => {
    const nextOps = options.fields.find((f) => f.name === name)?.ops ?? ["set"];
    update({ ...meaning, field: name === rule.field ? undefined : name, op: meaning.op && !nextOps.includes(meaning.op) ? "set" : meaning.op });
  };
  const onZone = (zone: string, on: boolean): void => {
    const next = on ? [...zones, zone] : zones.filter((z) => z !== zone);
    update({ ...meaning, zoning_classes: [...new Set(next)] });
  };
  const names = options.fields.map((f) => f.name);
  return (
    <div className="wb-meaning">
      <label className="wb-dlglabel" htmlFor={fieldId}>Field</label>
      <select id={fieldId} className="wb-ta mono" value={field} onChange={(e) => onField(e.target.value)}>
        {names.includes(rule.field) ? null : <option value={rule.field}>{`${rule.field} (not read by the model)`}</option>}
        {options.fields.map((f) => <option key={f.name} value={f.name}>{`${f.name} (${f.unit})`}</option>)}
      </select>
      {spec ? <p className="wb-why">{spec.description}</p> : null}
      <label className="wb-dlglabel" htmlFor={opId}>How it applies</label>
      <select id={opId} className="wb-ta" value={ops.includes(op) ? op : "set"} onChange={(e) => update({ ...meaning, op: e.target.value as Meaning["op"] })}>
        {ops.map((o) => <option key={o} value={o}>{OP_TEXT[o] ?? o}</option>)}
      </select>
      {spec?.reference && (op === "reference" || op === "scale_of_reference") ? <p className="wb-why">{`Reads the local table ${spec.reference}.`}</p> : null}
      <fieldset className="wb-zones">
        <legend className="wb-dlglabel">Limited to zoning (none: every class)</legend>
        {options.zoning_classes.map((z) => (
          <label key={z} className="wb-zone">
            <input type="checkbox" checked={zones.includes(z)} onChange={(e) => onZone(z, e.target.checked)} />
            {z}
          </label>
        ))}
      </fieldset>
      {field === DISTANCE_FIELD ? (
        <>
          <label className="wb-dlglabel" htmlFor={distId}>Distance measured to</label>
          <select id={distId} className="wb-ta" value={distance} onChange={(e) => update({ ...meaning, distance_column: (e.target.value || undefined) as Meaning["distance_column"] })}>
            <option value="">Pick one</option>
            {options.distance_columns.map((d) => <option key={d.column} value={d.column}>{`${d.meaning} (${d.column})`}</option>)}
          </select>
        </>
      ) : null}
    </div>
  );
}
