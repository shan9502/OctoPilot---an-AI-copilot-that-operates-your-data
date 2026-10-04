import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Check, Copy, Sparkles } from 'lucide-react';

interface MarkdownRendererProps {
  content: string;
}

// Regex to capture numbers, currency, percentages, and prominent status terms in plain text
const HIGHLIGHT_REGEX = /((?:\$|€|£)\s*[\d,]+(?:\.\d+)?(?:\s*[kmbKMB])?|[+-]?\d+(?:\.\d+)?%|\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b|\b(?:Completed|Approved|Confirmed|Created|Deleted|Updated|Success|Active|Warning|Attention|Top \d+)\b)/g;

/**
 * Highlights metrics, currencies, percentages, and status words inside raw text nodes.
 */
function highlightPlainText(text: string): React.ReactNode[] {
  if (!text || typeof text !== 'string') return [text];

  const parts = text.split(HIGHLIGHT_REGEX);
  if (parts.length <= 1) return [text];

  return parts.map((part, idx) => {
    if (!part) return null;

    // Currency ($120K, $4,500.00, etc.)
    if (/^(?:\$|€|£)/.test(part)) {
      return (
        <span key={idx} className="hl-pill hl-currency" title="Financial Metric">
          {part}
        </span>
      );
    }

    // Percentage (+15.2%, -4.0%, 98%)
    if (/[+-]?\d+(?:\.\d+)?%$/.test(part)) {
      const isNegative = part.startsWith('-');
      return (
        <span
          key={idx}
          className={`hl-pill hl-percent ${isNegative ? 'hl-negative' : 'hl-positive'}`}
          title="Rate / Percentage"
        >
          {part}
        </span>
      );
    }

    // Formatted numbers (1,450, 100,000, etc.)
    if (/^\d{1,3}(?:,\d{3})+(?:\.\d+)?$/.test(part)) {
      return (
        <span key={idx} className="hl-pill hl-number" title="Quantity / Volume">
          {part}
        </span>
      );
    }

    // Key operational status tokens
    if (/^(Completed|Approved|Confirmed|Created|Success|Active)$/.test(part)) {
      return (
        <span key={idx} className="hl-pill hl-success" title="Confirmed Status">
          {part}
        </span>
      );
    }

    if (/^(Deleted|Warning|Attention|Failed)$/.test(part)) {
      return (
        <span key={idx} className="hl-pill hl-warning" title="Action / Alert">
          {part}
        </span>
      );
    }

    return part;
  });
}

/**
 * Recursively applies highlights to React children without breaking nested React components.
 */
function processChildren(children: React.ReactNode): React.ReactNode {
  return React.Children.map(children, (child) => {
    if (typeof child === 'string') {
      return highlightPlainText(child);
    }
    return child;
  });
}

export const MarkdownRenderer: React.FC<MarkdownRendererProps> = ({ content }) => {
  const [copiedCodeId, setCopiedCodeId] = useState<string | null>(null);

  const copyCode = (code: string, id: string) => {
    navigator.clipboard.writeText(code);
    setCopiedCodeId(id);
    setTimeout(() => setCopiedCodeId(null), 1500);
  };

  return (
    <div className="markdown-body">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          // Paragraph with plain-text highlighting
          p({ children, ...props }: any) {
            return (
              <p className="markdown-paragraph" {...props}>
                {processChildren(children)}
              </p>
            );
          },

          // Bold elements with executive accent styling
          strong({ children, ...props }: any) {
            const textContent = React.Children.toArray(children)
              .map((c) => (typeof c === 'string' ? c : ''))
              .join('');

            const isCurrency = /[\$€£]/.test(textContent);
            const isPercent = /%/.test(textContent);
            const isNumber = /\b\d+([.,]\d+)?\b/.test(textContent);

            let variant = 'hl-strong-keyword';
            if (isCurrency) variant = 'hl-strong-currency';
            else if (isPercent) variant = 'hl-strong-percent';
            else if (isNumber) variant = 'hl-strong-number';

            return (
              <strong className={`hl-strong ${variant}`} {...props}>
                {children}
              </strong>
            );
          },

          // Highlight mark tag
          mark({ children, ...props }: any) {
            return (
              <mark className="hl-mark" {...props}>
                {processChildren(children)}
              </mark>
            );
          },

          // List item with bullet dot and text highlights
          li({ children, ...props }: any) {
            return (
              <li className="markdown-list-item" {...props}>
                <span className="list-item-bullet-dot" />
                <span className="list-item-content">{processChildren(children)}</span>
              </li>
            );
          },

          // Executive Takeaway Callout (Blockquotes)
          blockquote({ children, ...props }: any) {
            return (
              <div className="executive-takeaway-box" {...props}>
                <div className="takeaway-header">
                  <Sparkles size={14} className="text-indigo-400" />
                  <span>Executive Insight</span>
                </div>
                <div className="takeaway-body">{processChildren(children)}</div>
              </div>
            );
          },

          // Custom code block with copy button
          code({ node, inline, className, children, ...props }: any) {
            const match = /language-(\w+)/.exec(className || '');
            const codeText = String(children).replace(/\n$/, '');
            const codeId = Math.random().toString(36).substring(2, 9);
            const isCopied = copiedCodeId === codeId;

            if (!inline && match) {
              return (
                <div className="code-block-wrapper">
                  <div className="code-block-header">
                    <span className="code-lang-tag">{match[1]}</span>
                    <button
                      type="button"
                      onClick={() => copyCode(codeText, codeId)}
                      className="btn-copy-code"
                      title="Copy code"
                    >
                      {isCopied ? (
                        <>
                          <Check size={12} className="text-emerald-400" />
                          <span>Copied!</span>
                        </>
                      ) : (
                        <>
                          <Copy size={12} />
                          <span>Copy</span>
                        </>
                      )}
                    </button>
                  </div>
                  <pre className="code-block-pre">
                    <code className={className} {...props}>
                      {children}
                    </code>
                  </pre>
                </div>
              );
            }

            return (
              <code className={inline ? 'inline-code' : 'block-code'} {...props}>
                {children}
              </code>
            );
          },

          // Custom table wrapper for responsiveness
          table({ children }: any) {
            return (
              <div className="markdown-table-wrapper">
                <table className="markdown-table">{children}</table>
              </div>
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
};
