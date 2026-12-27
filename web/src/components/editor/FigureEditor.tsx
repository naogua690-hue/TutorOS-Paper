import {useContext,useState} from "react";
import {AssetImage,RuntimeModeContext} from "../AssetImage";
import type {ImageMedia} from "../../../../contracts/types";
import {mediaLabel} from "../../../../packages/paper-core/src/filter";
import {encodeLayer,emptyLayer,readLayer,displayLayer,type Mark} from "../../../../packages/paper-core/src/overlay";
import {storeImage} from "./storeImage";

export function FigureEditor({image,apply}:{image:ImageMedia;apply:(next:ImageMedia)=>void}) {
  const mode=useContext(RuntimeModeContext);
  const [asset,setAsset]=useState(image.asset_id);
  const [layer,setLayer]=useState(()=>readLayer(image));
  const {prefix,caption}=mediaLabel(image.alt);
  const [scope,setScope]=useState(prefix);
  const [audience,setAudience]=useState<"student"|"teacher">("student");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [open,setOpen]=useState(false);
  if (!open) return <button type="button" className="btn btn-sm" onClick={()=>setOpen(true)}>编辑配图</button>;
  const next:ImageMedia={type:"image",asset_id:asset,alt:encodeLayer(scope+caption,layer)};
  function updateMark(i:number,patch:Partial<Mark>){
    setLayer({...layer,marks:layer.marks.map((m,j)=>i===j?{...m,...patch}:m)});
  }
  return <div className="waveBox figureTools">
    <label>图片受众 <select value={scope} onChange={e=>setScope(e.target.value)}>
      <option value="">师生共用</option><option value="【学生题图】">学生题图（教师无配对图时沿用）</option>
      <option value="【教师解析图】">仅教师</option>
    </select></label>
    <label>预览标注 <select value={audience} onChange={e=>setAudience(e.target.value as typeof audience)}>
      <option value="student">学生</option><option value="teacher">教师</option>
    </select></label>
    {scope==="【教师解析图】"&&audience==="student"?<span>学生卷隐藏此图</span>:
      <AssetImage key={asset} assetId={asset} alt="标注预览" style={{width:"100%",maxHeight:300,objectFit:"contain"}} {...displayLayer(next,audience)}/>}
    <label><input type="checkbox" checked={layer.gray} onChange={e=>setLayer({...layer,gray:e.target.checked})}/> 灰度印刷</label>
    <details><summary>从四边裁切（%）</summary>
      {["左","上","右","下"].map((label,i)=><label key={i}>{label} {layer.crop[i]}%
        <input type="range" min="0" max="45" value={layer.crop[i]} onChange={e=>setLayer({...layer,crop:layer.crop.map((n,j)=>i===j?+e.target.value:n)})}/>
      </label>)}
    </details>
    {layer.marks.map((m,i)=><div key={i} className="markRow">
      <input className="input" aria-label="标注文字" placeholder="标注文字" maxLength={24} value={m.text} onChange={e=>updateMark(i,{text:e.target.value})}/>
      <select aria-label="标注受众" value={m.audience} onChange={e=>updateMark(i,{audience:e.target.value as Mark["audience"]})}>
        <option value="teacher">仅教师</option><option value="student">仅学生</option><option value="both">师生共用</option>
      </select>
      {(["x","y"] as const).map(k=><label key={k}>{k==="x"?"横向":"纵向"} {m[k]}%
        <input type="range" min="0" max="100" value={m[k]} onChange={e=>updateMark(i,{[k]:+e.target.value})}/>
      </label>)}
      <button className="btn btn-sm" onClick={()=>setLayer({...layer,marks:layer.marks.filter((_,j)=>i!==j)})}>删除标注</button>
    </div>)}
    <button className="btn" disabled={layer.marks.length>=40} onClick={()=>{
      setAudience("teacher");setLayer({...layer,marks:[...layer.marks,{text:"",audience:"teacher",x:50,y:50}]})
    }}>添加标注</button>
    <label>已知条件（仅编辑时可见）<textarea rows={2} className="textarea" maxLength={2000} value={layer.facts} onChange={e=>setLayer({...layer,facts:e.target.value})}/></label>
    <label>替换原图<input type="file" accept="image/png,image/jpeg,image/webp" disabled={busy} onChange={async e=>{
      const file=e.target.files?.[0];if(!file)return;
      setBusy(true);setError("");
      try{
        const id=await storeImage(file,mode==="offline");
        setAsset(id);setLayer(emptyLayer(id));
      }catch(e){setError((e as Error).message)}finally{setBusy(false)}
    }}/></label>
    {asset!==image.asset_id&&<div role="alert">新图不会沿用原标注和已知条件。请对照题干、分问和答案复核后再替换。</div>}
    {error&&<div role="alert">{error}</div>}
    <button className="btn" disabled={busy||!!error||layer.marks.some(m=>!m.text.trim())} onClick={()=>{apply(next);setOpen(false)}}>
      {asset!==image.asset_id?"已复核，确认替换":"应用配图"}</button>
    <button className="btn" disabled={busy} onClick={()=>{setLayer(readLayer(image));setAsset(image.asset_id);setScope(prefix);setError("");setOpen(false)}}>放弃修改</button>
  </div>
}
