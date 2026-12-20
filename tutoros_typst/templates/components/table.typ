#let universal-table(columns, headers, rows, repeat-header: true, caption: none, breakable: true) = {
  let body = table(columns: columns, stroke: 0.45pt + luma(165), inset: 4pt,
    ..if headers.len() > 0 { (table.header(repeat: repeat-header, ..headers),) } else { () },
    ..rows)
  if breakable {
    if caption != none { block(sticky: true, align(center, caption)) }
    body
  } else {
    block(width: 100%, breakable: false)[
      #if caption != none { align(center, caption) }
      #body
    ]
  }
}
