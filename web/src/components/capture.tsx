import {useEffect,useRef,useState} from "react"

export type Photo={id:string;src:string;text:string;checked:boolean;note:string}

export function usePages(offline:boolean,enabled:boolean){
  const [photos,setPhotos]=useState<Photo[]>([])
  const [notice,setNotice]=useState("")
  const input=useRef<HTMLInputElement>(null)
  const urls=useRef(new Set<string>())
  const waiting=useRef(Promise.resolve())
  useEffect(()=>()=>{urls.current.forEach(url=>URL.revokeObjectURL(url));urls.current.clear()},[])

  function patch(id:string,values:Partial<Photo>){
    setPhotos(prev=>prev.map(item=>item.id===id?{...item,...values}:item))
  }
  function remove(id:string){
    urls.current.delete(id)
    URL.revokeObjectURL(id)
    setPhotos(prev=>prev.filter(item=>item.id!==id))
    setNotice("")
  }
  function add(files:FileList){
    setNotice("")
    for(const file of Array.from(files)){
      if(!["image/png","image/jpeg","image/webp"].includes(file.type)||file.size>8*1024*1024){
        setNotice("请用 8 MB 以内的 PNG、JPEG 或 WebP 截图。")
        continue
      }
      if(urls.current.size>=6){setNotice("一次最多放 6 张截图。");break}
      const id=URL.createObjectURL(file)
      urls.current.add(id)
      setPhotos(prev=>[...prev,{id,src:id,text:"",checked:false,note:offline?"离线时请对照截图填写原题。":"正在本机识别…"}])
      if(offline)continue
      waiting.current=waiting.current.then(async()=>{
        if(!urls.current.has(id))return
        try{
          const r=await fetch("/api/ocr",{method:"POST",headers:{"X-Paper-Action":"read"},body:file})
          const data=await r.json()
          if(!r.ok)throw Error(data.detail)
          patch(id,{text:data.text,note:data.text?"":"没有读到文字，请手动补充。"})
        }catch{
          patch(id,{note:"无法自动读取，请对照截图填写原题。"})
        }
      })
    }
  }
  useEffect(()=>{
    if(!enabled)return
    function pasted(e:ClipboardEvent){
      if(!e.clipboardData?.files.length)return
      e.preventDefault()
      add(e.clipboardData.files)
    }
    document.addEventListener("paste",pasted)
    return ()=>document.removeEventListener("paste",pasted)
  },[enabled,offline])
  const picker=<input ref={input} type="file" aria-label="选择题目截图" multiple hidden accept="image/png,image/jpeg,image/webp"
    onChange={e=>{if(e.target.files)add(e.target.files);e.target.value=""}}/>
  const panel=<>
    {notice&&<p role="alert">{notice}</p>}
    {photos.length>0&&<div className="proofs">
      <strong>对照原图核一下题目</strong>
      <p>图片留在本机。请先删去姓名，补全公式、图形条件和漏字。出题只使用勾选确认后的文字。</p>
      {photos.map((item,index)=><div className="proofRow" key={item.id}>
        <a href={item.src} target="_blank" rel="noreferrer"><img alt={"原题截图 "+(index+1)} src={item.src}/></a>
        <div>
          {item.note&&<p role="status">{item.note}</p>}
          <textarea aria-label={"截图文字 "+(index+1)} disabled={item.note==="正在本机识别…"} value={item.text}
            onChange={e=>patch(item.id,{text:e.target.value,checked:false})}/>
          <label><input type="checkbox" disabled={!item.text.trim()} checked={item.checked} onChange={e=>patch(item.id,{checked:e.target.checked})}/> 已核对</label>
          <button onClick={()=>remove(item.id)}>移除</button>
        </div>
      </div>)}
    </div>}
  </>
  return {add,panel,picker,choose:()=>input.current?.click(),count:photos.length,
    ready:photos.every(x=>x.checked),source:photos.filter(x=>x.checked).map(x=>x.text).join("\n\n")}
}
