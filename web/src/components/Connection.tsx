import {useEffect,useState,useCallback} from "react"

export function useConnection(offline:boolean){
  const [model,setModel]=useState("")
  const [message,setMessage]=useState("正在检查本机设置…")
  const [open,setOpen]=useState(false)
  const [waiting,setWaiting]=useState(false)
  const [error,setError]=useState("")
  const check=useCallback(async()=>{
    try{
      if(offline)throw Error()
      const r=await fetch("/api/ai/status",{cache:"no-store"})
      if(!r.ok){
        setModel("")
        setMessage(r.status===404?"本机服务版本较旧，请重启 Paper 服务。":"暂时无法读取 AI 设置。")
        return
      }
      const x=await r.json()
      setModel(x.model||"")
      setMessage(x.model?(x.source||"本机")+" · "+x.model+" · 直接出题按用量计费":x.reason==="configuration"?"本机配置读取失败，可重新设置。":"免费整理提示词，连接后可在这里直接出题。")
    }catch{setModel("");setMessage("本机服务不可用，仍可整理提示词或粘贴试题。")}
  },[offline])
  useEffect(()=>{
    void check()
    window.addEventListener("focus",check)
    return ()=>window.removeEventListener("focus",check)
  },[check])
  async function setup(){
    setWaiting(true);setError("")
    try{
      const r=await fetch("/api/ai/setup",{method:"POST",headers:{"X-Paper-Action":"setup"}})
      const result=await r.json()
      if(!r.ok)throw Error(r.status===404?"请重启新版 Paper 服务。":result.detail)
      await check()
      if(result.saved)setOpen(false)
    }catch(e){setError(e instanceof Error?e.message:"请重启桌面端。")}
    finally{setWaiting(false)}
  }
  const panel=<div className="connection">
    {message} <button aria-expanded={open} onClick={()=>setOpen(!open)}>{model?"AI 设置":"连接本机 AI"}</button>
    {open&&<div className="connectNote">
      <strong>在 Paper 里用 DeepSeek 出题</strong>
      <p>已在这台电脑上配置 TutorOS？点「重新检测」即可沿用。也可以在 <a href="https://platform.deepseek.com/api_keys" target="_blank" rel="noreferrer">DeepSeek 开放平台</a> 创建 API Key，复制后填入本机设置窗口。</p>
      <p>新密钥由 Windows 加密，仅供当前账户的 Paper 使用，优先于 TutorOS 配置。保存不扣费。直接出题会将本次要求和参考文字发给 DeepSeek，按用量计费，请先去掉姓名。</p>
      <button disabled={waiting||offline} onClick={setup}>{waiting?"请在 Windows 窗口完成设置…":"打开本机设置"}</button>
      <button onClick={check}>重新检测</button>
      {error&&<p role="alert">{error}</p>}
    </div>}
  </div>
  return {model,panel}
}
