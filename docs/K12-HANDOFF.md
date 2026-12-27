# TutorOS Paper 全学段审计与长线验收交接

后续进展请先看[真实命题复验与交接](K12-LIVE-HANDOFF.md)。下文保留 8f762a2 基线与首次离线验收结果。

基线 master 8f762a2。先写的[设计方案](k12-print-design.md)记录了原始证据和执行顺序。只在本地提交，未 push、未重启 8765、未改 PaperDocument 1.0、未调用付费出卷 API。原有 README 改动留在工作区。

## Codex 的判断和对 Gemini 方案的调整

上一轮的长处是有蓝图、学段范围和分段存稿。主要缺口是多处都在给模型下最终指令。以前老师说整卷 100 分，分段也会收到整卷目标，前题摘要还会被当成教师原话。继续删形容词解决不了这个问题。课堂可用性应看老师第一次还需要改几道题、花几分钟。

| 原因 | 方向和已做变更 |
|---|---|
| 模型接收两套编号和跨学科示例 | API 与免 API 共用范围、教师原话边界、方法卡和查重上下文。分段只发当前大题的题量与分数，局部从 1 起，合卷只移动语篇空号，保护题内小问。重做按题、组、整题区分。V2 系统指令从 2017 字符缩为 288，图例按任务下发。 |
| 过严的默认值会改写教师意图 | 取消固定图量、难度比例、专名全卷禁复现和作文意象禁词。条件可行性、反算、学生可见证据进入复核。口算等短练习按作答形态估时，保留完全重复检查。旧测试中强制出现作文禁词和固定时长的断言改为检查教师联读要求和按工作量估时。 |
| 拼写和语法混淆、完形把次优当错 | 拼写一空一词。语法无提示通常一词，有词可按语法用 more beautiful、to do、don't forget。教师明确限一词时要求改题。词库重现只提示，不触发自动重出。独立拼写仍受全卷最多一次的原预算约束。完形做代回检查，确定的冠词碰撞报核对，语义优劣交给审题人。 |
| 分页按学科或分数粗判会浪费纸张 | 独立直填 3–4 列，演算 2 列，长题、材料、小问、图和手工行数受保护。Word 原生表格传给 Typst，按行防拆。真正理科解答保留“解：”与首段空间。密度异常只告警，3–4 页仅为本组回归目标。 |
| 未找到所有异常统一转 bar 的证据 | 发现统计猜图、别名先后顺序及保存失败丢数据风险。先规范图型和参数，再做师生分图。未知图拒绝，失败保留数据，必要图缺失可查。新增线段与分组计数两类 SVG，Word 带 PNG 回退。原 15 类仍为参数化 PNG，17 类均有渲染测试。复杂电路、细胞、化学装置等没有新增专用绘图器。 |
| 旧稿可能已混入独立答案区 | 分卷检查先于预览、跳题和导出。只消除有证据的末尾重复空，冲突提示保留核对。旧稿恢复在验收副本完成，禁止按答案反填或静默覆盖手工图。 |

## 离线验收

盲包 planA_3subj_verify_20261227/blind_pack 共三组九份。原 PDF 为 Word 输出。以下按 01 / 02 / 03 排列，均为学生卷页数。旧 Typst 只对结构完整的卷从基线源码重放。

| 样组 | 原 Word | 新 Word 实际分页 | 原 Typst | 新 Typst | 复核题数 / 满分 |
|---|---|---|---|---|---|
| 南京四上 | 10 / 6 / 9 | 4 / 4 / 4 | 7 / — / 7 | 4 / 3 / 3 | 37 / 35 / 38，均 100 分 |
| 温州七下 | 8 / 7 / 10 | 8 / 7 / 9 | 6 / 5 / — | 6 / 5 / 6 | 61 / 66 / 71，均 100 分 |
| 浙江九上 | 18 / 8 / 8 | 7 / 8 / 8 | — / 5 / 5 | 4 / 5 / 5 | 23 / 24 / 24，均 120 分 |

