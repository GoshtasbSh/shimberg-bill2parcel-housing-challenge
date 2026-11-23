// Session F4 WP1. Benchmarks from the run's validated state Figures.
import { vocabLabel } from "../../api/vocab";
import { Tornado } from "../../charts/Tornado";
import { RankAcrossBeta, type RankRow } from "../../charts/RankAcrossBeta";
import { useDataSource, useRouteRunHash } from "../../data/context";
import { PageState, useFocusH1, useUnit } from "../../data/PageState";
import { Card } from "../../kit/Card";
import { IconCircleSlash } from "../../kit/figma-icons/circle-slash";
import { Seal } from "../../kit/Marks";
import { Stamp } from "../../kit/Stamp";
import { PublicDesktopShell, usePhone } from "../../layout/DesktopShell";
import { PublicPhoneShell } from "../../layout/PhoneShell";
import { DeskBar, FIGMA, PhoneBar, PhoneNav, frameKeys, useLinkParams } from "../public/chrome";
import { DESK_RANK, rankFixture, TORNADO_SPECIMEN } from "./figmaCompare";
import { CompareBreadcrumb, CompareExportSpecimen, CompareModes, CompareProvenance } from "./CompareChrome";
import { comparisonCsv, comparisonPdf, saveFile } from "./exports";
import { scopeName } from "../../content/scope";
import "./compare-page.css";

function SealIcon({ size }: { size?: number }): React.JSX.Element {
  return <IconCircleSlash size={size} data-figma-key="d4/Body[0]/Frame[0]/Frame[0]/Seal (run check)[0]/Frame[0]/Icon/circle-slash[0]" />;
}

/** The runtime ranking (Session V27, lead items a and b): the run's beta sweep unit feeds the ranking across builder response (D-3.16 e;
 *  a run without one says not computed), and the comparison PDF and CSV hold the same validated rows and ranks, with the run_hash. */
function RuntimeRank({ rows, run, scope = null }: { rows: readonly RankRow[]; run: string; scope?: string | null }): React.JSX.Element {
  const source = useDataSource();
  const unit = useUnit(() => source.sweep(run), [source, run]);
  // The ranking keeps one position and type while the sweep loads (busy marker as a sibling), so its rows are not remounted when it arrives.
  if (unit.status === "pending") return <><RankAcrossBeta rows={rows} sweepPending /><div aria-busy="true" /></>;
  const sweep = unit.status === "ok" || unit.status === "superseded" ? unit.figure.sweep : null;
  const name = `comparison-${run.slice(0, 8)}`;
  return (
    <>
      <RankAcrossBeta rows={rows} sweep={sweep ?? undefined} sweepFailed={unit.status === "refused" && !unit.absent} />
      <div className="compare-exports">
        <button type="button" className="btn primary" onClick={() => saveFile(`${name}.pdf`, comparisonPdf(rows, sweep, run, scope), "application/pdf")}>
          Download the comparison (PDF)
        </button>
        <button type="button" className="btn secondary" onClick={() => saveFile(`${name}.csv`, comparisonCsv(rows, sweep, run), "text/csv;charset=utf-8")}>
          Download the comparison (CSV)
        </button>
      </div>
    </>
  );
}

