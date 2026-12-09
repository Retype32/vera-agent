import { Fragment, type ReactNode } from "react";

export interface BulletItem {
  text: string;
  sub: string[];
}

export type Block =
  | { kind: "heading"; text: string }
  | { kind: "paragraph"; text: string }
  | { kind: "list"; items: BulletItem[] };

/** Parse lightweight Markdown (headings, bullet lists, paragraphs) into safe structured blocks. */
export function parseBlocks(source: string): Block[] {
  const lines = source.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];
  let para: string[] = [];
  let items: BulletItem[] = [];

  const flushPara = () => {
    if (para.length > 0) {
      blocks.push({ kind: "paragraph", text: para.join("\n") });
      para = [];
    }
  };
  const flushList = () => {
    if (items.length > 0) {
      blocks.push({ kind: "list", items });
      items = [];
    }
  };

  for (const raw of lines) {
    const trimmed = raw.trim();
    if (!trimmed) {
      flushPara();
      flushList();
      continue;
    }
    const heading = trimmed.match(/^#{1,4}\s+(.+)$/);
    if (heading?.[1]) {
      flushPara();
      flushList();
      blocks.push({ kind: "heading", text: heading[1].trim() });
      continue;
    }
    const last = items.at(-1);
    const subBullet = raw.match(/^\s{2,}[-*]\s+(.+)$/);
    if (subBullet?.[1] && last) {
      last.sub.push(subBullet[1].trim());
      continue;
    }
    const bullet = trimmed.match(/^[-*]\s+(.+)$/);
    if (bullet?.[1]) {
      flushPara();
      items.push({ text: bullet[1].trim(), sub: [] });
      continue;
    }
    // Continuation line indented under a bullet (e.g. "  Why it matters: ...").
    if (raw.startsWith("  ") && last) {
      last.sub.push(trimmed);
      continue;
    }
    flushList();
    para.push(trimmed);
  }
  flushPara();
  flushList();
  return blocks;
}

/** Render inline **bold** and `code` spans as safe React elements (never raw HTML). */
function renderInline(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return <code key={i}>{part.slice(1, -1)}</code>;
    }
    return <Fragment key={i}>{part}</Fragment>;
  });
}

export function RichText({ text }: { text: string }) {
  const blocks = parseBlocks(text);
  return (
    <div className="chat-reply">
      {blocks.map((block, i) => {
        if (block.kind === "heading") {
          return (
            <h4 key={i} className="reply-heading">
              {renderInline(block.text)}
            </h4>
          );
        }
        if (block.kind === "list") {
          return (
            <ul key={i} className="reply-list">
              {block.items.map((item, j) => (
                <li key={j}>
                  {renderInline(item.text)}
                  {item.sub.length > 0 && (
                    <ul className="reply-sublist">
                      {item.sub.map((s, k) => (
                        <li key={k}>{renderInline(s)}</li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          );
        }
        return <p key={i}>{renderInline(block.text)}</p>;
      })}
    </div>
  );
}