- 南京 02、温州 03、浙江 01 从各自 JSON 的 raw_source 按原文分区恢复，含听力稿归位和按已知条件重建圆图。南京 01、03 的第 31、32 题原 JSON 只有图像哈希，将同包原图可见数据人工转录到副本再走新路由，保留真正的统计图。旧图不会靠原 JSON 自动变回线段图。
- 师生共 18 DOCX、36 PDF、170 张逐页 PNG，逐页检查可读取，抽看整卷。9 份修复副本 schema 合法，结构检查 error 为零，仍有内容 warning。南京均无“解：”。九上两端各 16 / 20 / 21 处，未见页首孤立前缀。高二合成证明 9 题，Word 4 页、Typst 3 页，每页题数与“解：”数一致。未覆盖真实高中整卷、移动端真机打印。
- 英语三份各 10 个语法空，两端逐号各一次。温州 01 末问仅第 20 题，56 逗号提示未重印，58 不再与限词说明冲突。02 补全对话已去掉错误的多余项说明。
- pytest tests 354 通过、1 跳过，Starlette 有一条依赖弃用提示。node --test packages/paper-core/tests/*.test.ts 147 通过、1 跳过。两处均为未提供 PAPER_PROBE_C 的可选私有探针。npm --prefix web run build 通过，静态产物 CDN 扫描零命中。
- 用 node scripts/audit-prompts.mjs <本地输出目录> 可离线重放 14 个固定任务的 62 条指令。基线 44 条至少命中一个检查，新版 0 条。原话边界 36、编号冲突 34、前文隔离 26、协议混入 5、禁图失效 4、学段串用 2，可重叠。七下英语七段 API 用户消息 15005 → 12660 字符。此为规则检查和字符数，不能推断模型正确率、耗时或费用。

## 建议同步至 QUALITY_CHARTER 和验收官清单

1. 先盲做学生卷再看教师卷。独立判定结构可印、内容可答、评分可据、教师是否愿意直接使用。缺条件、无解、错键、并列正确却只认一个、泄答和混卷均拦正式交付。仅次优的干扰项须写出上下文依据。
2. 原卷保留反例。温州 01 复核任务 17–19 和完形 25/31/32/34，21/27/29 分开评次优。温州 02 第 20 题 What a 与后文 a 冲突。九上 02 第 19 题两边 2、3 夹成面积至多 3，却给 4。九上 03 第 7、19 题有顶点泄答风险。旧卷不据版面通过判为可发。
3. 明天同任务、同模型参数和预算，随机隐藏版本，保留首稿及修改记录。按整卷与分段、API 与免 API 分报首次可用率、漏题错分、必要人工改题数、教师修订分钟和重试成本。补真实高中、不同地区和无蓝图自由输入。出现混卷、系统性错号或同类错键先停该组查因，保留失败稿。付费运行需另行安排，本次没有启动。
4. 交给下一位验收官的两个问题是，撤掉默认模板时老师说过的条件还能否逐项找回，以及换一套学校自编结构后能否只修坏题而保住好题。优先收集真实老师首次改动的位置，按失败原因迭代。

## 变更入口与证据

- 提示与编排在 packages/paper-core/src/authoring 的 adapters、taskIntent、resolveMethods、data/methods、浙江英语蓝图、repair，以及 src/generation 的 planner、assembler、executor、src/prompt.ts、web/src/components/start/Batch.tsx。后端在 backend/paper_ai.py 与 generation 的 prompts、requirements、assembly、normalize、illustrations。
- 作答与图形在 backend/response_layout.py、print_rules.py、exporters/projection、exporters/word、word_edition.py、render_pdf.py、diagrams.py、figures、exam_engine/parsers/docx_xml.py 和 tutoros_typst 的内部 AST 与 compiler。校验在 backend/domain、quality、exporters/preflight.py、main.py，客户端在 constants、filter、numbering 和 usePrint.tsx。
- 回归在 tests/test_k12_foundation.py、packages/paper-core/tests/k12-orchestration.test.ts、wave1-16p1.test.ts、scripts/audit-prompts.mjs。完整清单可用 git diff --name-only 8f762a2 HEAD。
- 本机证据位于仓库同级的 .tmp/paper-k12-8f762a2，含 final/audit.json、分卷文件、senior、prompt-before、prompt-after、replay.py、restore.py、audit.py 和测试日志。试卷及原始数据均未入库。
