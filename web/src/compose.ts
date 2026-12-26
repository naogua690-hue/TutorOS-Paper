import type {RenderLayer} from "../../packages/paper-core/src/overlay";

export async function composeImage(bytes:Blob,l:RenderLayer) {
  const src=await createImageBitmap(bytes);
  try {
    const [left,top,right,bottom]=l.crop;
    const x=Math.floor(src.width*left/100),y=Math.floor(src.height*top/100);
    const w=Math.max(1,Math.floor(src.width*(100-right)/100)-x);
    const h=Math.max(1,Math.floor(src.height*(100-bottom)/100)-y);
    const scale=l.marks.length?Math.max(1,1200/Math.max(w,h)):1;
    const canvas=document.createElement("canvas");
    canvas.width=Math.max(1,Math.round(w*scale));canvas.height=Math.max(1,Math.round(h*scale));
    const ctx=canvas.getContext("2d");
    if(!ctx) throw Error("无法处理图片");
    ctx.fillStyle="white";ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(src,x,y,w,h,0,0,canvas.width,canvas.height);
    if(l.gray){
      const pixels=ctx.getImageData(0,0,canvas.width,canvas.height);
      const a=pixels.data;
      for(let i=0;i<a.length;i+=4) a[i]=a[i+1]=a[i+2]=a[i]*.299+a[i+1]*.587+a[i+2]*.114;
      ctx.putImageData(pixels,0,0);
    }
    const size=Math.max(10,Math.round(canvas.width*.045));
    ctx.font=size+"px SimSun, sans-serif";
    ctx.textAlign="center";ctx.textBaseline="middle";ctx.lineWidth=Math.max(2,size/7.5);
    ctx.fillStyle="black";ctx.strokeStyle="white";
    for(const m of l.marks){
      const x=canvas.width*m.x/100,y=canvas.height*m.y/100;
      ctx.strokeText(m.text,x,y);ctx.fillText(m.text,x,y);
    }
    return await new Promise<Blob>((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(Error("合成失败")),"image/png"));
  } finally {src.close()}
}
