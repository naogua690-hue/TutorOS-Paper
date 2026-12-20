#let answer-area(kind, lines, height-mm: none, prompt-label: none, columns: none, start-cells: 0) = {
  if kind == "none" { return }
  if prompt-label != none { block(sticky: true, prompt-label) }
  let height = if height-mm == none { lines * 7mm } else { height-mm }
  let rule = 0.5pt + luma(155)
  if kind == "box" { block(width: 100%, height: height, stroke: rule) }
  else if kind == "lines" {
    for i in range(lines) { block(width: 100%, height: height / lines, spacing: 0pt, stroke: (bottom: rule)) }
    v(5pt)
  } else if columns != none {
    let cell = height / lines
    let cells = ()
    let row-heights = ()
    for r in range(lines) {
      row-heights.push(cell)
      for _ in range(columns) {
        cells.push([])
      }
      let count = start-cells + (r + 1) * columns
      let show-mark = columns == 20 and (calc.rem(count, 200) == 0 or (start-cells == 0 and lines <= 16 and count == 100))
      if show-mark {
        row-heights.push(3.8mm)
        cells.push(table.cell(
          colspan: columns,
          align: right + horizon,
          inset: (x: 1pt, y: 0pt),
          stroke: (top: rule, bottom: if r + 1 < lines { rule } else { none }, left: none, right: none),
          text(size: 7pt, fill: luma(100))[#str(count)字],
        ))
      }
    }
    v(8pt)
    align(center, table(columns: (cell,) * columns, rows: row-heights, inset: 0pt, stroke: rule, ..cells))
  } else {
    layout(size => {
      let n = calc.max(1, int(calc.floor(size.width / 7mm)))
      table(columns: (1fr,) * n, rows: height / lines, inset: 0pt, stroke: rule, ..(([],) * (n * lines)))
    })
  }
}
