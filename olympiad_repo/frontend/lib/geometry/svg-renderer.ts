import type { LabelPosition, Point2D, ResolvedGeometryScene } from './types';

function escapeXml(str: string): string {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

function toSvg(pt: Point2D, scene: ResolvedGeometryScene): [number, number] {
  const { originSvgX, originSvgY, scaleX, scaleY } = scene.transform;
  return [originSvgX + pt[0] * scaleX, originSvgY - pt[1] * scaleY];
}

function labelOffset(pos: LabelPosition): [number, number, 'start' | 'middle' | 'end'] {
  switch (pos) {
    case 'top':
      return [0, -12, 'middle'];
    case 'bottom':
      return [0, 16, 'middle'];
    case 'left':
      return [-12, 4, 'end'];
    case 'right':
      return [12, 4, 'start'];
    case 'top-left':
      return [-10, -10, 'end'];
    case 'top-right':
      return [10, -10, 'start'];
    case 'bottom-left':
      return [-10, 16, 'end'];
    case 'bottom-right':
      return [10, 16, 'start'];
    case 'auto':
    default:
      return [10, -10, 'start'];
  }
}

export function renderGeometrySceneToSvg(scene: ResolvedGeometryScene): string {
  const { spec, transform } = scene;
  const { viewBoxWidth: W, viewBoxHeight: H, scale, mathMinX, mathMaxX, mathMinY, mathMaxY } = transform;
  const isLight = spec.rendering?.theme === 'light';

  const bgFill = isLight ? '#ffffff' : '#0b1120';
  const gridStroke = isLight ? '#e2e8f0' : '#1e293b';
  const axisStroke = isLight ? '#64748b' : '#475569';
  const axisTextFill = isLight ? '#475569' : '#94a3b8';
  const defaultStroke = isLight ? '#0f172a' : '#e2e8f0';
  const defaultPointFill = isLight ? '#2563eb' : '#60a5fa';
  const defaultLabelFill = isLight ? '#0f172a' : '#f8fafc';

  const parts: string[] = [];
  const responsive = spec.rendering?.responsive !== false;
  const preserveAspect = spec.rendering?.preserve_aspect_ratio !== false ? 'xMidYMid meet' : 'none';

  parts.push(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="${preserveAspect}" ${
      responsive ? 'style="width:100%;height:auto;max-width:100%;display:block;"' : `width="${W}" height="${H}"`
    } role="img" aria-label="${escapeXml(spec.diagram_metadata?.description || spec.diagram_id)}">`
  );

  // Defs for arrow markers and label halo
  parts.push(`<defs>
    <marker id="axis-arrow-${escapeXml(spec.diagram_id)}" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1.5 L 8 5 L 0 8.5 z" fill="${axisStroke}" />
    </marker>
  </defs>`);

  // Background
  parts.push(`<rect x="0" y="0" width="${W}" height="${H}" rx="12" fill="${bgFill}" />`);

  // Grid lines
  if (spec.coordinate_system.show_grid) {
    const step = spec.coordinate_system.grid_step ?? 1;
    parts.push('<g class="geometry-grid">');
    for (let x = Math.ceil(mathMinX / step) * step; x <= mathMaxX + 1e-6; x += step) {
      const [sx] = toSvg([x, 0], scene);
      const [, syTop] = toSvg([0, mathMaxY], scene);
      const [, syBot] = toSvg([0, mathMinY], scene);
      parts.push(`<line x1="${sx.toFixed(2)}" y1="${syTop.toFixed(2)}" x2="${sx.toFixed(2)}" y2="${syBot.toFixed(2)}" stroke="${gridStroke}" stroke-width="1" />`);
    }
    for (let y = Math.ceil(mathMinY / step) * step; y <= mathMaxY + 1e-6; y += step) {
      const [sxLeft] = toSvg([mathMinX, 0], scene);
      const [sxRight] = toSvg([mathMaxX, 0], scene);
      const [, sy] = toSvg([0, y], scene);
      parts.push(`<line x1="${sxLeft.toFixed(2)}" y1="${sy.toFixed(2)}" x2="${sxRight.toFixed(2)}" y2="${sy.toFixed(2)}" stroke="${gridStroke}" stroke-width="1" />`);
    }
    parts.push('</g>');
  }

  // Coordinate Axes
  const [xAxisLeft, yZero] = toSvg([mathMinX, 0], scene);
  const [xAxisRight] = toSvg([mathMaxX, 0], scene);
  const [xZero, yAxisTop] = toSvg([0, mathMaxY], scene);
  const [, yAxisBottom] = toSvg([0, mathMinY], scene);

  parts.push('<g class="geometry-axes">');
  if (spec.coordinate_system.show_x_axis && mathMinY <= 0 && mathMaxY >= 0) {
    parts.push(
      `<line x1="${xAxisLeft.toFixed(2)}" y1="${yZero.toFixed(2)}" x2="${xAxisRight.toFixed(2)}" y2="${yZero.toFixed(2)}" stroke="${axisStroke}" stroke-width="1.4" marker-end="url(#axis-arrow-${escapeXml(spec.diagram_id)})" />`
    );
    parts.push(
      `<text x="${(xAxisRight + 10).toFixed(2)}" y="${(yZero + 4).toFixed(2)}" fill="${axisTextFill}" font-size="13" font-style="italic" font-family="ui-serif, Georgia, serif">x</text>`
    );
  }
  if (spec.coordinate_system.show_y_axis && mathMinX <= 0 && mathMaxX >= 0) {
    parts.push(
      `<line x1="${xZero.toFixed(2)}" y1="${yAxisBottom.toFixed(2)}" x2="${xZero.toFixed(2)}" y2="${yAxisTop.toFixed(2)}" stroke="${axisStroke}" stroke-width="1.4" marker-end="url(#axis-arrow-${escapeXml(spec.diagram_id)})" />`
    );
    parts.push(
      `<text x="${(xZero + 8).toFixed(2)}" y="${(yAxisTop - 6).toFixed(2)}" fill="${axisTextFill}" font-size="13" font-style="italic" font-family="ui-serif, Georgia, serif">y</text>`
    );
  }
  parts.push('</g>');

  // Shaded Regions (rendered behind strokes)
  parts.push('<g class="geometry-shaded-regions">');
  for (const reg of scene.shadedRegions.values()) {
    if (!reg.visible) continue;
    const fill = reg.style.fill || '#38bdf8';
    const opacity = reg.style.fill_opacity ?? 0.18;
    if (reg.polygon && reg.polygon.length >= 3) {
      const ptsAttr = reg.polygon
        .map((p) => {
          const [sx, sy] = toSvg(p, scene);
          return `${sx.toFixed(2)},${sy.toFixed(2)}`;
        })
        .join(' ');
      parts.push(`<polygon points="${ptsAttr}" fill="${fill}" fill-opacity="${opacity}" stroke="none" />`);
    } else if (reg.sector) {
      const { cx, cy, r, startAngleDeg, endAngleDeg, anticlockwise } = reg.sector;
      const [scx, scy] = toSvg([cx, cy], scene);
      const sr = r * scale;
      const a1 = (startAngleDeg * Math.PI) / 180;
      const a2 = (endAngleDeg * Math.PI) / 180;
      const x1 = scx + sr * Math.cos(a1);
      const y1 = scy - sr * Math.sin(a1);
      const x2 = scx + sr * Math.cos(a2);
      const y2 = scy - sr * Math.sin(a2);
      const sweepDiff = anticlockwise
        ? ((endAngleDeg - startAngleDeg + 360) % 360)
        : ((startAngleDeg - endAngleDeg + 360) % 360);
      const largeArc = sweepDiff > 180 ? 1 : 0;
      const sweepFlag = anticlockwise ? 0 : 1;
      const d = `M ${scx.toFixed(2)} ${scy.toFixed(2)} L ${x1.toFixed(2)} ${y1.toFixed(2)} A ${sr.toFixed(2)} ${sr.toFixed(2)} 0 ${largeArc} ${sweepFlag} ${x2.toFixed(2)} ${y2.toFixed(2)} Z`;
      parts.push(`<path d="${d}" fill="${fill}" fill-opacity="${opacity}" stroke="none" />`);
    }
  }
  parts.push('</g>');

  // Circles
  parts.push('<g class="geometry-circles">');
  for (const c of scene.circles.values()) {
    if (!c.visible) continue;
    const [scx, scy] = toSvg([c.cx, c.cy], scene);
    const sr = c.r * scale;
    const stroke = c.style.stroke || '#38bdf8';
    const sw = c.style.stroke_width ?? 2.2;
    const dash = c.style.stroke_dasharray ? ` stroke-dasharray="${c.style.stroke_dasharray}"` : '';
    const fill = c.style.fill && c.style.fill !== 'none' ? c.style.fill : 'none';
    const fillOpacity = c.style.fill_opacity ?? 0.12;
    parts.push(
      `<circle cx="${scx.toFixed(2)}" cy="${scy.toFixed(2)}" r="${sr.toFixed(2)}" stroke="${stroke}" stroke-width="${sw}"${dash} fill="${fill}"${
        fill !== 'none' ? ` fill-opacity="${fillOpacity}"` : ''
      } />`
    );
    if (c.label) {
      const lx = scx + sr * Math.cos(Math.PI / 4) + 8;
      const ly = scy - sr * Math.sin(Math.PI / 4) - 8;
      parts.push(
        `<text x="${lx.toFixed(2)}" y="${ly.toFixed(2)}" fill="${c.style.label_color || stroke}" font-size="13" font-weight="600" font-family="ui-sans-serif, system-ui, sans-serif">${escapeXml(c.label)}</text>`
      );
    }
  }
  parts.push('</g>');

  // Arcs
  parts.push('<g class="geometry-arcs">');
  for (const arc of scene.arcs.values()) {
    if (!arc.visible) continue;
    const [scx, scy] = toSvg([arc.cx, arc.cy], scene);
    const sr = arc.r * scale;
    const a1 = (arc.startAngleDeg * Math.PI) / 180;
    const a2 = (arc.endAngleDeg * Math.PI) / 180;
    const x1 = scx + sr * Math.cos(a1);
    const y1 = scy - sr * Math.sin(a1);
    const x2 = scx + sr * Math.cos(a2);
    const y2 = scy - sr * Math.sin(a2);
    const sweepDiff = arc.anticlockwise
      ? ((arc.endAngleDeg - arc.startAngleDeg + 360) % 360)
      : ((arc.startAngleDeg - arc.endAngleDeg + 360) % 360);
    const largeArc = sweepDiff > 180 ? 1 : 0;
    const sweepFlag = arc.anticlockwise ? 0 : 1;
    const stroke = arc.style.stroke || '#f59e0b';
    const sw = arc.style.stroke_width ?? 2.5;
    parts.push(
      `<path d="M ${x1.toFixed(2)} ${y1.toFixed(2)} A ${sr.toFixed(2)} ${sr.toFixed(2)} 0 ${largeArc} ${sweepFlag} ${x2.toFixed(2)} ${y2.toFixed(2)}" fill="none" stroke="${stroke}" stroke-width="${sw}" />`
    );
  }
  parts.push('</g>');

  // Calculus / Function Curves
  parts.push('<g class="geometry-curves">');
  for (const curve of scene.curves.values()) {
    if (!curve.visible || curve.branches.length === 0) continue;
    const stroke = curve.style.stroke || '#38bdf8';
    const sw = curve.style.stroke_width ?? 2.4;
    const dash = curve.style.stroke_dasharray ? ` stroke-dasharray="${curve.style.stroke_dasharray}"` : '';

    for (const branch of curve.branches) {
      if (branch.length < 2) continue;
      const d = branch
        .map((pt, idx) => {
          const [sx, sy] = toSvg(pt, scene);
          return `${idx === 0 ? 'M' : 'L'} ${sx.toFixed(2)} ${sy.toFixed(2)}`;
        })
        .join(' ');
      parts.push(`<path d="${d}" fill="none" stroke="${stroke}" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round"${dash} />`);
    }

    if (curve.label) {
      const lastBranch = curve.branches[curve.branches.length - 1];
      const anchorPt = lastBranch[Math.floor(lastBranch.length * 0.85)] || lastBranch[lastBranch.length - 1];
      if (anchorPt) {
        const [lxRaw, lyRaw] = toSvg(anchorPt, scene);
        const lx = Math.max(24, Math.min(W - 60, lxRaw + 8));
        const ly = Math.max(20, Math.min(H - 14, lyRaw - 10));
        parts.push(
          `<text x="${lx.toFixed(2)}" y="${ly.toFixed(2)}" fill="${curve.style.label_color || stroke}" font-size="12" font-weight="600" paint-order="stroke" stroke="${bgFill}" stroke-width="3" stroke-linejoin="round" font-family="ui-sans-serif, system-ui, sans-serif">${escapeXml(curve.label)}</text>`
        );
      }
    }
  }
  parts.push('</g>');

  // Infinite / Clipped Lines (lines, tangents, secants)
  parts.push('<g class="geometry-lines">');
  for (const ln of scene.lines.values()) {
    if (!ln.visible || !ln.clippedSegment) continue;
    const [p1, p2] = ln.clippedSegment;
    const [x1, y1] = toSvg(p1, scene);
    const [x2, y2] = toSvg(p2, scene);
    const stroke = ln.style.stroke || '#a78bfa';
    const sw = ln.style.stroke_width ?? 2;
    const dash = ln.style.stroke_dasharray ? ` stroke-dasharray="${ln.style.stroke_dasharray}"` : '';
    parts.push(
      `<line x1="${x1.toFixed(2)}" y1="${y1.toFixed(2)}" x2="${x2.toFixed(2)}" y2="${y2.toFixed(2)}" stroke="${stroke}" stroke-width="${sw}"${dash} />`
    );
    if (ln.label) {
      const lx = x1 * 0.2 + x2 * 0.8;
      const ly = y1 * 0.2 + y2 * 0.8 - 10;
      parts.push(
        `<text x="${lx.toFixed(2)}" y="${ly.toFixed(2)}" fill="${ln.style.label_color || stroke}" font-size="12" font-weight="600" text-anchor="middle" font-family="ui-sans-serif, system-ui, sans-serif">${escapeXml(ln.label)}</text>`
      );
    }
  }
  parts.push('</g>');

  // Line Segments & Chords
  parts.push('<g class="geometry-segments">');
  for (const seg of scene.segments.values()) {
    if (!seg.visible) continue;
    const [x1, y1] = toSvg(seg.from, scene);
    const [x2, y2] = toSvg(seg.to, scene);
    const stroke = seg.style.stroke || defaultStroke;
    const sw = seg.style.stroke_width ?? 2;
    const dash = seg.style.stroke_dasharray ? ` stroke-dasharray="${seg.style.stroke_dasharray}"` : '';
    parts.push(
      `<line x1="${x1.toFixed(2)}" y1="${y1.toFixed(2)}" x2="${x2.toFixed(2)}" y2="${y2.toFixed(2)}" stroke="${stroke}" stroke-width="${sw}"${dash} />`
    );
    if (seg.label || seg.show_length) {
      const mx = (x1 + x2) / 2;
      const my = (y1 + y2) / 2 - 8;
      const text = seg.show_length
        ? `${seg.label ? `${seg.label} = ` : ''}${Number(seg.length.toFixed(2))}`
        : seg.label || '';
      if (text) {
        parts.push(
          `<text x="${mx.toFixed(2)}" y="${my.toFixed(2)}" fill="${seg.style.label_color || defaultLabelFill}" font-size="12" font-weight="600" text-anchor="middle" font-family="ui-sans-serif, system-ui, sans-serif">${escapeXml(text)}</text>`
        );
      }
    }
  }
  parts.push('</g>');

  // Angles & Right-Angle Markers
  parts.push('<g class="geometry-angles">');
  for (const ang of scene.angles.values()) {
    if (!ang.visible) continue;
    const [vx, vy] = toSvg(ang.vertex, scene);
    const [ax, ay] = toSvg(ang.pointA, scene);
    const [bx, by] = toSvg(ang.pointB, scene);
    const ua = Math.hypot(ax - vx, ay - vy);
    const ub = Math.hypot(bx - vx, by - vy);
    if (ua < 1e-3 || ub < 1e-3) continue;
    const ux = (ax - vx) / ua;
    const uy = (ay - vy) / ua;
    const wx = (bx - vx) / ub;
    const wy = (by - vy) / ub;
    const rPx = Math.max(12, Math.min(28, ang.radius * scale));
    const stroke = ang.style.stroke || '#38bdf8';
    const sw = ang.style.stroke_width ?? 1.5;

    if (ang.rightAngle) {
      const p1x = vx + ux * rPx;
      const p1y = vy + uy * rPx;
      const p2x = vx + (ux + wx) * rPx;
      const p2y = vy + (uy + wy) * rPx;
      const p3x = vx + wx * rPx;
      const p3y = vy + wy * rPx;
      parts.push(
        `<polyline points="${p1x.toFixed(2)},${p1y.toFixed(2)} ${p2x.toFixed(2)},${p2y.toFixed(2)} ${p3x.toFixed(2)},${p3y.toFixed(2)}" fill="none" stroke="${stroke}" stroke-width="${sw}" />`
      );
    } else {
      const p1x = vx + ux * rPx;
      const p1y = vy + uy * rPx;
      const p2x = vx + wx * rPx;
      const p2y = vy + wy * rPx;
      const cross = ux * wy - uy * wx;
      const sweepFlag = cross >= 0 ? 1 : 0;
      parts.push(
        `<path d="M ${p1x.toFixed(2)} ${p1y.toFixed(2)} A ${rPx.toFixed(2)} ${rPx.toFixed(2)} 0 0 ${sweepFlag} ${p2x.toFixed(2)} ${p2y.toFixed(2)}" fill="none" stroke="${stroke}" stroke-width="${sw}" />`
      );
    }
    if (ang.label) {
      const mx = (ux + wx);
      const my = (uy + wy);
      const mn = Math.hypot(mx, my) || 1;
      const lx = vx + (mx / mn) * (rPx + 14);
      const ly = vy + (my / mn) * (rPx + 14);
      parts.push(
        `<text x="${lx.toFixed(2)}" y="${ly.toFixed(2)}" fill="${ang.style.label_color || stroke}" font-size="11" font-weight="600" text-anchor="middle" font-family="ui-sans-serif, system-ui, sans-serif">${escapeXml(ang.label)}</text>`
      );
    }
  }
  parts.push('</g>');

  // Points & Labels (rendered on top)
  parts.push('<g class="geometry-points">');
  for (const pt of scene.points.values()) {
    if (!pt.visible) continue;
    const [sx, sy] = toSvg([pt.x, pt.y], scene);
    const r = pt.style.marker_radius ?? 4.5;
    const fill = pt.style.fill || defaultPointFill;
    const stroke = pt.style.stroke || bgFill;
    parts.push(
      `<circle cx="${sx.toFixed(2)}" cy="${sy.toFixed(2)}" r="${r}" fill="${fill}" stroke="${stroke}" stroke-width="1.5" />`
    );
    if (pt.label) {
      const [dx, dy, anchor] = labelOffset(pt.label_position);
      const lx = Math.max(14, Math.min(W - 14, sx + dx));
      const ly = Math.max(16, Math.min(H - 10, sy + dy));
      parts.push(
        `<text x="${lx.toFixed(2)}" y="${ly.toFixed(2)}" fill="${pt.style.label_color || defaultLabelFill}" font-size="13" font-weight="700" text-anchor="${anchor}" paint-order="stroke" stroke="${bgFill}" stroke-width="3" stroke-linejoin="round" font-family="ui-sans-serif, system-ui, sans-serif">${escapeXml(pt.label)}</text>`
      );
    }
  }
  parts.push('</g>');

  parts.push('</svg>');
  return parts.join('\n');
}
