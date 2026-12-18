import katex from "katex";
import "katex/dist/katex.min.css";

interface MathTextProps {
  text: string;
  className?: string;
}

export function MathText({ text, className }: MathTextProps) {
  if (!text) return null;

  // Split on $$...$$ (display) or $...$ (inline)
  const tokens: Array<{ type: "text" | "inline" | "display"; value: string }> = [];
  const regex = /\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      tokens.push({ type: "text", value: text.slice(lastIndex, match.index) });
    }
    if (match[1] !== undefined) {
      tokens.push({ type: "display", value: match[1] });
    } else if (match[2] !== undefined) {
      tokens.push({ type: "inline", value: match[2] });
    }
    lastIndex = regex.lastIndex;
  }
  if (lastIndex < text.length) {
    tokens.push({ type: "text", value: text.slice(lastIndex) });
  }

  return (
    <span className={className} style={{ whiteSpace: "pre-wrap" }}>
      {tokens.map((tok, idx) => {
        if (tok.type === "text") {
          return <span key={idx}>{tok.value}</span>;
        }
        try {
          const html = katex.renderToString(tok.value, {
            displayMode: tok.type === "display",
            throwOnError: false,
            strict: false,
          });
          return (
            <span
              key={idx}
              dangerouslySetInnerHTML={{ __html: html }}
            />
          );
        } catch {
          return <span key={idx}>{tok.type === "display" ? `$$${tok.value}$$` : `$${tok.value}$`}</span>;
        }
      })}
    </span>
  );
}
