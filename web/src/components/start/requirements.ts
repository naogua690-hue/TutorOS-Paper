import type { PaperDocument, PaperListItem, ParseResponse, PrintProfile } from "../../../../contracts/types";

export const scenes = {
  随堂小测:"刚讲完什么？例如，七年级英语刚学了一般过去时，想用五分钟看看大家会不会用。",
  专项训练:"想集中练什么？例如，二次函数的顶点式，先直接读顶点，再练配方。",
  错题变式:"希望怎么变？例如，换个情境再来三道，最后一道稍难。",
  基础补弱:"学生卡在哪里？例如，分数加减老忘记通分，先给一道例题，再出六道练习。",
  考前复习:"考哪些内容？例如，八年级英语前三单元，重点练易错的时态。",
  综合试卷:"例如，初二数学期中卷，90 分钟，100 分，最后两题拉开差距。"
}
export type Props={
  paper?:PaperDocument; variant:string;current:boolean; offline:boolean; recent:PaperListItem[]; profile:PrintProfile
  initial:"home"|"paste"|"add"; subject:string
  resume?:()=>void; open:(id:string)=>void; blank:(subject:string)=>void; back:()=>void
  done:(result:ParseResponse,mode:string,usageNote?:string,mergeMatchingSections?:boolean)=>void; working:(busy:boolean)=>void
}
export function remembered(key:string, fallback=""){
  try{return sessionStorage.getItem("paper."+key)??fallback}catch{return fallback}
}
export function remember(key:string,v:string){
  try{sessionStorage.setItem("paper."+key,v)}catch{/* keep in memory */}
}
