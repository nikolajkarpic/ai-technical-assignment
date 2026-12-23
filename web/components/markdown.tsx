import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { cn } from "@/lib/utils";

const PROSE = "max-w-[70ch]";
const SCROLLS = "max-w-full overflow-x-auto rounded-lg border outline-none focus-visible:ring-3 focus-visible:ring-ring";
const HEADING = cn(PROSE, "font-semibold leading-snug");

// Answers are model output: nothing in them may load from, or lead to, another site.
// Raw HTML stays off because rehype-raw is not added.
const components: Components = {
  a: ({ children }) => <>{children}</>,
  img: ({ alt }) => <>{alt}</>,
  // The page owns h1 and h2.
  h1: ({ children }) => <h3 className={cn(HEADING, "text-lg")}>{children}</h3>,
  h2: ({ children }) => <h4 className={cn(HEADING, "text-base")}>{children}</h4>,
  h3: ({ children }) => <h5 className={HEADING}>{children}</h5>,
  h4: ({ children }) => <h5 className={HEADING}>{children}</h5>,
  h5: ({ children }) => <h5 className={HEADING}>{children}</h5>,
  h6: ({ children }) => <h5 className={HEADING}>{children}</h5>,
  p: ({ children }) => <p className={PROSE}>{children}</p>,
  ul: ({ children }) => <ul className={cn(PROSE, "list-disc space-y-1 pl-5")}>{children}</ul>,
  ol: ({ children, start }) => (
    <ol start={start} className={cn(PROSE, "list-decimal space-y-1 pl-5")}>
      {children}
    </ol>
  ),
  blockquote: ({ children }) => <blockquote className={cn(PROSE, "border-l-2 pl-3")}>{children}</blockquote>,
  pre: ({ children }) => (
    <pre tabIndex={0} className={cn(SCROLLS, "bg-muted p-3 text-[0.85em]")}>
      {children}
    </pre>
  ),
  code: ({ children }) => <code className="font-mono">{children}</code>,
  table: ({ children }) => (
    <div tabIndex={0} role="group" aria-label="Table" className={SCROLLS}>
      <table className="w-full border-collapse text-sm tabular-nums [overflow-wrap:normal]">{children}</table>
    </div>
  ),
  thead: ({ children }) => <thead className="bg-muted">{children}</thead>,
  tr: ({ children }) => <tr className="border-b last:border-b-0">{children}</tr>,
  // `style` carries the column alignment written in the Markdown.
  th: ({ children, style }) => (
    <th scope="col" style={style} className="border-r px-3 py-2 text-left font-semibold last:border-r-0">
      {children}
    </th>
  ),
  td: ({ children, style }) => (
    <td style={style} className="border-r px-3 py-2 align-top last:border-r-0">
      {children}
    </td>
  ),
};

/** As in `_Markdown` of assistant/cli.py: a `[NAME_1]: $500` line must not vanish as a link definition, and `&#64;` must
 * not turn into a character that the check for private data did not see. */
function keepAsWritten(this: any) {
  const data = this.data();
  (data.micromarkExtensions ??= []).push({
    disable: { null: ["definition", "gfmFootnoteDefinition", "characterReference"] },
  });
}

export function Markdown({ text }: { text: string }) {
  return (
    <div className="min-w-0 space-y-3 leading-relaxed [overflow-wrap:anywhere]">
      {/* singleTilde: otherwise "~5% (~$300)", two approximate figures, is shown crossed out. */}
      <ReactMarkdown remarkPlugins={[[remarkGfm, { singleTilde: false }], keepAsWritten]} components={components}>
        {text}
      </ReactMarkdown>
    </div>
  );
}
