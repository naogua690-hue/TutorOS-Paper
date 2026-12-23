import test from "node:test"
import assert from "node:assert/strict"
import { parsePasteTextOffline } from "../src/parser.ts"
import { projectDocumentForAudience } from "../src/filter.ts"
import { snapshotToTypstSource } from "../src/typst.ts"
import { generateMobileDocx } from "../src/ooxml.ts"
import {
  buildRegionQueryPrompt,
  externalPrompt,
  regionSpecContextLine,
  teachingBrief,
} from "../src/prompt.ts"
import { formatTokenUsage, humanizeProtocolLine } from "../src/paperDisplay.ts"

test("true_false parser strips binary options and preserves Yes/No choice", () => {
  const raw = [
    "标题：判断测试",
    "大题：正误判断 | 判断题 | 2",
    "1. 太阳从东边升起。（  ）",
    "A. 正确",
    "B. 错误",
    "答案：A",
    "解析：常识。",
    "大题：情景对话 | 选择题 | 2",
    "2. — Do you like apples?",
    "A. Yes",
    "B. No",
    "答案：A",
    "解析：肯定回答。",
  ].join("\n")

  const res = parsePasteTextOffline(raw, { subject_id: "english" })
  const tfQ = res.draft.sections[0].groups[0].questions[0]
  assert.equal(tfQ.qtype, "true_false")
  assert.equal(tfQ.options.length, 0)
  assert.deepEqual(tfQ.answers, ["正确"])

  const ynQ = res.draft.sections[1].groups[0].questions[0]
  assert.equal(ynQ.qtype, "choice")
  assert.equal(ynQ.options.length, 2)

  const stu = projectDocumentForAudience(res.draft, "student")
  const stuTf = stu.sections[0].groups[0].questions[0]
  assert.equal(stuTf.options.length, 0)
  assert.equal(stuTf.stem, "太阳从东边升起。（\u3000\u3000）")

  const typ = snapshotToTypstSource(stu)
  assert.doesNotMatch(typ, /A\. 正确|B\. 错误/)
  assert.match(typ, /太阳从东边升起。（\u3000\u3000）/)

  const docxBytes = generateMobileDocx(stu)
  const docxText = new TextDecoder().decode(docxBytes)
  assert.doesNotMatch(docxText, /A\. 正确|B\. 错误/)
  assert.match(docxText, /太阳从东边升起。（\u3000\u3000）/)
})

test("typst and ooxml skip duplicate bare-number grammar stems in student view", () => {
  const raw = [
    "标题：语法填空测试",
    "大题：语法填空 | grammar | 1",
    "材料：",
    "Mia (1)____ (go) to school and (2)____ (read) books.",
    "材料结束",
    "4. (1)",
    "答案：goes",
    "解析：三单。",
    "5. (2)",
    "答案：reads",
    "解析：三单。",
    "组结束",
  ].join("\n")
  const res = parsePasteTextOffline(raw, { subject_id: "english" })
  const stu = projectDocumentForAudience(res.draft, "student")
  const typ = snapshotToTypstSource(stu)
  assert.doesNotMatch(typ, /\d+\.\s*\(1\)/)
  assert.doesNotMatch(typ, /\d+\.\s*\(2\)/)

  const docxText = new TextDecoder().decode(generateMobileDocx(stu))
  assert.doesNotMatch(docxText, /\d+\.\s*\(1\)/)
  assert.doesNotMatch(docxText, /\d+\.\s*\(2\)/)
})

test("prompt supports true_false protocol and region spec injection", () => {
  const hit = regionSpecContextLine("测试地区", "示例教材", "1. 阅读 2 篇\n2. 写作 1 篇")
  assert.match(hit, /已套用规格卡/)
  assert.match(hit, /阅读 2 篇/)

  const miss = regionSpecContextLine("测试地区", "示例教材", "")
  assert.match(miss, /卷面习惯提示/)
  assert.match(miss, /测试地区/)
  assert.equal(regionSpecContextLine("", "", ""), "")

  const qPrompt = buildRegionQueryPrompt("测试地区", "英语", "八年级")
  assert.match(qPrompt, /测试地区/)
  assert.match(qPrompt, /八年级英语/)

  const full = externalPrompt(teachingBrief("出两道判断题", ["学科：科学", hit]))
  assert.match(full, /判断题/)
  assert.match(full, /true_false/)
  assert.match(full, /不要附带“正确\/错误”二选一选项/)
  assert.match(full, /阅读 2 篇/)
})

