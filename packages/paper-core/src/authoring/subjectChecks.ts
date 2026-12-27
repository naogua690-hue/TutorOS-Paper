/** The same solution checks apply to a first draft and a teacher-only correction. */
export function subjectChecks(subject: string, task: string, locked = false): string[] {
  const checks: string[] = [];
  if (["science", "zj_science", "chemistry", "physics", "biology"].includes(subject) &&
      /探究|对照|控制变量|实验组|实验数据|变量|组别|experiment/.test(task)) {
    checks.push("先区分控制条件、目标变量和测量结果。逐对筛出仅目标变量不同的组，区分有无与不同用量，说明零值组是否适用。对照需成对给分，不能按孤立组号给分。" +
      (locked ? "若有多组成立，注明任答的范围与判分依据。" : "多组成立时明确问任举一组或列全，并在教师卷列全可接受组合。"));
    checks.push("把实测点、趋势推断与普遍结论分开。评价观点按引用数据、推理与结论边界给分，写出有条件认同和明确反对各自成立的条件，不给孤立的立场词打分。");
  }
  if (subject === "math") {
    if (/方程|函数|分类讨论|解答|solution/.test(task)) {
      checks.push("独立求完整解集，逐个代回原条件。检查正负分支、分母为零、端点与几何退化，舍根要说明依据。");
    }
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
    checks.push("先将设问起止年代与各阶段逐段对齐，首尾都要有史实支撑。区分背景节点与作答起点，核对原因早于结果。每问按材料证据、所学知识和推论分配采分点，给出等效史实的判分条件。材料与前题不得直接给出待推结论。");
  }
  return checks;
}
