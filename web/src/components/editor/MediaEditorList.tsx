import { mediaLabel, withCaption } from "../../../../packages/paper-core/src/filter";
import type { MediaItem } from "../../../../contracts/types";
import { readLayer } from "../../../../packages/paper-core/src/overlay";
import { FigureEditor } from "./FigureEditor";
import { AssetImage } from "../AssetImage";

export function MediaEditorList({
  media,
  onUpdate,
}: {
  media: MediaItem[];
  onUpdate: (next: MediaItem[]) => void;
}) {
  if (!media || media.length === 0) return null;

  return (
    <div className="media-editor-list">
      {media.map((m, mIdx) => {
        if (m.type === "image") {
          return (
            <div key={mIdx+":"+m.asset_id} className="media-chip">
              <AssetImage
                assetId={m.asset_id}
                alt={mediaLabel(m.alt).caption || "题图"}
                className="media-thumb"
              />
              <div className="media-chip-meta">
                {mediaLabel(m.alt).prefix}
                <input
                  className="input input-xs"
                  value={mediaLabel(m.alt).caption}
                aria-label={mediaLabel(m.alt).prefix + "图片说明"}
                  placeholder="图片说明"
                  onChange={(e) => {
                    const next = media.map((item, idx) =>
                      idx === mIdx && item.type === "image"
                        ? { ...item, alt: withCaption(item.alt, e.target.value) }
                        : item
                    );
                    onUpdate(next);
                  }}
                />
                <button
                  type="button"
                  className="btn btn-sm btn-ghost-danger"
                  onClick={() => onUpdate(media.filter((_, idx) => idx !== mIdx))}
                >
                  移除图片
                </button>
              </div>
              <FigureEditor key={mediaLabel(m.alt).prefix+JSON.stringify(readLayer(m))} image={m} apply={next=>onUpdate(media.map((item,i)=>i===mIdx?next:item))}/>
            </div>
          );
        }

        // Table media editor
        return (
          <div key={mIdx} className="table-editor-box">
            <div className="field-row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
              <span className="muted" style={{ fontWeight: 600 }}>
                表格 ({m.rows.length} 行 × {m.rows[0]?.length ?? 0} 列)
              </span>
              <div className="topbar-group">
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    const cols = m.rows[0]?.length || 3;
                    const nextRows = [...m.rows, Array.from({ length: cols }, () => "")];
                    onUpdate(
                      media.map((item, idx) =>
                        idx === mIdx ? { ...item, rows: nextRows } : item
                      )
                    );
                  }}
                >
                  + 行
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    const nextRows = m.rows.map((row) => [...row, ""]);
                    onUpdate(
                      media.map((item, idx) =>
                        idx === mIdx ? { ...item, rows: nextRows } : item
                      )
                    );
                  }}
                >
                  + 列
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-ghost-danger"
                  onClick={() => onUpdate(media.filter((_, idx) => idx !== mIdx))}
                >
                  删表
                </button>
              </div>
            </div>
            <div style={{ overflowX: "auto" }}>
              <table className="mini-edit-table">
                <tbody>
                  {m.rows.map((row, rIdx) => (
                    <tr key={rIdx}>
                      {row.map((cell, cIdx) => (
                        <td key={cIdx}>
                          <input
                            className="input input-xs"
                            style={{ width: "100%", minWidth: 64 }}
                            value={cell}
                            onChange={(e) => {
                              const nextRows = m.rows.map((r, ri) =>
                                ri === rIdx
                                  ? r.map((c, ci) => (ci === cIdx ? e.target.value : c))
                                  : r
                              );
                              onUpdate(
                                media.map((item, idx) =>
                                  idx === mIdx ? { ...item, rows: nextRows } : item
                                )
                              );
                            }}
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}
    </div>
  );
}
