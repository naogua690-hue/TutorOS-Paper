import { PromptDialog } from "./PromptDialog";
import { useState } from "react";
import type { PaperDocument, ParseResponse } from "../../../contracts/types";
import { parseText } from "../api";
import { parsePasteTextOffline } from "../../../packages/paper-core/src/parser";

const SAMPLE_MATH = `标题：2026年春季九年级数学阶段测验
大题：选择题 | choice | 4
说明：本大题共2小题，每小题4分，请选出最符合题意的一项。

1. 已知二次函数 $y = x^2 - 4x + 3$，则其顶点坐标为（ ）
A. $(2, -1)$
B. $(-2, -1)$
C. $(2, 1)$
D. $(-2, 1)$
答案：A
解析：配方得 $y = (x - 2)^2 - 1$，故顶点坐标为 $(2, -1)$。

2. 若一元二次方程 $x^2 - 2x + k = 0$ 有两个不相等的实数根，则 $k$ 的取值范围是（ ）
A. $k < 1$
B. $k \\le 1$
C. $k > 1$
D. $k \\ge 1$
答案：A
解析：判别式 $\\Delta = (-2)^2 - 4k = 4 - 4k > 0$，解得 $k < 1$。

大题：解答题 | solution | 10
说明：请写出必要的演算过程或推理步骤。

3. 解方程：$\\frac{x - 1}{2} - \\frac{2x + 1}{3} = 1$。
答案：$x = -11$
解析：去分母两边同乘 $6$ 得 $3(x - 1) - 2(2x + 1) = 6$，化简得 $-x - 5 = 6$，解得 $x = -11$。
`;

const SAMPLE_ENGLISH = `标题：2026年春季八年级英语阅读理解专练
大题：Part I Reading Comprehension | reading | 2
说明：Read the passage carefully and choose the best answer for each question.
材料：
Tom enjoys spending his afternoons in the school library. Last Tuesday, he discovered an illustrated book about deep-sea exploration and took careful notes for his science presentation.
材料结束

1. Where does Tom like to spend his afternoons?
A. At the sports center
B. In the school library
C. In the city park
D. At the music hall
答案：B
解析：原文第一句明确提到 "in the school library"。

2. Why did Tom take careful notes from the book?
A. For a math competition
B. For a history essay
C. For his science presentation
D. For a book club party
答案：C
解析：原文提到 "took careful notes for his science presentation"。
组结束
`;

interface PasteImportProps {
  subjectId: string;
  preset: "a4_1" | "b4_2";
  showBindingLine: boolean;
  grade?: string;
  offlineMode?: boolean;
  onConfirmImport: (draft: PaperDocument, issues: ParseResponse["checks"]["issues"]) => void;
}

