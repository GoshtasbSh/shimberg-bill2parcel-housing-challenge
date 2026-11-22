// Session F4. D4 breadcrumb and provenance, using the public link rule.
import { IconChart } from "../../kit/figma-icons/chart";
import { IconMap } from "../../kit/figma-icons/map";
import { IconTable } from "../../kit/figma-icons/table";
import { IconChevronRight } from "../../kit/figma-icons/chevron-right";
import { IconDownload } from "../../kit/figma-icons/download";
import { IconTerminal } from "../../kit/figma-icons/terminal";
import { Stamp } from "../../kit/Stamp";
import { linkTo, type RouteParams } from "../home/links";
import type { frameKeys } from "../public/chrome";

type Frame = ReturnType<typeof frameKeys>;

export function CompareBreadcrumb({ frame, title = "Compare scenarios" }: { frame: Frame; title?: string }): React.JSX.Element {
  const base = "Breadcrumb[0]";
  const bill = frame.at(base, "number");
  const run = frame.at(base, "run_id");
  const date = frame.at(base, "date");
  const crumbs = [
    { key: frame.k(`${base}/Florida[0]`), value: "Florida" },
    bill,
    run,
    { key: frame.k(`${base}/${title}[0]`), value: title },
  ];
  return (
    <div className="compare-breadcrumb">
      {crumbs.map((crumb, i) => crumb ? (
        <span className="compare-crumb" key={crumb.key}>
          {i ? <IconChevronRight size={14} data-figma-key={frame.k(`${base}/Icon/chevron-right[${i - 1}]`)} /> : null}
          <span data-figma-key={crumb.key}>{crumb.value}</span>
        </span>
      ) : null)}
      <span className="compare-bill-status" data-figma-key={date?.key}>{date?.value}</span>
      <Stamp kind="illustrative" figmaKey={frame.k(`${base}/Stamp[0]`)}>Illustrative numbers for design review</Stamp>
    </div>
  );
}

export function CompareProvenance({ frame, params }: { frame: Frame; params: RouteParams }): React.JSX.Element | null {
  const base = "Provenance[0]";
  const provenance = frame.at(base, "run_id");
  const reproduce = linkTo("d7", params);
  if (!provenance && !reproduce) return null;
  return (
    <footer className="compare-provenance">
      {provenance ? (
        <div className="compare-provenance-data">
          <IconTerminal size={14} data-figma-key={frame.k(`${base}/Icon/terminal[0]`)} />
          <span data-figma-key={provenance.key}>{provenance.value}</span>
        </div>
      ) : null}
      {provenance ? (
        <span className="compare-provenance-action" aria-disabled="true">
          <IconDownload size={14} data-figma-key={frame.k(`${base}/Frame[1]/Icon/download[0]`)} />
          <span data-figma-key={frame.k(`${base}/Frame[1]/Get the data[0]`)}>Get the data</span>
        </span>
      ) : null}
      {reproduce ? (
        <a className="compare-provenance-action" href={reproduce}>
          <IconTerminal size={14} data-figma-key={frame.k(`${base}/Frame[2]/Icon/terminal[0]`)} />
          <span data-figma-key={frame.k(`${base}/Frame[2]/Reproduce this run[0]`)}>Reproduce this run</span>
        </a>
      ) : null}
    </footer>
  );
}

const MODES = [
  { label: "Ranked", Glyph: IconChart, icon: "chart" },
  { label: "Maps", Glyph: IconMap, icon: "map" },
  { label: "Table", Glyph: IconTable, icon: "table" },
] as const;

export function CompareModes({ frame }: { frame: Frame }): React.JSX.Element {
  const base = "Body[0]/Frame[0]/Frame[2]";
  return (
    <div className="compare-modes" data-figma-key={frame.k(base)}>
      {MODES.map(({ label, Glyph, icon }, i) => {
        const layer = `${base}/Frame[${i}]`;
        return (
          <span key={label} className={i === 0 ? "compare-mode-active" : undefined} data-figma-key={frame.k(layer)}>
            <Glyph size={15} data-figma-key={frame.k(`${layer}/Icon/${icon}[0]`)} />
            <span data-figma-key={frame.k(`${layer}/${label}[0]`)}>{label}</span>
          </span>
        );
      })}
    </div>
  );
}

export function CompareExportSpecimen({ frame }: { frame: Frame }): React.JSX.Element {
  const base = "Body[0]/Frame[1]/Frame[0]/Frame[0]";
  return (
    <div className="compare-exports">
      {["Download the comparison (PDF)", "CSV"].map((label, i) => (
        <span key={label} className={`btn ${i ? "secondary" : "primary"}`} data-figma-key={frame.k(`${base}/Button[${i}]`)}>
          <span data-figma-key={frame.k(`${base}/Button[${i}]/Label[0]`)}>{label}</span>
        </span>
      ))}
    </div>
  );
}
