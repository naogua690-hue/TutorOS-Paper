import type { PrintProfile, ParseResponse } from "../../../contracts/types"
import { parseText } from "../api"
import { parsePasteTextOffline } from "../../../packages/paper-core/src/parser"

export async function parseDraft(text:string, opts:PrintProfile & {entry:"paste";subject_id:string}, offline:boolean):Promise<ParseResponse>{
  if(!offline)return parseText({...opts,raw_source:text})
  const result=parsePasteTextOffline(text,opts)
  return {...result,checks:{error_count:0,warning_count:result.warnings.length,issues:[]}}
}
