import { useEffect, useRef, useState } from "react"
import type { Audience, PaperDocument } from "../../../contracts/types"

export function Book({doc, audience, url}: {doc:PaperDocument; audience:Audience; url:string}) {
  const [page,setPage]=useState(0)
  const [sheet,setSheet]=useState<{src:string; index:number; count:number}>()
  const [fallback,setFallback]=useState(false)
  const [zoom,setZoom]=useState(false)
  const start=useRef<number>()
  const direction=useRef(1)
  const leaves=useRef<HTMLDivElement>(null)
  const {id,revision,version_digest,print_profile}=doc.meta
  useEffect(()=>{
    const controller=new AbortController()
    let src=""
    async function show(){
      const res=await fetch("/api/papers/"+encodeURIComponent(id)+"/preview",{
        method:"POST", signal:controller.signal, headers:{"Content-Type":"application/json"},
        body:JSON.stringify({revision,version_digest,print_profile,audience,page_index:page})
      })
      if(!res.ok || !res.headers.has("X-Page-Count")) throw Error()
      const blob=await res.blob()
      if(controller.signal.aborted)return
      src=URL.createObjectURL(blob)
      leaves.current?.scrollTo(0,0)
      setSheet({src,index:page,count:Number(res.headers.get("X-Page-Count"))})
    }
    show().catch(()=>{if(!controller.signal.aborted)setFallback(true)})
    return ()=>{controller.abort();if(src)URL.revokeObjectURL(src)}
  },[page,id,revision,version_digest,print_profile.preset,print_profile.show_binding_line,audience])
  if(fallback)return <iframe title="打印预览 PDF" className="pdf-frame" src={url}/>
  const count=sheet?.count||1
  const turn=(dir:number)=>{
    direction.current=dir
    setPage(Math.max(0,Math.min(count-1,page+dir)))
  }
  return <div className="reader" tabIndex={0} onKeyDown={e=>{
    if(e.key==="ArrowLeft")turn(-1)
    if(e.key==="ArrowRight")turn(1)
  }}>
    <div className="reader-nav">
      <button disabled={!page} onClick={()=>turn(-1)}>‹ 上一页</button>
      <span aria-live="polite">{sheet? (page+1)+" / "+count:"正在铺开试卷…"}</span>
      <button disabled={page>=count-1} onClick={()=>turn(1)}>下一页 ›</button>
      <button onClick={()=>setZoom(!zoom)}>{zoom?"整页":"适合宽度"}</button>
      <button onClick={()=>setFallback(true)}>原始 PDF</button>
    </div>
    <div ref={leaves} className={"leaves "+(zoom?"wide":"")} onTouchStart={e=>start.current=e.touches[0].clientX}
      onTouchEnd={e=>{const dx=e.changedTouches[0].clientX-(start.current??0);if(Math.abs(dx)>75)turn(dx<0?1:-1)}}>
      {sheet&&<div className={direction.current>0?"leaf":"leaf backward"} key={sheet.index} onClick={()=>setZoom(!zoom)}>
        <img src={sheet.src} alt={"打印预览 第 "+(sheet.index+1)+" 页"} />
        {page>0&&<button className="fold previous" aria-label="翻到上一页" onClick={e=>{e.stopPropagation();turn(-1)}}/>}
        {page<count-1&&<button className="fold" aria-label="翻到下一页" onClick={e=>{e.stopPropagation();turn(1)}}/>}
      </div>}
    </div>
  </div>
}
