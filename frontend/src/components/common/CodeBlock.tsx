import { useState } from 'react';
import { CopyIcon } from './Icons';

interface CodeBlockProps {
  content: string;
  language?: string;
  maxHeight?: string;
  title?: string;
}

export function CodeBlock({ content, language = 'json', maxHeight = 'max-h-72', title }: CodeBlockProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    void navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="rounded border border-zinc-800 bg-zinc-950/80 overflow-hidden text-xs">
      <div className="flex items-center justify-between border-b border-zinc-800/80 px-3 py-1.5 bg-zinc-900/60">
        <span className="font-mono text-zinc-400 font-medium">
          {title || language.toUpperCase()}
        </span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800 transition"
          title="Copy content"
        >
          <CopyIcon className="h-3.5 w-3.5" />
          <span>{copied ? 'Copied' : 'Copy'}</span>
        </button>
      </div>
      <pre className={`overflow-x-auto p-3 font-mono text-zinc-300 ${maxHeight} leading-relaxed`}>
        <code>{content}</code>
      </pre>
    </div>
  );
}
