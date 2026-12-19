"""Teacher-facing planning and portable, data-only Agent Skills."""
from pathlib import Path
import json
import re
import tempfile
import io
import zipfile
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1] / "education"
MODES = ("随堂小测", "专项训练", "错题变式", "基础补弱", "考前复习", "综合试卷")


def instructions(name):
    return (ROOT / name / "SKILL.md").read_text("utf8").split("---", 2)[2].strip()


def design_system(mode):
    # Load selected teaching techniques only. Ignore upstream tool/output contracts.
    support = mode == "基础补弱"
    source = "differentiated-instruction" if support else "quiz-generator"
    step = 6 if support else 4
    raw = (ROOT / "vendor" / source / "SKILL.md").read_text("utf8")
    excerpt = raw.split(f"### Step {step}:", 1)[1].split("\n##", 1)[0].strip()
    if support:
        excerpt = excerpt.split("A support with no fade")[0]
    return instructions("paper-designer") + "\n以下方法仅在对应任务出现时参考，不要求采用选择题或固定题型。\n" + excerpt + """
只返回 JSON。所有文字用简明中文，写给任课教师，避免口号。不要输出思维过程。
{"count":null,"points":null,"mode":"从随堂小测、专项训练、错题变式、基础补弱、考前复习、综合试卷中选一个","goal":"一句话描述学生要独立做什么","evidence":"老师看作答的哪一步能区分两种可能原因","steps":["本次具体怎么练，点明变化的条件","最后如何检验"],"question":"必须确认时只问一句，否则空字符串","choices":["最多三个简短可点选的答复，不能编造事实"]}
count、points 只提取老师明确指定的全卷小题数、总分，用正整数，未指定填 null。给老师看的设计共约150字。只安排任务，不写具体试题、数值、答案、范文或分步解法。按题量分配学生实际要完成的动作，不把多道题合并成一题，不另加热身。每步一句话。
教师已给可执行目标就不要问偏好。需事实时只问一个问题，如“第六章的标题是什么？”，choices 为空，不提供猜测的教材、章节或未经核实的材料。只有可以自主选择的练法才提供选项。信息不足且无法按要求出题时才追问。
若关键信息缺失，保留通用可调整的安排，不在目标或步骤中预设老师会如何回答。"""


def parse_reply(raw, author=False):
    try:
        data = json.loads(raw.strip().removeprefix("```json").removesuffix("```"))
        if not isinstance(data, dict):
            raise ValueError
        def line(key, optional=False):
            value = data.get(key, "")
            if not isinstance(value, str) or (not optional and not value.strip()):
                raise ValueError
            return value.strip()
        if author:
            return {"name":line("name"),"description":line("description"),"body":line("body")}
        steps = data.get("steps")
        if not isinstance(steps, list) or not steps or not all(isinstance(s,str) and s.strip() for s in steps):
            raise ValueError
        choices = data.get("choices") or []
        limits = {k:data[k] for k in ("count","points") if type(data.get(k)) is int and 0<data[k]<=10000}
        return dict(**limits, mode=line("mode") if data.get("mode") in MODES else "",
                    goal=line("goal"), evidence=line("evidence"), steps=steps,
                    question=line("question", True),
                    choices=[s for s in choices if isinstance(s,str) and s.strip()][:3] if isinstance(choices,list) else [])
    except (ValueError, TypeError):
        raise HTTPException(502, "设计内容不完整，原要求已保留。可直接出题或复制要求。") from None


def package(data):
    from education.vendor.quick_validate import validate_skill
    fields = [data.get(k) for k in ("name","description","body")]
    if not all(isinstance(x,str) and x.strip() and len(x)<=16000 for x in fields):
        raise HTTPException(422,"请补全技能名称、用途和正文。")
    name, desc, body = [x.strip() for x in fields]
    if not re.fullmatch("[a-z][a-z0-9-]{0,63}",name) or re.fullmatch("con|prn|aux|nul|com[0-9]|lpt[0-9]",name):
        raise HTTPException(422,"技能名请用小写英文字母开头，可加入数字和短横线。")
    content = f"---\nname: {name}\ndescription: {json.dumps(desc, ensure_ascii=False)}\n---\n\n{body}\n"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)/name
        folder.mkdir()
        (folder/"SKILL.md").write_text(content, encoding="utf8")
        valid, reason = validate_skill(folder)
        if not valid:
            raise HTTPException(422, "请检查技能格式。"+reason)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name+"/SKILL.md",content)
    return stream.getvalue()
