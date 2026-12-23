import test from "node:test"
import assert from "node:assert/strict"
import {teachingModes, teachingBrief, externalPrompt} from "../src/prompt.ts"
import {snapshotToTypstSource} from "../src/typst.ts"

test("six distinct teaching tasks, no automatic reading or choice",()=>{
  const goals=Object.values(teachingModes).map(m=>m.goal)
  assert.equal(new Set(goals).size,6)
  for(const goal of goals){
    const prompt=externalPrompt(teachingBrief("初二语法，六道填空",["学科：英语",goal]))
    assert.ok(prompt.includes(goal)&&prompt.includes("六道填空"))
    const withoutProtocolList=prompt.split("【四、严格输出协议】")[0]??prompt
    assert.doesNotMatch(withoutProtocolList,/180|260|阅读理解|A\. |代入每个结果/)
    assert.match(prompt,/【一、需求锁定】/)
    assert.match(prompt,/【二、学科实操硬红线】/)
    assert.match(prompt,/【三、极简好题示范锚点】/)
    assert.match(prompt,/【四、严格输出协议】/)
    assert.doesNotMatch(prompt,/支架撤除信号|倒推可观察作答|倒推可观察的作答|区分两种可能原因|differentiated-instruction|quiz-generator/)
  }
  assert.doesNotMatch(teachingBrief("去括号",["学科：数学"]),/语法|时态|英文/)
})

test("typst.ts infers compact writing lines for 3-sentence prompt",()=>{
  const src=snapshotToTypstSource({
    audience:"student",
    total_score:5,
    meta:{title:"短练",grade:"八年级",subject_id:"english"} as never,
    sections:[{
      display_heading:"一、写句",
      section_type:"writing",
      student_direction:"写三句话。",
      groups:[{word_bank:[],media:[],questions:[{stem:"写三句英语介绍昨晚的活动。",options:[],media:[],subparts:[]}]}]
    }] as never
  } as never)
  const rules=(src.match(/#line\(length: 100%, stroke: 0\.4pt \+ gray\)/g)??[]).length
  assert.equal(rules,4)
  assert.match(src,/姓名：________/)
  assert.match(src,/得分：____\/5 分/)
})
