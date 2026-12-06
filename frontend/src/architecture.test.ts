// Layer rule (see CLAUDE.md): src/domain stays free of UI, DOM, network and adapter code.
import { describe, expect, it } from "vitest";
const sources = import.meta.glob(["./domain/**/*.ts", "!./domain/**/*.test.ts"], {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

const BANNED_IMPORTS = [/^react/, /^d3-/, /^elkjs/, /^\.\.\/components/, /^\.\.\/api/, /^\.\.\/App/];
const BANNED_GLOBALS = /\b(fetch|window|document|localStorage|XMLHttpRequest)\s*[.(]/;

function violations(files: Record<string, string>): string[] {
  const found: string[] = [];
  for (const [file, text] of Object.entries(files)) {
    for (const match of text.matchAll(/^\s*import\s+(type\s+)?[^'"]*['"]([^'"]+)['"]/gm)) {
      const [, typeOnly, spec] = match;
      if (!typeOnly && BANNED_IMPORTS.some((rule) => rule.test(spec))) found.push(`${file} imports ${spec}`);
    }
    if (BANNED_GLOBALS.test(text)) found.push(`${file} uses a browser/network global`);
  }
  return found;
}

describe("frontend domain layer", () => {
  it("scans the domain sources", () => {
    expect(Object.keys(sources).length).toBeGreaterThan(0);
  });

  it("has no UI, DOM or network dependencies", () => {
    expect(violations(sources)).toEqual([]);
  });

  it("detects a planted violation", () => {
    expect(violations({ "bad.ts": 'import { useState } from "react";\nfetch("/api");' })).toEqual([
      "bad.ts imports react",
      "bad.ts uses a browser/network global",
    ]);
  });
});