export default function Compare(): React.JSX.Element {
  const source = useDataSource();
  const run = useRouteRunHash();
  const result = useUnit(() => source.shell(run), [source, run]);
  const phone = usePhone();
  const params = useLinkParams(run);
  const slug = FIGMA ? (phone ? "m6" : "d4") : "";
  const frame = frameKeys(slug);
  const shell = result.status === "ok" || result.status === "superseded" ? result.figure : null;
  useFocusH1(undefined, result.status);

  const introPath = "Body[0]/Frame[0]/Frame[0]";
  const question = frame.at(introPath, "number");
  const heading = frame.nodes.find((node) => node.key.startsWith(`${slug}/${introPath}/How does `));
  const axis = frame.nodes.filter((node) => node.key.startsWith(phone ? "m6/Scroll[0]/Axis[0]/" : `d4/${DESK_RANK}/Frame[7]/Frame[1]/`));
  const legend = frame.nodes.find((node) => node.key.startsWith(phone ? "m6/Scroll[0]/Dot:" : `d4/${DESK_RANK}/Frame[8]/Every scenario`));
  const seal = `${introPath}/Seal (run check)[0]`;
  const sealOverline = frame.at(`${seal}/Frame[1]`, "run_id");
  const sealDetail = frame.at(`${seal}/Frame[1]`, "number");
  const flipPath = "Body[0]/Frame[1]/Frame[0]/What would flip the ranking[0]";
  const sensitivity = import.meta.env.MODE === "figma"
    ? frame.k("Body[0]/Frame[1]/Frame[0]/Sensitivity (HB 1389)[0]")
    : undefined;
  const flip = frame.at(flipPath);
  const designRows = slug ? rankFixture(slug, frame.nodes) : null;
  const body = (
    <PageState result={result}>
      {(shell) => {
        const rows = shell.state.filter((figure) => figure.side === null && figure.stamp !== "method_variant_not_backtested" &&
          figure.baseline_status !== "method_variant_not_backtested");
        return (
          <main className={`compare-page${phone ? " compare-phone" : ""}`}>
            {question ? <p className="t-label-overline" data-figma-key={question.key}>{question.value}</p> : null}
            <h1 className="t-heading-h1" data-figma-key={phone ? frame.k("Scroll[0]/Compare scenarios[0]") : heading?.key}>
              {heading?.value ?? "Compare scenarios"}
            </h1>
            {designRows ? (
              <>
                <Stamp kind="not-backtested" figmaKey={frame.k(phone ? "Scroll[0]/Stamp[0]" : `${introPath}/Frame[0]/Stamp[0]`)}>
                  {vocabLabel("stamp", "builder_response_not_backtested")}
                </Stamp>
                {phone ? (
                  <div className="compare-axis">
                    {axis.map((node) => <span key={node.key} data-figma-key={node.key}>{node.value}</span>)}
                    <span className="compare-axis-t" data-figma-key={frame.k("Scroll[0]/Axis[0]/T[0]")}>T</span>
                  </div>
                ) : null}
                {sealOverline ? (
                  <div className="compare-seal">
                    <Seal figmaKey={frame.k(seal)} overline={sealOverline.value}
                      status={vocabLabel("stamp", "backtest_not_passed")} detail={sealDetail?.value} icon={SealIcon} />
                    <CompareModes frame={frame} />
                  </div>
                ) : null}
                <div className={phone ? undefined : "compare-columns"}>
                  <RankAcrossBeta rows={rows} fixture={{ phone, rows: designRows, figmaKey: phone ? undefined : frame.k(DESK_RANK), axis, legend }} />
                  {flip && sensitivity ? (
                    <aside className="compare-side">
                      <section className="compare-flip" data-figma-key={frame.k(flipPath)}>
                        <h2 className="t-label-overline" data-figma-key={frame.k(`${flipPath}/What would flip the ranking[0]`)}>What would flip the ranking</h2>
                        <p className="compare-flip-lead" data-figma-key={flip.key}>{flip.value}</p>
                        <p data-figma-key={frame.k(`${flipPath}/That value is inside the cited range, so the order of the top three is not settled.[0]`)}>
                          That value is inside the cited range, so the order of the top three is not settled.
                        </p>
                      </section>
                      <Tornado specimen={{ figmaKey: sensitivity, rows: TORNADO_SPECIMEN }} />
                      <CompareExportSpecimen frame={frame} />
                    </aside>
                  ) : null}
                </div>
                {phone && legend ? <p className="compare-legend" data-figma-key={legend.key}>{legend.value}</p> : null}
              </>
            ) : rows.length > 0 ? <RuntimeRank rows={rows} run={run} scope={scopeName(shell.places)} /> : <Card>{vocabLabel("source_status", "not_computed")}</Card>}
            {phone ? <CompareProvenance frame={frameKeys("")} params={params} /> : null}
          </main>
        );
      }}
    </PageState>
  );
  if (phone) {
    return (
      <PublicPhoneShell figmaKey={slug || undefined} scrollKey={frame.k("Scroll[0]")}
        top={<PhoneBar slug={slug} shell={shell} current="d2" params={params} />}
        nav={<PhoneNav slug={slug} current="results" params={params} />}>
        {body}
      </PublicPhoneShell>
    );
  }
  return (
    <PublicDesktopShell
      figmaKey={slug || undefined}
      top={<DeskBar slug={slug} shell={shell} current="d2" params={params} />}
      breadcrumb={slug ? <CompareBreadcrumb frame={frame} /> : undefined}
      footer={shell ? <CompareProvenance frame={frame} params={params} /> : undefined}
    >
      {body}
    </PublicDesktopShell>
  );
}