test("formatTokenUsage and humanizeProtocolLine stay concise and teacher-friendly", () => {
  assert.equal(formatTokenUsage({ usage_known: true, tokens: 1280, prompt_tokens: 320, completion_tokens: 960 }), "本次消耗 1,280 tokens")
  assert.equal(formatTokenUsage({ usage_known: true, prompt_tokens: 400, completion_tokens: 880 }), "本次消耗 1,280 tokens")
  assert.equal(formatTokenUsage({ usage_known: true, tokens: 0, prompt_tokens: 0, completion_tokens: 0 }), "本次消耗 0 tokens")
  assert.equal(formatTokenUsage({ usage_known: false, tokens: 1280 }), "")
  assert.equal(formatTokenUsage({ usage_known: true, tokens: null }), "")
  assert.equal(formatTokenUsage(undefined), "")

  assert.equal(humanizeProtocolLine("大题：判断题 | true_false | 2"), "大题：判断题 | 判断题 | 2")
  assert.equal(humanizeProtocolLine("大题：短文阅读 | reading | 3"), "大题：短文阅读 | 阅读理解 | 3")
  assert.equal(humanizeProtocolLine("大题：语法填空 | grammar"), "大题：语法填空 | 语法填空")
  assert.equal(humanizeProtocolLine("大题：判断题 | 判断题 | 2"), "大题：判断题 | 判断题 | 2")
  assert.equal(humanizeProtocolLine("大题：自定义 | custom_tag | 2"), "大题：自定义 | custom_tag | 2")
  assert.equal(humanizeProtocolLine("普通文本 true_false"), "普通文本 true_false")

  const parsed = parsePasteTextOffline("标题：小测\n大题：判断题 | 判断题 | 2\n1. 1+1=2。\n答案：正确\n解析：基础。", { subject_id: "math" })
  assert.equal(parsed.draft.sections[0].section_type, "true_false")
  assert.equal(parsed.draft.meta.minutes, undefined)
})

test("prompt includes scoring-point consistency rule and English tense context check", () => {
  const enBrief = teachingBrief("语法填空 5 空", ["学科：英语"])
  const enExt = externalPrompt(enBrief)
  assert.match(enExt, /采分点分值/)
  assert.match(enExt, /语法填空须通读上下文核对时态与时间状语、主谓一致/)
  assert.match(enExt, /【三、极简好题示范锚点】/)
  assert.match(enExt, /【四、严格输出协议】/)

  const mathBrief = teachingBrief("解方程", ["学科：数学"])
  assert.match(mathBrief, /采分点分值/)
  assert.match(mathBrief, /section\.points/)
  assert.doesNotMatch(mathBrief, /语法|时态|英文/)
})

test("typst exporter renders mathbb, arrows, and font commands including braceless args", () => {
  const raw = [
    "标题：Typst 公式测试",
    "大题：填空题 | 填空题 | 2",
    "1. 定义在 $\\mathbb R$ 上的函数满足 $\\mathbf v \\xrightarrow{\\Delta} \\mathcal F \\implies \\mathit x \\iff a \\uparrow \\downarrow \\to b$。",
    "答案：$\\mathbb{R}$",
    "解析：验证 $\\Longrightarrow \\Longleftarrow \\Longleftrightarrow \\xleftarrow[c]{d}$。",
  ].join("\n")
  const res = parsePasteTextOffline(raw, { subject_id: "math" })
  const stu = projectDocumentForAudience(res.draft, "student")
  const typ = snapshotToTypstSource(stu)
  assert.match(typ, /bb\(R\)/)
  assert.match(typ, /bold\(v\)/)
  assert.match(typ, /cal\(F\)/)
  assert.match(typ, /italic\(x\)/)
  assert.match(typ, /attach\(stretch\(arrow\.r\), t: Delta\)/)
  assert.match(typ, /arrow\.r\.double\.long/)
  assert.match(typ, /arrow\.l\.r\.double\.long/)
  assert.match(typ, /arrow\.t/)
  assert.match(typ, /arrow\.b/)
  assert.doesNotMatch(typ, /\\mathbb|\\mathbf|\\mathit|\\mathcal|\\xrightarrow|\\implies|\\iff/)
})