export function PasteImport({
  subjectId,
  preset,
  showBindingLine,
  grade,
  offlineMode = false,
  onConfirmImport,
}: PasteImportProps) {
  const [expanded, setExpanded] = useState(false);
  const [showSyntaxHelp, setShowSyntaxHelp] = useState(false);
  const [rawText, setRawText] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [parseResult, setParseResult] = useState<ParseResponse | null>(null);

  async function runParse(text: string, targetSubject: string) {
    if (!text.trim()) {
      setError("请先粘贴题目文本或加载示例。");
      return;
    }
    setLoading(true);
    setParseResult(null);
    setError(null);
    try {
      if (offlineMode) {
        const offlineRes = parsePasteTextOffline(text, {
          subject_id: targetSubject,
          entry: "paste",
          preset,
          show_binding_line: showBindingLine,
        });
        setParseResult({
          draft: offlineRes.draft,
          summary: offlineRes.summary,
          warnings: offlineRes.warnings,
          checks: {
            error_count: 0,
            warning_count: offlineRes.warnings.length,
            issues: [],
          },
        });
      } else {
        const res = await parseText({
          raw_source: text,
          subject_id: targetSubject,
          entry: "paste",
          preset,
          show_binding_line: showBindingLine,
        });
        setParseResult(res);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "识别失败");
    } finally {
      setLoading(false);
    }
  }

  function handleLoadSample(kind: "math" | "english") {
    const sample = kind === "math" ? SAMPLE_MATH : SAMPLE_ENGLISH;
    setExpanded(true);
    setRawText(sample);
    setParseResult(null);
    setError(null);
    void runParse(sample, kind);
  }

  return (
    <div className="card card-import">
      <div className="card-header">
        <div className="card-header-title">
          <span className="card-title">粘贴导入</span>

        </div>
        <div className="topbar-group">
          <PromptDialog subjectId={subjectId} grade={grade} onPaste={() => {
            setExpanded(true);
            requestAnimationFrame(() => document.querySelector<HTMLTextAreaElement>(".import-body textarea")?.focus());
          }} />
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setExpanded((v) => !v)}
          >
            {expanded ? "收起粘贴区" : "粘贴已有题目"}
          </button>
          <button
            type="button"
            className="btn btn-sm btn-subtle"
            disabled={loading}
            onClick={() => handleLoadSample(subjectId === "english" ? "english" : "math")}
          >
            加载示例
          </button>
        </div>
      </div>

      {expanded && (
        <div className="import-body">
          <textarea
            className="textarea mono-textarea"
            rows={7}
            placeholder={`粘贴试卷文本，例如：\n标题：阶段测验\n大题：一、选择题 | choice | 4\n材料：共享阅读短文... 材料结束\n1. 题干（支持 $x^2+1$ 公式）\nA. 选项一\n答案：A\n解析：解析内容`}
            value={rawText}
            disabled={loading}
            onChange={(e) => { setRawText(e.target.value); setParseResult(null); }}
          />
          <div className="field-row" style={{ marginTop: 8, marginBottom: 0, justifyContent: "space-between" }}>
            <div className="topbar-group">
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => runParse(rawText, subjectId)}
                disabled={loading}
              >
                {loading ? "识别中..." : "识别结构"}
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => handleLoadSample("math")}
                disabled={loading}
              >
                数学示例
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => handleLoadSample("english")}
                disabled={loading}
              >
                英语示例
              </button>
            </div>
            <button
              type="button"
              className="btn-link"
              onClick={() => setShowSyntaxHelp((v) => !v)}
            >
              {showSyntaxHelp ? "收起语法" : "格式说明"}
            </button>
          </div>

          {showSyntaxHelp && (
            <div className="syntax-hint">
              <div><code>标题：...</code> 卷名 · <code>大题：名称 | choice/fill/reading/solution | 每题分</code></div>
              <div><code>说明：...</code> 答题说明 · <code>材料：... 材料结束</code> 共享短文 · <code>组结束</code> 结束题组</div>
              <div><code>1. 题干</code> · <code>A. 选项</code> · <code>分值：5</code> · <code>答案：A</code> · <code>解析：...</code></div>
            </div>
          )}
        </div>
      )}

      {error && (
        <div className="issue-item error" style={{ marginTop: 8 }}>
          {error}
        </div>
      )}

      {parseResult && (
        <div className="parse-summary-box">
          <div className="field-row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
            <div className="parse-stats">
              <span className="stat-pill">识别 {parseResult.summary.question_count} 题</span>
              <span className={`stat-pill ${parseResult.summary.unparsed_count > 0 ? "warn" : "ok"}`}>
                待归位 {parseResult.summary.unparsed_count}
              </span>
              <span className={`stat-pill ${parseResult.summary.missing_answer_count > 0 ? "warn" : "ok"}`}>
                缺答案 {parseResult.summary.missing_answer_count}
              </span>
            </div>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => {
                onConfirmImport(parseResult.draft, parseResult.checks?.issues ?? []);
                setParseResult(null);
                setExpanded(false);
              }}
            >
              确认导入到工作区
            </button>
          </div>
          {parseResult.warnings && parseResult.warnings.length > 0 && (
            <ul className="parse-warnings">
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
