// Session F4. Shared public chrome for the rules and impact note pages.
import type { ShellUnit } from "../../data/source";
import { PublicDesktopShell } from "../../layout/DesktopShell";
import { PublicPhoneShell } from "../../layout/PhoneShell";
import { DeskBar, PhoneBar, PhoneNav, frameKeys, useLinkParams } from "../public/chrome";
import { CompareBreadcrumb, CompareProvenance } from "./CompareChrome";
import "./compare-page.css";

type RunFrameProps = {
  children: React.ReactNode;
  phone: boolean;
  slug: string;
  run: string;
  shell: ShellUnit | null;
  rules?: boolean;
};

export function RunFrame({ children, phone, slug, run, shell, rules }: RunFrameProps): React.JSX.Element {
  const params = useLinkParams(run);
  const frame = frameKeys(slug);
  const current = rules ? "d5" : "d2";
  if (phone) {
    return (
      <PublicPhoneShell figmaKey={slug || undefined} scrollKey={frame.k("Scroll[0]")} flow={!rules}
        top={<PhoneBar slug={slug} shell={shell} current={current} params={params} />}
        nav={<PhoneNav slug={slug} current={rules ? "rules" : "results"} params={params} />}>
        {children}
      </PublicPhoneShell>
    );
  }
  return (
    <PublicDesktopShell figmaKey={slug || undefined}
      top={<DeskBar slug={slug} current={current} params={params} shell={shell} />}
      breadcrumb={rules && slug ? <CompareBreadcrumb frame={frame} title="Rules from the bill" /> : undefined}
      footer={rules && shell ? <CompareProvenance frame={frame} params={params} /> : undefined}>
      {children}
    </PublicDesktopShell>
  );
}
