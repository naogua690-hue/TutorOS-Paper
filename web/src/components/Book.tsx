import { useEffect, useRef, useState } from "react"
import type { Audience, PaperDocument } from "../../../contracts/types"

type Leaf = {src:string; index:number; count:number}
function Corner({direction,turn}:{direction:number;turn:(n:number)=>void}){
  const origin=useRef(0)
  return <button className={direction<0?"fold previous":"fold"}
    aria-label={direction<0?"翻到上一页":"翻到下一页"}
    onPointerDown={e=>{
      origin.current=e.clientX
      e.currentTarget.setPointerCapture(e.pointerId)
    }}
    onPointerMove={e=>{
      if(!e.currentTarget.hasPointerCapture(e.pointerId))return
      const distance=(origin.current-e.clientX)*direction
      const size=Math.min(168,Math.max(34,34+distance*.65))
      e.currentTarget.style.setProperty("--curl",size+"px")
    }}
    onLostPointerCapture={e=>e.currentTarget.style.removeProperty("--curl")}
    onClick={e=>{
      e.stopPropagation()
      const distance=(origin.current-e.clientX)*direction
      if(!e.detail||Math.abs(distance)<8||distance>56)turn(direction)
    }}/>
}

export function Book({doc, audience, compact, url}: {compact:boolean; doc:PaperDocument; audience:Audience; url:string}) {
  const [page,setPage]=useState(0)
  const [sheets,setSheets]=useState<Leaf[]>([])
  const [mode,setMode]=useState<"single"|"spread"|"pdf">("single")
  const [zoom,setZoom]=useState(false)
  const start=useRef<number>()
  const direction=useRef(1)
  const leaves=useRef<HTMLDivElement>(null)
  const {id,revision,version_digest,print_profile}=doc.meta
  const spread=mode==="spread"
  useEffect(()=>{
    if(mode==="pdf")return
    const controller=new AbortController()
    const urls:string[]=[]
    async function load(index:number):Promise<Leaf>{
      const res=await fetch("/api/papers/"+encodeURIComponent(id)+"/preview",{
        method:"POST",signal:controller.signal,headers:{"Content-Type":"application/json"},
        body:JSON.stringify({revision,version_digest,print_profile,audience,compact,page_index:index})
      })
      if(!res.ok||!res.headers.has("X-Page-Count"))throw Error()
      const blob=await res.blob()
      controller.signal.throwIfAborted()
      const src=URL.createObjectURL(blob)
      urls.push(src)
      return {src,index,count:Number(res.headers.get("X-Page-Count"))}
    }
    async function show(){
      const first=await load(page)
      const next=[first]
      if(spread&&page+1<first.count)next.push(await load(page+1))
      if(controller.signal.aborted)return
      leaves.current?.scrollTo(0,0)
      setSheets(next)
    }
    show().catch(()=>{if(!controller.signal.aborted)setMode("pdf")})
    return ()=>{controller.abort();urls.forEach(src=>URL.revokeObjectURL(src))}
  },[page,id,revision,version_digest,print_profile.preset,print_profile.show_binding_line,audience,compact,mode,spread])
  const count=sheets[0]?.count||1
  const step=spread?2:1
  const turn=(dir:number)=>{
    const next=page+dir*step
    if(next<0||next>=count)return
    direction.current=dir
    setPage(next)
  }
  return <div className="reader" tabIndex={0} onKeyDown={e=>{
    if(e.key==="ArrowLeft")turn(-1)
    if(e.key==="ArrowRight")turn(1)
  }}>
    {mode==="pdf"?<>
      <button className="btn" onClick={()=>setMode("single")}>返回翻页</button>
      <iframe title="打印预览 PDF" className="pdf-frame" src={url}/>
    </>:<>
    <div className="reader-nav">
      <button disabled={!page} onClick={()=>turn(-1)}>‹ 上一页</button>
      <span aria-live="polite">{sheets.length?(page+1)+(spread&&page+1<count?"–"+(page+2):"")+" / "+count:"正在铺开试卷…"}</span>
      <button disabled={page+step>=count} onClick={()=>turn(1)}>下一页 ›</button>
      {count>1&&<button onClick={()=>{
        if(!spread)setPage(page-page%2)
        setMode(spread?"single":"spread")
      }}>{spread?"单页":"双页"}</button>}
      <button onClick={()=>setZoom(!zoom)}>{zoom?"整页":"适合宽度"}</button>
      <button onClick={()=>setMode("pdf")}>原始 PDF</button>
    </div>
    <div ref={leaves} className={"leaves "+(zoom?"wide ":"")+(spread?"spread":"")}
      onTouchStart={e=>{start.current=(e.target as Element).closest(".fold")?undefined:e.touches[0].clientX}}
      onTouchEnd={e=>{
        if(start.current===undefined)return
        const dx=e.changedTouches[0].clientX-start.current
        if(Math.abs(dx)>75)turn(dx<0?1:-1)
      }}>
      {sheets.map((sheet,i)=><div className={direction.current>0?"leaf":"leaf backward"} key={sheet.src} onClick={()=>setZoom(!zoom)}>
        <img src={sheet.src} alt={"打印预览 第 "+(sheet.index+1)+" 页"} />
        {i===0&&page>0&&<Corner direction={-1} turn={turn}/>}
        {i===sheets.length-1&&page+step<count&&<Corner direction={1} turn={turn}/>}
      </div>)}
    </div>
    </>}
  </div>
}
