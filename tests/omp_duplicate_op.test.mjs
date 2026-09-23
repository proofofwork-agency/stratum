import { expect, test } from "bun:test";
import { removeAdjacentDuplicate } from "../stratum/omp_duplicate_op.mjs";

test("removes only the second complete adjacent copy", () => {
  const source = ["before", "if (ready) {", "  run();", "}", "", "if (ready) {", "  run();", "}", "after"].join("\n");
  const edit = removeAdjacentDuplicate(source, "if (ready) {");
  expect(edit.after).toBe(["before", "if (ready) {", "  run();", "}", "after"].join("\n"));
  expect(edit.first_line).toBe(2);
  expect(edit.duplicate_line).toBe(6);
  expect(edit.removed_lines).toBe(4);
});

test("preserves CRLF and rejects near matches or ambiguous copies", () => {
  const block = ["if (ready) {", "  run();", "}"].join("\r\n");
  expect(removeAdjacentDuplicate(`${block}\r\n\r\n${block}\r\nnext`, "if (ready) {").after)
    .toBe(`${block}\r\nnext`);
  expect(() => removeAdjacentDuplicate("if (ready) {\n  run();\n}\n\nif (ready) {\n  stop();\n}", "if (ready) {")).toThrow();
  expect(() => removeAdjacentDuplicate(`${block}\r\n${block}\r\n${block}`, "if (ready) {")).toThrow();
});

test("bounds broad literals", () => {
  const source = Array.from({ length: 65 }, (_, index) => `match ${index}`).join("\n");
  expect(() => removeAdjacentDuplicate(source, "match")).toThrow("too many");
});
