'use client';

import React, { useMemo } from 'react';
import { resolveGeometryDiagram } from '@/lib/geometry/engine';
import { getGeometryDiagramSpec } from '@/lib/geometry/registry';
import { renderGeometrySceneToSvg } from '@/lib/geometry/svg-renderer';
import type { GeometryDiagramSpec } from '@/lib/geometry/types';

export interface GeometryDiagramProps {
  diagramId?: string;
  spec?: GeometryDiagramSpec;
  className?: string;
  showValidationErrors?: boolean;
  maxWidthPx?: number;
}

export function GeometryDiagram({
  diagramId,
  spec,
  className = '',
  showValidationErrors = true,
  maxWidthPx = 420,
}: GeometryDiagramProps) {
  const resolvedSpec = useMemo(() => {
    if (spec) return spec;
    if (diagramId) return getGeometryDiagramSpec(diagramId);
    return undefined;
  }, [diagramId, spec]);

  const rendered = useMemo(() => {
    if (!resolvedSpec) {
      return {
        svg: null,
        errors: [
          {
            level: 'error' as const,
            diagram_id: diagramId || 'UNKNOWN',
            code: 'MISSING_DIAGRAM_REFERENCE',
            message: `Diagram "${diagramId || 'unknown'}" was not found in the geometry registry.`,
          },
        ],
        warnings: [],
      };
    }

    const scene = resolveGeometryDiagram(resolvedSpec);
    const errors = scene.issues.filter((i) => i.level === 'error');
    const warnings = scene.issues.filter((i) => i.level === 'warning');
    const svg = errors.length === 0 ? renderGeometrySceneToSvg(scene) : null;

    return { svg, errors, warnings };
  }, [resolvedSpec, diagramId]);

  if (rendered.errors.length > 0) {
    if (!showValidationErrors) return null;
    return (
      <div
        className={`my-2 rounded-xl border border-rose-500/40 bg-rose-950/30 p-3 text-xs text-rose-200 ${className}`}
        data-diagram-error={diagramId || resolvedSpec?.diagram_id || 'unknown'}
      >
        <p className="font-bold text-rose-300 mb-1">
          Diagram Validation Error ({diagramId || resolvedSpec?.diagram_id || 'unknown'})
        </p>
        <ul className="list-disc pl-4 space-y-0.5">
          {rendered.errors.map((err, idx) => (
            <li key={idx}>
              <span className="font-mono text-[11px]">[{err.code}]</span>{' '}
              {err.object_id ? <span className="font-mono">({err.object_id}) </span> : null}
              {err.message}
            </li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div
      className={`my-3 w-full ${className}`}
      style={{ maxWidth: `${maxWidthPx}px` }}
      data-diagram-id={resolvedSpec?.diagram_id}
    >
      <div
        className="w-full overflow-hidden rounded-xl border border-slate-700/70 bg-slate-950 shadow-sm"
        dangerouslySetInnerHTML={{ __html: rendered.svg || '' }}
      />
      {showValidationErrors && rendered.warnings.length > 0 && (
        <div className="mt-1.5 rounded-lg border border-amber-500/30 bg-amber-950/20 px-2.5 py-1.5 text-[11px] text-amber-300">
          {rendered.warnings.map((w, idx) => (
            <div key={idx}>
              [{w.code}] {w.message}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
