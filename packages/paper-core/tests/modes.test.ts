import test from "node:test"
import assert from "node:assert/strict"
import {teachingModes, teachingBrief, externalPrompt} from "../src/prompt.ts"

test("six distinct teaching tasks, no automatic reading or choice",()=>{
  const goals=Object.values(teachingModes).map(m=>m.goal)
  assert.equal(new Set(goals).size,6)
  for(const goal of goals){
    const prompt=externalPrompt(teachingBrief("初二语法，六道填空",["学科：英语",goal]))
    assert.ok(prompt.includes(goal)&&prompt.includes("六道填空"))
    assert.doesNotMatch(prompt,/180|260|阅读理解|A\. |代入每个结果/)
  }
  assert.doesNotMatch(teachingBrief("去括号",["学科：数学"]),/语法|时态|英文/)
})
