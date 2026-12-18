import { useState } from "react";
import type { PaperDocument, ParseResponse } from "../../../contracts/types";
import { parseText } from "../api";

const SAMPLE_MATH = `标题：2026年春季九年级数学阶段测验
学科：math
大题：一、选择题 | single_choice | 4
说明：请选出每题最符合题意的一项。

1. 已知二次函数 $y = x^2 - 4x + 3$，则其顶点坐标为（ ）
A. $(2, -1)$
B. $(-2, -1)$
C. $(2, 1)$
D. $(-2, 1)$
答案：A
解析：配方得 $y = (x - 2)^2 - 1$，故顶点坐标为 $(2, -1)$。

2. 若方程 $x^2 - 2x + k = 0$ 有两个不相等的实数根，则 $k$ 的取值范围是（ ）
A. $k < 1$
B. $k \\le 1$
C. $k > 1$
D. $k \\ge 1$
答案：A
解析：判别式 $\\Delta = 4 - 4k > 0$，解得 $k < 1$。
`;

const SAMPLE_ENGLISH = `标题：2026年春季八年级英语阅读理解专练
学科：english
大题：Part I Reading Comprehension | reading | 2
说明：Read the passage and choose the best answer.
材料：
Tom likes reading books in the school library every afternoon. Yesterday he borrowed a science book about space.
材料结束

1. Where does Tom like reading books?
A. At home
B. In the school library
C. In the park
D. On the bus
答案：B
解析：原文明确提到 "in the school library"。

2. What kind of book did Tom borrow yesterday?
A. A history book
B. A storybook
C. A science book
D. A math book
答案：C
解析：原文提到 "a science book about space"。
组结束
`;

interface PasteImportProps {
  subjectId: string;
  preset: "a4_1" | "b4_2";
  showBindingLine: boolean;
  onConfirmImport: (draft: PaperDocument, issues: ParseResponse["checks"]["issues"]) => void;
}

export function PasteImport({
  subjectId,
  preset,
  showBindingLine,
  onConfirmImport,
}: PasteImportProps) {
  const [expanded, setExpanded] = useState(false);
  const [rawText, setRawText] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [parseResult, setParseResult] = useState<ParseResponse | null>(null);

  async function handleParse() {
    if (!rawText.trim()) {
      setError("请先粘贴题目文本或加载示例。");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await parseText({
        raw_source: rawText,
        subject_id: subjectId,
        entry: "paste",
        preset,
        show_binding_line: showBindingLine,
      });
      setParseResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "识别失败");
    } finally {
      setLoading(false);
    }
  }

  function handleLoadSample(kind: "math" | "english") {
    setExpanded(true);
    setRawText(kind === "math" ? SAMPLE_MATH : SAMPLE_ENGLISH);
    setParseResult(null);
    setError(null);
  }

  return (
    <div className="card">
      <div className="card-header">
        <span className="card-title">导入题目</span>
        <div className="topbar-group">
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setExpanded((v) => !v)}
          >
            {expanded ? "收起粘贴区" : "粘贴已有题目"}
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => handleLoadSample(subjectId === "english" ? "english" : "math")}
          >
            加载示例
          </button>
        </div>
      </div>

      {expanded && (
        <div>
          <textarea
            className="textarea"
            rows={6}
            placeholder="粘贴试卷或题目文本，支持题号、选项 A-H、答案、解析及 [Passage] 共享材料..."
            value={rawText}
            onChange={(e) => setRawText(e.target.value)}
          />
          <div className="field-row" style={{ marginTop: 8, marginBottom: 0 }}>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={handleParse}
              disabled={loading}
            >
              {loading ? "识别中..." : "识别"}
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => handleLoadSample("math")}
            >
              数学示例
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => handleLoadSample("english")}
            >
              英语示例
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="issue-item error" style={{ marginTop: 8 }}>
          {error}
        </div>
      )}

      {parseResult && (
        <div
          style={{
            marginTop: 10,
            padding: 10,
            background: "var(--surface-muted)",
            borderRadius: 6,
          }}
        >
          <div className="field-row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
            <span style={{ fontWeight: 600, fontSize: 13 }}>
              识别结果：{parseResult.summary.question_count} 题 · 待归位{" "}
              {parseResult.summary.unparsed_count} · 缺答案{" "}
              {parseResult.summary.missing_answer_count}
            </span>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => {
                onConfirmImport(parseResult.draft, parseResult.checks?.issues ?? []);
                setParseResult(null);
                setExpanded(false);
              }}
            >
              确认导入
            </button>
          </div>
          {parseResult.warnings && parseResult.warnings.length > 0 && (
            <ul style={{ margin: "4px 0 0 16px", padding: 0, fontSize: 12, color: "var(--warning)" }}>
              {parseResult.warnings.map((w, i) => (
                <li key={i}>{w.message}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
