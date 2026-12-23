import test from "node:test"
import assert from "node:assert/strict"
import { addQuestion, createEmptyDraft, createEmptyGroup, createEmptySection, deleteQuestion, moveGroup, moveQuestion } from "../src/document.ts"
import { computeNumbering } from "../src/numbering.ts"
import { createHistory, pushHistory, undoHistory, redoHistory } from "../src/history.ts"
import { formatDraftTime, gradeForStage, typedConditions } from "../src/paperDisplay.ts"
import { projectDocumentForAudience } from "../src/filter.ts"

function fixture(){
  const doc=createEmptyDraft()
  const sec=createEmptySection()
  doc.sections.push(sec)
  const a=sec.groups[0], b=createEmptyGroup()
  sec.groups.push(b)
  const q=a.questions[0], other=b.questions[0]
  Object.assign(q,{stem:"first",answers:["A"],explanation:"reason",rubric:["step"],points_value:7,subparts:[{id:"part",stem:"part",media:[],answers:[]}]})
  other.stem="second"
  return {doc,sec,a,b,q,other}
}

test("visible neighbors swap whole independent questions, surviving undo and redo",()=>{
  const {doc,sec,a,b,q,other}=fixture()
  assert.equal(moveQuestion(doc,sec.id,a.id,q.id,-1),doc)
  assert.equal(moveQuestion(doc,sec.id,b.id,other.id,1),doc)
  const moved=moveQuestion(doc,sec.id,a.id,q.id,1)
  assert.deepEqual(moved,moveQuestion(doc,sec.id,b.id,other.id,-1))
  assert.equal(moved.sections[0].groups[1].questions[0],q)
  assert.equal(moved.sections[0].groups[0].questions[0],other)
  const history=pushHistory(createHistory(doc),moved)
  assert.equal(undoHistory(history).present,doc)
  assert.equal(redoHistory(undoHistory(history)).present,moved)
  assert.deepEqual(moveQuestion(moved,sec.id,b.id,q.id,-1),doc)
  assert.equal(projectDocumentForAudience(moved,"teacher_quick").sections[0].groups[1].questions[0].rubric,undefined)
})

test("passages, media and shared options stay with their questions",()=>{
  const {doc,sec,a,b,q,other}=fixture()
  for(const extra of [{passage_body:"passage"},{word_bank:["w"]},{task_options:["option"]},{media:[{}]}]){
    sec.groups[1]={...b,...extra}
    assert.equal(moveQuestion(doc,sec.id,a.id,q.id,1),doc)
    assert.equal(moveQuestion(doc,sec.id,b.id,other.id,-1),doc)
    const moved=moveGroup(doc,sec.id,b.id,-1)
    assert.equal(moved.sections[0].groups[0],sec.groups[1])
    assert.equal(moveGroup(moved,sec.id,b.id,-1),moved)
  }
  const added=addQuestion(doc,sec.id,b.id,{stem:"last"})
  const middle=addQuestion(added,sec.id,b.id,{stem:"middle"},0)
  assert.deepEqual(middle.sections[0].groups[1].questions.map(q=>q.stem),["second","middle","last"])
  assert.equal(moveQuestion(middle,sec.id,b.id,other.id,1).sections[0].groups[1].questions[1],other)
})

test("stage changes discard only incompatible grades and free text preserves explicit conditions",()=>{
  assert.equal(gradeForStage("七年级",["高一","高二","高三"]),"")
  assert.equal(gradeForStage("高一",["高一","高二","高三"]),"高一")
  assert.deepEqual(typedConditions("七年级英语，15 分钟"),{grade:"七年级",duration:"15分钟"})
  assert.equal(typedConditions("初一、初二混合").grade,"")
  assert.equal(typedConditions("初一英语，7年级").grade,"七年级")
})

test("dates cross UTC midnight using the local calendar",()=>{
  const before=process.env.TZ
  try {
    process.env.TZ="Asia/Shanghai"
    assert.equal(formatDraftTime("2026-12-19T17:55:00Z"),"12-20 01:55")
    assert.equal(formatDraftTime("invalid"),"")
  } finally {
    if(before===undefined) delete process.env.TZ
    else process.env.TZ=before
  }
})

test("deleting the sole question of an unshared group removes the empty group and undo restores it in place",()=>{
  const {doc,sec,a,b,q,other}=fixture()
  const beforeNumbering=computeNumbering(doc)
  const deleted=deleteQuestion(doc,sec.id,a.id,q.id)
  assert.equal(deleted.sections[0].groups.length,1)
  assert.equal(deleted.sections[0].groups[0].id,b.id)
  assert.equal(deleted.sections[0].groups[0].questions[0].id,other.id)
  assert.equal(computeNumbering(deleted).questionNoById[other.id],1)

  const history=pushHistory(createHistory(doc),deleted)
  const undone=undoHistory(history).present
  assert.equal(undone,doc)
  assert.equal(undone.sections[0].groups.length,2)
  assert.equal(undone.sections[0].groups[0].id,a.id)
  assert.equal(undone.sections[0].groups[0].questions[0].id,q.id)
  assert.equal(undone.sections[0].groups[0].questions[0].points_value,7)
  assert.deepEqual(computeNumbering(undone),beforeNumbering)
  assert.equal(redoHistory(undoHistory(history)).present,deleted)

  // Deleting the last question of the only remaining group keeps that group so the section stays editable.
  const emptied=deleteQuestion(deleted,sec.id,b.id,other.id)
  assert.equal(emptied.sections[0].groups.length,1)
  assert.equal(emptied.sections[0].groups[0].questions.length,0)

  // Deleting a nonexistent question id is a no-op and never drops an empty group.
  const unchanged=deleteQuestion(emptied,sec.id,b.id,"missing-question")
  assert.deepEqual(unchanged,emptied)
})

test("deleting sub-questions from a shared-material group keeps the material container",()=>{
  for(const extra of [
    {passage_body:"shared reading passage"},
    {word_bank:["apple","pear"]},
    {task_options:["A. first","B. second"]},
    {media:[{id:"m1",asset_id:"a1",ext:"png",sha256:"0".repeat(64),role:"passage"} as never]},
  ]){
    const {doc,sec,a,q}=fixture()
    sec.groups[0]={...a,...extra}
    const deleted=deleteQuestion(doc,sec.id,a.id,q.id)
    assert.equal(deleted.sections[0].groups.length,2)
    assert.equal(deleted.sections[0].groups[0].id,a.id)
    assert.equal(deleted.sections[0].groups[0].questions.length,0)
    const history=pushHistory(createHistory(doc),deleted)
    assert.equal(undoHistory(history).present,doc)
  }
})
