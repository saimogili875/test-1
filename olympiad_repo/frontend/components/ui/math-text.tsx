'use client';

import React, { useMemo } from 'react';
import katex from 'katex';
import { GeometryDiagram } from './geometry-diagram';
import type { GeometryDiagramSpec } from '@/lib/geometry/types';

export interface MathTextProps {
  content?: string | null;
  imageUrl?: string | null;
  imageAlt?: string;
  diagrams?: GeometryDiagramSpec[];
  className?: string;
  inline?: boolean;
}

interface Segment {
  type: 'text' | 'inline-math' | 'block-math' | 'diagram';
  value: string;
}

export function MathText({
  content = '',
  imageUrl,
  imageAlt = 'Illustration',
  diagrams,
  className = '',
  inline = false,
}: MathTextProps) {
  const diagramMap = useMemo(() => {
    const map = new Map<string, GeometryDiagramSpec>();
    if (diagrams) {
      for (const d of diagrams) {
        if (d?.diagram_id) map.set(d.diagram_id, d);
      }
    }
    return map;
  }, [diagrams]);

  const segments = useMemo<Segment[]>(() => {
    if (!content) return [];

    const result: Segment[] = [];
    const regex = /(\$\$[\s\S]*?\$\$|\$(?:\\.|[^$\n])+\$|\[\[diagram:([A-Za-z0-9_-]+)\]\])/g;
    let lastIndex = 0;
    let match: RegExpExecArray | null;

    while ((match = regex.exec(content)) !== null) {
      const matchIndex = match.index;
      if (matchIndex > lastIndex) {
        result.push({
          type: 'text',
          value: content.substring(lastIndex, matchIndex),
        });
      }

      const matchText = match[0];
      if (match[2]) {
        result.push({
          type: 'diagram',
          value: match[2],
        });
      } else if (matchText.startsWith('$$') && matchText.endsWith('$$')) {
        result.push({
          type: 'block-math',
          value: matchText.slice(2, -2).trim(),
        });
      } else if (matchText.startsWith('$') && matchText.endsWith('$')) {
        result.push({
          type: 'inline-math',
          value: matchText.slice(1, -1).trim(),
        });
      } else {
        result.push({
          type: 'text',
          value: matchText,
        });
      }

      lastIndex = regex.lastIndex;
    }

    if (lastIndex < content.length) {
      result.push({
        type: 'text',
        value: content.substring(lastIndex),
      });
    }

    return result;
  }, [content]);

  const renderMath = (formula: string, displayMode: boolean) => {
    try {
      const html = katex.renderToString(formula, {
        displayMode,
        throwOnError: false,
        strict: false,
      });
      return (
        <span
          className={displayMode ? 'block my-2 overflow-x-auto text-center' : 'inline-block mx-0.5 align-middle'}
          dangerouslySetInnerHTML={{ __html: html }}
        />
      );
    } catch {
      return <span>{displayMode ? `$$${formula}$$` : `$${formula}$`}</span>;
    }
  };

  const Component = inline ? 'span' : 'div';

  return (
    <Component className={className}>
      {segments.map((seg, idx) => {
        if (seg.type === 'block-math') {
          return <React.Fragment key={idx}>{renderMath(seg.value, true)}</React.Fragment>;
        }
        if (seg.type === 'inline-math') {
          return <React.Fragment key={idx}>{renderMath(seg.value, false)}</React.Fragment>;
        }
        if (seg.type === 'diagram') {
          return (
            <GeometryDiagram
              key={idx}
              diagramId={seg.value}
              spec={diagramMap.get(seg.value)}
            />
          );
        }
        return (
          <span key={idx} className="whitespace-pre-line">
            {seg.value}
          </span>
        );
      })}

      {imageUrl && (
        <div className="my-2 max-w-full">
          <img
            src={imageUrl}
            alt={imageAlt}
            className="max-h-72 max-w-full rounded-xl border border-slate-700/60 bg-slate-950/60 object-contain p-1 shadow-sm"
            loading="lazy"
          />
        </div>
      )}
    </Component>
  );
}
