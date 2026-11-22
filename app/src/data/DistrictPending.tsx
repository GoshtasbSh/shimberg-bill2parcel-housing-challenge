// The D-3.3 district card: until the district plan is confirmed, ?geo=district:<id> on the Florida results route shows the district's
// name from the run's validated place list and "District numbers pending plan confirmation", never a number. Session V28 made it
// (BN-2) from F1 kit components with no pixel gate (RUNBOOK-v3 section 5.0); PageState gives it the unknown-run and superseded states.
import { DISTRICT_PENDING } from "../content/results";
import { Card } from "../kit/Card";
import { useDataSource, useRouteRunHash } from "./context";
import { PageState, useFocusH1, useUnit } from "./PageState";
import type { ShellUnit } from "./source";

/** 06-DESIGN D-3.3 (N6) quote; the copy lives in content/results.ts. */
export { DISTRICT_PENDING };

const page: React.CSSProperties = { padding: "24px 16px", maxWidth: 720, margin: "0 auto", color: "var(--text-primary)" };

function Body({ shell, id }: { shell: ShellUnit; id: string }): React.JSX.Element {
  const name = shell.places.find((p) => p.kind === "district" && p.id === id)?.name ?? null;
  return (
    <main id="main" style={page} data-page-state="district_pending">
      <Card as="section">
        <h1 className="t-heading-h1" tabIndex={-1} style={{ margin: 0, outline: "none", overflowWrap: "anywhere" }}>
          {name ?? `${DISTRICT_PENDING}.`}
        </h1>
        {name ? (
          <p className="t-body" style={{ margin: "12px 0 0" }}>
            {`${DISTRICT_PENDING}.`}
          </p>
        ) : null}
      </Card>
    </main>
  );
}

export default function DistrictPending({ id }: { id: string }): React.JSX.Element {
  const src = useDataSource();
  const run_hash = useRouteRunHash();
  const shell = useUnit(() => src.shell(run_hash), [src, run_hash]);
  useFocusH1(undefined, shell.status);
  return <PageState result={shell}>{(s) => <Body shell={s} id={id} />}</PageState>;
}
