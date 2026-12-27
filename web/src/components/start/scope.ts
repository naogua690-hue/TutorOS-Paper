import { type ScopeOverride } from "../../../../packages/paper-core/src/authoring/index";

export function readScopeOverride(storageKey:string):ScopeOverride{
  try{
    const raw=localStorage.getItem(storageKey)
    if(!raw)return {}
    const parsed=JSON.parse(raw)
    if(!parsed||typeof parsed!=="object")return {}
    const next:ScopeOverride={}
    if(Array.isArray(parsed.selectedUnits)){
      const cleaned=parsed.selectedUnits.map((u:unknown)=>String(u||"").trim()).filter(Boolean)
      if(cleaned.length>0)next.selectedUnits=cleaned
    }
    if(Array.isArray(parsed.extraForbiddenTopics)){
      const cleaned=parsed.extraForbiddenTopics.map((u:unknown)=>String(u||"").trim()).filter(Boolean)
      if(cleaned.length>0)next.extraForbiddenTopics=cleaned
    }
    if(typeof parsed.focusNote==="string"&&parsed.focusNote.trim()){
      next.focusNote=parsed.focusNote
    }
    return next
  }catch{return {}}
}
export function extractUnitTopic(unitLabel:string):string{
  return unitLabel
    .replace(/^[（(]?第[一二三四五六七八九十\d]+[章单元课节]\s*/,"")
    .replace(/^Unit\s*\d+\s*[:：\-]?\s*/i,"")
    .replace(/[（(][^()（）]*[）)]/g,"")
    .trim()
}
export function extractUnitMatchTokens(unitLabel:string):string[]{
  const tokens=new Set<string>()
  const full=unitLabel.trim()
  if(full.length>=2)tokens.add(full)
  const base=extractUnitTopic(full)
  if(base.length>=2)tokens.add(base)
  const strippedBase=base.replace(/(?:基础|初步|入门|综合复习)$/,"").trim()
  if(strippedBase.length>=3)tokens.add(strippedBase)
  const parenMatches=full.matchAll(/[（(]([^()（）]+)[）)]/g)
  for(const m of parenMatches){
    for(const part of m[1].split(/[/、,，;；与和]/)){
      const t=part.trim()
      if(t.length>=3)tokens.add(t)
    }
  }
  return Array.from(tokens)
}
export function pruneUncheckedUnitFromFocusNote(note:string|undefined,removedUnit:string,remainingUnits:string[]):string{
  const trimmed=(note??"").trim()
  if(!trimmed)return ""
  const remainingTokens=new Set(remainingUnits.flatMap(extractUnitMatchTokens))
  const removedTokens=extractUnitMatchTokens(removedUnit).filter(t=>!remainingTokens.has(t))
  if(!removedTokens.length)return trimmed
  const lowerNote=trimmed.toLowerCase()
  if(!removedTokens.some(t=>lowerNote.includes(t.toLowerCase())))return trimmed
  const keptClauses=trimmed
    .split(/[，,；;。]+/)
    .map(c=>c.trim())
    .filter(c=>c&&!removedTokens.some(t=>c.toLowerCase().includes(t.toLowerCase())))
  return keptClauses.join("，")
}
export function writeScopeOverride(storageKey:string,value:ScopeOverride){
  try{
    const hasAny=Boolean(
      value.selectedUnits?.length
      ||value.extraForbiddenTopics?.length
      ||value.focusNote?.trim()
    )
    if(hasAny)localStorage.setItem(storageKey,JSON.stringify(value))
    else localStorage.removeItem(storageKey)
  }catch{/* keep in memory */}
}
