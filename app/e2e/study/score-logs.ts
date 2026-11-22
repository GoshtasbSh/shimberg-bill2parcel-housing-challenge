import { readFile } from "node:fs/promises";
import type { StudyLog } from "../../src/study/model.ts";
import { scoreStudy } from "./score.ts";

const paths = process.argv.slice(2);
if (!paths.length) throw new Error("Pass one exported study log path per simulated participant.");

const logs = await Promise.all(paths.map(async (path): Promise<StudyLog> => {
  const log = JSON.parse(await readFile(path, "utf8"));
  if (log?.version !== 1 || !Array.isArray(log.events)) throw new Error(`Invalid study log: ${path}`);
  return log;
}));

process.stdout.write(JSON.stringify({ label: "simulated", ...scoreStudy(logs) }, null, 2) + "\n");
