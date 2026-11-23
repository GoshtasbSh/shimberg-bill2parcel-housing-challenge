// Tests the router basename taken from Vite's base (BASE_URL), so the static judged site can be served
// under a path such as a GitHub Pages project site (/bill2parcel/). Session V23 (deploy task) made them.
import { describe, expect, it } from "vitest";
import { prefixed, routerBasename, withBase } from "./basename";

describe("routerBasename", () => {
  it("is the root for the default base", () => {
    expect(routerBasename("/")).toBe("/");
    expect(routerBasename("")).toBe("/");
  });
  it("drops the trailing slash of a path base", () => {
    expect(routerBasename("/bill2parcel/")).toBe("/bill2parcel");
    expect(routerBasename("/a/b/")).toBe("/a/b");
  });
  it("treats a relative base as the root, since routes need an absolute path", () => {
    expect(routerBasename("./")).toBe("/");
  });
});

describe("prefixed", () => {
  it("keeps every href in the default build", () => {
    expect(prefixed("/", "/")).toBe("/");
    expect(prefixed("/fl/hb/r?view=map", "/")).toBe("/fl/hb/r?view=map");
  });
  it("puts a root path under a path base once", () => {
    expect(prefixed("/", "/bill2parcel/")).toBe("/bill2parcel/");
    expect(prefixed("/fl/hb/r/rules", "/bill2parcel/")).toBe("/bill2parcel/fl/hb/r/rules");
    expect(prefixed("/bill2parcel/x", "/bill2parcel/")).toBe("/bill2parcel/x");
  });
  it("leaves other links alone", () => {
    for (const h of ["https://example.org/", "#main", "mailto:a@b.c", "//cdn.example/x", "results"]) {
      expect(prefixed(h, "/bill2parcel/")).toBe(h);
    }
  });
});

describe("withBase", () => {
  it("is the identity in the default build (base /)", () => {
    expect(withBase("/fl/hb/r/rules")).toBe("/fl/hb/r/rules");
  });
});
