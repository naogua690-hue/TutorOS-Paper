import { createContext, useContext, useEffect, useState, type CSSProperties } from "react";
import { getLocalAsset } from "../localStore";
import type { RuntimeMode } from "../platform";

export const RuntimeModeContext = createContext<RuntimeMode>("desktop");

function mimeForExt(ext: string): string {
  const clean = ext.toLowerCase().replace(/^\./, "");
  if (clean === "jpg" || clean === "jpeg") return "image/jpeg";
  if (clean === "webp") return "image/webp";
  return "image/png";
}

import type {RenderLayer} from "../../../packages/paper-core/src/overlay";
import {composeImage} from "../compose";
interface AssetImageProps {
  overlay?:RenderLayer;
  assetId: string;
  alt: string;
  className?: string;
  style?: CSSProperties;
}

export function AssetImage({ assetId, alt, className, style, overlay }: AssetImageProps) {
  const runtimeMode = useContext(RuntimeModeContext);
  const [src, setSrc] = useState<string | null>(() =>
    runtimeMode === "offline" ? null : `/api/assets/${encodeURIComponent(assetId)}`
  );
  const [fallbackTried, setFallbackTried] = useState(false);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    let active = true;
    let objectUrl: string | null = null;

    setMissing(false);
    setFallbackTried(false);

    if (runtimeMode === "offline") {
      setSrc(null);
      void getLocalAsset(assetId)
        .then((record) => {
          if (!active) return;
          if (!record) {
            setMissing(true);
            return;
          }
          const copy = new Uint8Array(record.bytes);
          objectUrl = URL.createObjectURL(
            new Blob([copy], { type: mimeForExt(record.ext) })
          );
          setSrc(objectUrl);
        })
        .catch(() => {
          if (active) setMissing(true);
        });
    } else {
      setSrc(`/api/assets/${encodeURIComponent(assetId)}`);
    }

    return () => {
      active = false;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [assetId, runtimeMode]);

  useEffect(() => {
    if (!fallbackTried) return;
    let active = true;
    let objectUrl: string | null = null;

    void getLocalAsset(assetId)
      .then((record) => {
        if (!active) return;
        if (!record) {
          setMissing(true);
          return;
        }
        const copy = new Uint8Array(record.bytes);
        objectUrl = URL.createObjectURL(
          new Blob([copy], { type: mimeForExt(record.ext) })
        );
        setSrc(objectUrl);
      })
      .catch(() => {
        if (active) setMissing(true);
      });

    return () => {
      active = false;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [fallbackTried, assetId]);

  const [rendered,setRendered]=useState<{key:string;url:string}>();
  const key=JSON.stringify([src,assetId,overlay]);
  useEffect(()=>{
    if(!overlay||!src) return;
    let active=true,url="";
    fetch(src).then(r=>{if(!r.ok)throw Error();return r.blob()})
      .then(b=>composeImage(b,overlay)).then(blob=>{
        if(active){url=URL.createObjectURL(blob);setRendered({key,url})}
      }).catch(()=>{
        if(!active)return;
        if(runtimeMode==="desktop"&&!fallbackTried)setFallbackTried(true);
        else setMissing(true);
      });
    return ()=>{active=false;if(url) URL.revokeObjectURL(url)};
  },[key]);

  if (missing || (!src && runtimeMode === "offline" && fallbackTried)) {
    return (
      <div className={`asset-missing ${className ?? ""}`} style={style} role="img" aria-label={alt}>
        {alt || "题图"}尚未下载
      </div>
    );
  }

  if (!src || (overlay&&rendered?.key!==key)) {
    return null;
  }

  return (
    <img
      src={overlay?rendered?.url:src}
      alt={alt}
      className={className}
      style={style}
      onError={() => {
        if (runtimeMode === "desktop" && !fallbackTried) {
          setFallbackTried(true);
        } else {
          setMissing(true);
        }
      }}
    />
  );
}
