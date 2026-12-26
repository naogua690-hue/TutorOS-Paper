import type { Question, QuestionPart } from "../../../../contracts/types";

interface SubpartProps {
  sp: QuestionPart;
  spIdx: number;
  sIdx: number;
  gIdx: number;
  qIdx: number;
  updateQuestion: (section: number, group: number, question: number, change: (q: Question) => Question) => void;
}

export function SubpartEditor({ sp, spIdx, sIdx, gIdx, qIdx, updateQuestion }: SubpartProps) {
  return (
    <div key={sp.id} className="subpart-row">
      <div className="field-row" style={{ marginBottom: 4 }}>
        <strong style={{ fontSize: 12 }}>({spIdx + 1})</strong>
        <input
          className="input"
          style={{ flex: 1, minWidth: 140 }}
          value={sp.stem}
          placeholder="小题题干"
          onChange={(e) =>
            updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
              ...cur,
              subparts: cur.subparts.map((item, idx) =>
                idx === spIdx ? { ...item, stem: e.target.value } : item
              ),
            }))
          }
        />
        <input
          className="input"
          type="number"
          min={0}
          style={{ width: 64 }}
          value={sp.points_value ?? ""}
          placeholder="分"
          onChange={(e) => {
            const v = parseFloat(e.target.value);
            updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
              ...cur,
              subparts: cur.subparts.map((item, idx) =>
                idx === spIdx
                  ? { ...item, points_value: Number.isFinite(v) && v >= 0 ? v : undefined }
                  : item
              ),
            }));
          }}
        />
        <button
          type="button"
          className="btn btn-sm btn-ghost-danger"
          onClick={() =>
            updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
              ...cur,
              subparts: cur.subparts.filter((_, idx) => idx !== spIdx),
            }))
          }
        >
          删
        </button>
      </div>
      <input
        className="input input-xs"
        style={{ width: "100%" }}
        value={sp.answers.join("；")}
        placeholder="小题答案（多空用分号分隔）"
        onChange={(e) => {
          const arr = e.target.value ? e.target.value.split(/[；;]/) : [];
          updateQuestion(sIdx, gIdx, qIdx, (cur) => ({
            ...cur,
            subparts: cur.subparts.map((item, idx) =>
              idx === spIdx ? { ...item, answers: arr } : item
            ),
          }));
        }}
      />
    </div>
  );
}
