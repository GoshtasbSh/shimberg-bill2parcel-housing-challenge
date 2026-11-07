// Minimal type declaration for the fontkit package (it ships no types), covering only what the F1 font tests read.
// Session F1 made it (WP1).
declare module "fontkit" {
  export function openSync(path: string): unknown;
}
