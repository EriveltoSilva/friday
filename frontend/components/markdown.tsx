"use client";

/** An answer's markdown (GFM: tables, lists, code), with the wey frontend's code block. */

import { Check, Copy } from "lucide-react";
import { type ComponentProps, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { Button } from "@/components/ui/button";

export function Markdown({ content }: { content: string }) {
  return (
    <div className="prose-chat">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          pre: ({ children }) => <>{children}</>,
          code: Code,
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noreferrer">
              {children}
            </a>
          ),
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}

function Code({ className, children }: ComponentProps<"code">) {
  const language = /language-([\w-]+)/.exec(className ?? "")?.[1];
  const code = String(children ?? "");
  // fenced blocks have a language or span lines; the rest is inline `code`
  if (!language && !code.includes("\n")) return <code>{children}</code>;
  return <CodeBlock language={language ?? ""} code={code.replace(/\n$/, "")} />;
}

function CodeBlock({ language, code }: { language: string; code: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    void navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };
  return (
    <div className="overflow-hidden rounded-lg border border-border bg-[#1a1918]">
      <div className="flex items-center justify-between bg-white/5 px-4 py-1.5 text-xs">
        <span className="text-muted-foreground">{language || "código"}</span>
        <Button
          variant="ghost"
          size="sm"
          onClick={copy}
          aria-label="Copiar"
          className="h-7 px-2 text-muted-foreground hover:text-foreground"
        >
          {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
        </Button>
      </div>
      <pre className="overflow-x-auto p-4">
        <code className="font-mono text-sm leading-relaxed whitespace-pre">{code}</code>
      </pre>
    </div>
  );
}
