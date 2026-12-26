import test from "node:test";
import assert from "node:assert/strict";
import { filterMediaForAudience, withCaption } from "../src/filter.ts";
import { hasBoundDiagram } from "../src/authoring/tier.ts";

test("legacy, independent and paired figures", () => {
  const media = ["旧图", "【学生题图】单张", "【学生题图】题", "【教师解析图】解"].map((alt,i)=>({type:"image" as const,alt,asset_id:String(i)}));
  assert.deepEqual(filterMediaForAudience(media,"student").map(x=>x.asset_id), ["0","1","2"]);
  assert.deepEqual(filterMediaForAudience(media,"teacher").map(x=>x.asset_id), ["0","1","3"]);
  assert.equal(withCaption(media[3].alt,"新版"),"【教师解析图】新版");
  const q = {media:[media[3]],subparts:[]} as any;
  assert.equal(hasBoundDiagram(q,{media:[]} as any),false);
  q.subparts = [{media:[media[0]]}];
  assert.equal(hasBoundDiagram(q,{media:[]} as any),true);
});
