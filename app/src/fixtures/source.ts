// FixtureSource: the design fixture (app/src/fixtures/design-v2/, made by pnpm fixtures:design) in the Vite mode figma only,
// and the committed synthetic fixtures (app/src/fixtures/synthetic/*.json) in any mode. Session F1 made it (WP3).
// The design fixture loads only through import.meta.glob behind the mode check, so typecheck and build pass when the folder is absent.
export type DesignField = { key: string; field: string; value: string };
export type DesignFixture = { frame: string; data: DesignField[]; copy_count: number };
export type SyntheticFixture = { synthetic: true; fields: Array<{ field: string; value: string }> };

const design: Record<string, DesignFixture> =
  import.meta.env.MODE === "figma"
    ? import.meta.glob<DesignFixture>(["./design-v2/[dms]*.json", "./design-v2/workbench/*.json"], { eager: true, import: "default" })
    : {};
const synthetic = import.meta.glob<SyntheticFixture>("./synthetic/*.json", { eager: true, import: "default" });

/** Frame slugs the design fixture holds (empty outside the figma mode or on a clean checkout). */
export function designFrames(): string[] {
  if (import.meta.env.MODE !== "figma") return [];
  return Object.values(design).map((d) => d.frame);
}

export function designFixture(frame: string): DesignFixture | undefined {
  if (import.meta.env.MODE !== "figma") return undefined;
  return Object.values(design).find((d) => d.frame === frame);
}

/** The value a design-fixture text node carries, by its full data-figma-key. */
export function designValue(frame: string, key: string): string | undefined {
  return designFixture(frame)?.data.find((f) => f.key === key)?.value;
}

export function syntheticFixture(name: string): SyntheticFixture | undefined {
  return synthetic[`./synthetic/${name}.json`];
}
