/** Serialized spans count Unicode code points. DOM and JS use UTF-16 units. */
export function sourceOffsets(text: string) {
  const pairs: number[] = [];
  for (const match of text.matchAll(/[\uD800-\uDBFF][\uDC00-\uDFFF]/g)) pairs.push(match.index!);
  function before(offset: number, codePoints: boolean) {
    let lo = 0, hi = pairs.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (pairs[mid] - (codePoints ? mid : 0) < offset) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }
  function toUtf16(cp: number) { return cp + before(cp, true); }
  function toCodePoint(unit: number) { return unit - before(unit, false); }
  return { toUtf16, toCodePoint, slice: (start: number, end: number) => text.slice(toUtf16(start), toUtf16(end)) };
}
