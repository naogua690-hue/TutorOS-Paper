import {uploadAsset} from "../../api";
import {saveLocalAsset} from "../../localStore";
function inferImageExt(file: File): "png" | "jpg" | "webp" {
  const mime = (file.type || "").toLowerCase();
  if (mime === "image/jpeg" || mime === "image/jpg") return "jpg";
  if (mime === "image/webp") return "webp";
  if (mime === "image/png") return "png";
  const lowerName = (file.name || "").toLowerCase();
  if (lowerName.endsWith(".jpg") || lowerName.endsWith(".jpeg")) return "jpg";
  if (lowerName.endsWith(".webp")) return "webp";
  return "png";
}

async function computeSha256Hex(bytes: Uint8Array): Promise<string> {
  const copy = new Uint8Array(bytes);
  const digest = await crypto.subtle.digest("SHA-256", copy);
  const hashBytes = new Uint8Array(digest);
  let hex = "";
  for (let i = 0; i < hashBytes.length; i++) {
    hex += hashBytes[i].toString(16).padStart(2, "0");
  }
  return hex;
}

export async function storeImage(file:File,offline:boolean) {
  if(file.size>20*1024*1024) throw Error("图片超过 20 MB");
  const ext=inferImageExt(file);
  const bytes=new Uint8Array(await file.arrayBuffer());
  if(offline){
    const id=await computeSha256Hex(bytes);
    await saveLocalAsset(id,bytes,ext);
    return id;
  }
  const {asset_id}=await uploadAsset(file);
  await saveLocalAsset(asset_id,bytes,ext).catch(()=>{});
  return asset_id;
}
