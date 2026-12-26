export function lineSpans(rawSource: string): Array<[number, number, string]> {
  const spans: Array<[number, number, string]> = [];
  const n = rawSource.length;
  let pos = 0;
  while (pos < n) {
    const nl = rawSource.indexOf("\n", pos);
    let end: number;
    let nextPos: number;
    if (nl === -1) {
      end = n;
      nextPos = n;
    } else {
      end = nl > pos && rawSource[nl - 1] === "\r" ? nl - 1 : nl;
      nextPos = nl + 1;
    }
    spans.push([pos, end, rawSource.slice(pos, end)]);
    pos = nextPos;
  }
  return spans;
}
