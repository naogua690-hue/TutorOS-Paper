import type {Audience, ImageMedia} from "./types.ts";

// Lossless envelope inside the existing 1.0 image record. Strip it before
// projecting any display text. Each occurrence can have its own edit list.
const tag="\n@paper-figure-v1:";
export type Mark={x:number;y:number;text:string;audience:"both"|"student"|"teacher"};
export type Layer={version:string;crop:number[];gray:boolean;marks:Mark[];facts:string};
export type RenderLayer=Pick<Layer,"crop"|"gray"|"marks">;
export function emptyLayer(version:string):Layer {
  return {version,crop:[0,0,0,0],gray:false,marks:[],facts:""};
}
export function captionOnly(alt:string) {return alt.split(tag,1)[0]}
export function encodeLayer(caption:string,l:Layer) {
  const clean=captionOnly(caption);
  if (l.crop.every((n)=>n===0) && l.gray===false && l.marks.length===0 && l.facts.trim()==="") return clean;
  return clean+tag+JSON.stringify(l);
}
export function readLayer(m:ImageMedia):Layer {
  const raw=m.alt.split(tag)[1];
  if (raw) {
    try {
      const l:Layer=JSON.parse(raw);
      const pct=(n:number)=>Number.isFinite(n)&&n>=0&&n<=100;
      if(l.version===m.asset_id && Array.isArray(l.crop)&&l.crop.length===4&&l.crop.every(n=>pct(n)&&n<=45)
        && typeof l.gray==="boolean"&&typeof l.facts==="string"&&Array.isArray(l.marks)&&l.marks.length<=40
        && l.marks.every(a=>pct(a.x)&&pct(a.y)&&typeof a.text==="string"&&a.text.length<=24&&["student","teacher","both"].includes(a.audience))) return l;
    }catch{/* corrupt or obsolete overlays must never expose private text */}
  }
  return emptyLayer(m.asset_id);
}
export function displayLayer(m:ImageMedia,audience:Audience):{overlay?:RenderLayer} {
  if (!m.alt.includes(tag)) return {};
  const l=readLayer(m);
  const marks=l.marks.filter(a=>a.audience==="both"||a.audience===(audience==="student"?"student":"teacher"));
  return marks.length||l.gray||l.crop.some(Boolean)?{overlay:{marks,gray:l.gray,crop:l.crop}}:{};
}
