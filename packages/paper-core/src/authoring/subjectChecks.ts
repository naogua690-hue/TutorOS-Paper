/** The same solution checks apply to a first draft and a teacher-only correction. */
export function subjectChecks(subject: string, task: string, locked = false): string[] {
  const checks: string[] = [];
  if (["science", "zj_science", "chemistry", "physics", "biology"].includes(subject) &&
      /探究|对照|控制变量|实验组|实验数据|变量|组别|experiment/.test(task)) {
    checks.push("把表中各组两两比较，保留仅目标变量不同的全部有效对照，含适用的零值组。核对其余条件及测量口径相同，结论只覆盖数据支持的范围。" +
      (locked ? "若有多组成立，注明任答的范围与判分依据。" : "多组成立时明确问任举一组或列全，并在教师卷列全可接受组合。"));
  }
  if (subject === "math") {
    if (/选择|单选|多选|choice/.test(task)) {
      checks.push("给干扰项归因前，按该错法实际算一遍，再比对选项数值和字母。对不上的只说明哪里不成立，不编造学生错因。");
    }
    if (/解答|综合题|应用题|解决问题|列式|证明|solution/.test(task)) {
      checks.push("用另一种正确解法试评一次。按关键关系和推理给分，等价综合列式无需另写某一解法的中间值，指定方法除外。");
    }
  }
  if (subject === "chinese") {
    if (/阅读|赏析|标题|结构|简答|reading/.test(task)) {
      checks.push("对照设问逐项分配分值。只问两个方面就只按这两项给足全分，每项给出文中依据和可接受的同义表述。开放题按证据与推理判分，允许有依据的不同立场。");
    }
    if (/作文|写作|习作|writing/.test(task)) {
      if (!locked) checks.push("教师没指定格数时只写作文字数，方格由排版程序预留标题、分段和标点空间。");
      checks.push("试把范文按本题标准批一遍，核实正文实际字数和题目要求的体裁、描写和内容。分项给分与整体分档选一种主计分方式。");
    }
  }
  if (["history", "zj_social", "social"].includes(subject) && /历史|史料|时间轴|材料分析|分期|阶段/.test(task)) {
    checks.push("把设问起止年代与答案各阶段逐段对齐，检查首段遗漏、因果倒置和跨题泄答。材料提供证据，结论须经比较或推断。分问分别列出史实依据、推理和分值。");
  }
  return checks;
}
