// Test helper: the source text of the ARCH-4 HEX64 pattern in app/src/api/validate.ts, read from the file so the DataSource check is
// proved to use the very same pattern (validate.ts does not export it, and V09 owns that file). Session F2 made it (WP3).
import { readFileSync } from "node:fs";
import { join } from "node:path";

const text = readFileSync(join(__dirname, "..", "api", "validate.ts"), "utf8");
export const HEX64_SOURCE = /const HEX64 = \/(.+)\/;/.exec(text)?.[1] ?? "missing";
