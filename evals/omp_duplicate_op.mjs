/** Remove a uniquely identified adjacent copy of a complete source block. */
export function removeAdjacentDuplicate(source, literal) {
  if (typeof source !== "string" || typeof literal !== "string" || !literal || literal.includes("\n")) {
    throw new Error("A single-line literal and UTF-8 source are required");
  }
  const separator = source.includes("\r\n") ? "\r\n" : "\n";
  if (separator === "\r\n" && source.replaceAll("\r\n", "").includes("\n")) {
    throw new Error("Mixed line endings are not supported");
  }
  const lines = source.split(separator);
  const starts = lines.flatMap((line, index) => line.includes(literal) ? [index] : []);
  if (starts.length > 64) throw new Error("Literal matches too many source lines");
  if (starts.length !== 2) throw new Error(`Expected exactly two literal lines; found ${starts.length}`);
  const candidates = [];
  for (let a = 0; a < starts.length; a++) {
    for (let b = a + 1; b < starts.length; b++) {
      const first = starts[a], second = starts[b];
      let length = 0;
      while (length < 500 && second + length < lines.length &&
             lines[first + length] === lines[second + length]) length++;
      const gap = second - first - length;
      if (length < 3 || gap < 0 || gap > 2 ||
          lines.slice(first + length, second).some(line => line.trim())) continue;
      candidates.push({ first, second, length, gap });
    }
  }
  if (candidates.length !== 1) {
    throw new Error(`Expected one adjacent duplicate for the literal; found ${candidates.length}`);
  }
  const { first, second, length } = candidates[0];
  const after = [...lines.slice(0, first + length), ...lines.slice(second + length)].join(separator);
  return { after, first_line: first + 1, duplicate_line: second + 1,
           removed_lines: second + length - (first + length) };
}
