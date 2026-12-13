import {
  classifyGeneralConic,
  sampleEllipse,
  sampleHyperbola,
  sampleParabola,
} from './conics';
import {
  evaluateMathAst,
  numericalDerivative,
  numericalSecondDerivative,
  parseMathExpression,
  type MathAstNode,
} from './expr-parser';
import {
  GEOMETRY_EPS,
  angleBetweenPointsDeg,
  approxEqual,
  clipLineToBox,
  distance,
  dot,
  formatCircleEquation,
  intersectCircleCircle,
  intersectCircleLine,
  intersectLineLine,
  midpoint,
  parseLineSpec,
  pointToLineDistance,
  projectPointOntoLine,
  tangentLineAtCirclePoint,
  tangentsFromExternalPoint,
} from './math';
import type {
  CanonicalLine,
  GeometryDiagramSpec,
  Point2D,
  ResolvedAngle,
  ResolvedArc,
  ResolvedCircle,
  ResolvedCurvePath,
  ResolvedGeometryScene,
  ResolvedLine,
  ResolvedPoint,
  ResolvedSegment,
  ResolvedShadedRegion,
  ValidationIssue,
} from './types';

function isValidPoint(p: unknown): p is Point2D {
  return (
    Array.isArray(p) &&
    p.length === 2 &&
    typeof p[0] === 'number' &&
    typeof p[1] === 'number' &&
    Number.isFinite(p[0]) &&
    Number.isFinite(p[1])
  );
}

export function resolveGeometryDiagram(spec: GeometryDiagramSpec): ResolvedGeometryScene {
  const issues: ValidationIssue[] = [];
  const diagramId = spec?.diagram_id || 'UNKNOWN_DIAGRAM';

  const circles = new Map<string, ResolvedCircle>();
  const points = new Map<string, ResolvedPoint>();
  const lines = new Map<string, ResolvedLine>();
  const segments = new Map<string, ResolvedSegment>();
  const arcs = new Map<string, ResolvedArc>();
  const angles = new Map<string, ResolvedAngle>();
  const shadedRegions = new Map<string, ResolvedShadedRegion>();
  const curves = new Map<string, ResolvedCurvePath>();
  const functionAsts = new Map<string, MathAstNode>();
  const intersections = new Map<string, Point2D[]>();

  const cs = spec.coordinate_system;
  const canvasWidth = spec.canvas?.width || 600;
  const canvasHeight = spec.canvas?.height || 600;
  const padding = spec.canvas?.padding ?? 48;

  const xSpan = Math.max(1e-3, cs.x_max - cs.x_min);
  const ySpan = Math.max(1e-3, cs.y_max - cs.y_min);
  const availW = Math.max(40, canvasWidth - 2 * padding);
  const availH = Math.max(40, canvasHeight - 2 * padding);

  // Equal axis scaling guarantees circles remain true circles; function graphs may set equal_axis_scale: false
  const rawScaleX = availW / xSpan;
  const rawScaleY = availH / ySpan;
  const equalScale = cs.equal_axis_scale !== false;
  const scale = Math.min(rawScaleX, rawScaleY);
  const scaleX = equalScale ? scale : rawScaleX;
  const scaleY = equalScale ? scale : rawScaleY;

  const usedW = xSpan * scaleX;
  const usedH = ySpan * scaleY;
  const offsetX = (canvasWidth - usedW) / 2;
  const offsetY = (canvasHeight - usedH) / 2;

  const originSvgX = offsetX + (0 - cs.x_min) * scaleX;
  const originSvgY = offsetY + (cs.y_max - 0) * scaleY;

  const addIssue = (level: 'error' | 'warning', code: string, message: string, object_id?: string) => {
    issues.push({ level, diagram_id: diagramId, object_id, code, message });
  };

  if (!spec.objects || !Array.isArray(spec.objects)) {
    addIssue('error', 'INVALID_OBJECTS', 'Diagram objects must be an array.');
  }
  if (cs.x_max <= cs.x_min || cs.y_max <= cs.y_min) {
    addIssue('error', 'INVALID_BOUNDS', 'Coordinate system x_max > x_min and y_max > y_min required.');
  }

  const resolvePointRef = (ref: Point2D | string | undefined): Point2D | null => {
    if (!ref) return null;
    if (isValidPoint(ref)) return ref;
    if (typeof ref === 'string') {
      const pt = points.get(ref);
      if (pt) return [pt.x, pt.y];
    }
    return null;
  };

  const resolveLineOrSegmentAsCanonical = (id: string): CanonicalLine | null => {
    const ln = lines.get(id);
    if (ln) return ln.line;
    const seg = segments.get(id);
    if (seg) {
      const dx = seg.to[0] - seg.from[0];
      const dy = seg.to[1] - seg.from[1];
      if (Math.hypot(dx, dy) < GEOMETRY_EPS) return null;
      return {
        A: dy,
        B: -dx,
        C: seg.to[0] * seg.from[1] - seg.from[0] * seg.to[1],
      };
    }
    return null;
  };

  // Multi-pass resolution so points/intersections/derived objects resolve cleanly
  const seenIds = new Set<string>();
  for (const obj of spec.objects || []) {
    if (!obj.id) {
      addIssue('error', 'MISSING_OBJECT_ID', 'Every geometry object must have a non-empty id.');
      continue;
    }
    if (seenIds.has(obj.id)) {
      addIssue('error', 'DUPLICATE_OBJECT_ID', `Duplicate object id "${obj.id}".`, obj.id);
    }
    seenIds.add(obj.id);
  }

  // Pass 1: Direct Points & Circles
  for (const obj of spec.objects || []) {
    if (obj.type === 'point' && 'coordinates' in obj.geometry) {
      if (!isValidPoint(obj.geometry.coordinates)) {
        addIssue('error', 'INVALID_COORDINATES', `Point "${obj.id}" has invalid coordinates.`, obj.id);
        continue;
      }
      points.set(obj.id, {
        id: obj.id,
        x: obj.geometry.coordinates[0],
        y: obj.geometry.coordinates[1],
        style: obj.style || {},
        label: obj.label,
        label_position: obj.label_position || 'auto',
        visible: obj.visible !== false,
      });
    }
  }

  for (const obj of spec.objects || []) {
    if (obj.type !== 'circle') continue;
    let cx = 0;
    let cy = 0;
    let r = 0;

    if (obj.geometry.general) {
      const { g, f, c } = obj.geometry.general;
      const rSq = g * g + f * f - c;
      if (rSq <= 0) {
        addIssue(
          'error',
          'NON_REAL_CIRCLE',
          `Circle "${obj.id}" from general equation has non-positive r^2 = ${rSq.toFixed(4)}.`,
          obj.id
        );
        continue;
      }
      cx = -g;
      cy = -f;
      r = Math.sqrt(rSq);
    } else {
      const centerPt = resolvePointRef(obj.geometry.center);
      if (!centerPt) {
        addIssue('error', 'INVALID_CIRCLE_CENTER', `Circle "${obj.id}" has invalid or missing center.`, obj.id);
        continue;
      }
      if (typeof obj.geometry.radius !== 'number' || !Number.isFinite(obj.geometry.radius) || obj.geometry.radius <= 0) {
        addIssue('error', 'INVALID_RADIUS', `Circle "${obj.id}" must have a positive radius.`, obj.id);
        continue;
      }
      cx = centerPt[0];
      cy = centerPt[1];
      r = obj.geometry.radius;
    }

    circles.set(obj.id, {
      id: obj.id,
      cx,
      cy,
      r,
      equation: formatCircleEquation(cx, cy, r),
      circumference: 2 * Math.PI * r,
      style: obj.style || {},
      label: obj.label,
      label_position: obj.label_position || 'top-right',
      visible: obj.visible !== false,
    });
  }

  // Pass 2: Lines, Segments, Chords, Tangents, Secants
  for (const obj of spec.objects || []) {
    if (obj.type === 'line') {
      const line = parseLineSpec(obj.geometry, resolvePointRef);
      if (!line) {
        addIssue('error', 'INVALID_LINE', `Line "${obj.id}" could not be parsed into Ax + By + C = 0.`, obj.id);
        continue;
      }
      lines.set(obj.id, {
        id: obj.id,
        line,
        clippedSegment: clipLineToBox(line, cs.x_min, cs.x_max, cs.y_min, cs.y_max),
        style: obj.style || {},
        label: obj.label,
        label_position: obj.label_position || 'auto',
        visible: obj.visible !== false,
      });
    } else if (obj.type === 'segment') {
      const p1 = resolvePointRef(obj.geometry.from);
      const p2 = resolvePointRef(obj.geometry.to);
      if (!p1 || !p2) {
        // Defer in case endpoints reference intersection-derived points
        continue;
      }
      segments.set(obj.id, {
        id: obj.id,
        from: p1,
        to: p2,
        length: distance(p1, p2),
        midpoint: midpoint(p1, p2),
        style: obj.style || {},
        label: obj.label,
        show_length: obj.show_length === true,
        show_endpoint_markers: obj.show_endpoint_markers === true,
        visible: obj.visible !== false,
      });
    } else if (obj.type === 'chord') {
      const circle = circles.get(obj.geometry.circle_id);
      if (!circle) {
        addIssue('error', 'MISSING_CIRCLE_REF', `Chord "${obj.id}" references unknown circle "${obj.geometry.circle_id}".`, obj.id);
        continue;
      }
      const p1 = resolvePointRef(obj.geometry.from);
      const p2 = resolvePointRef(obj.geometry.to);
      if (!p1 || !p2) {
        addIssue('error', 'INVALID_CHORD_ENDPOINTS', `Chord "${obj.id}" has invalid endpoints.`, obj.id);
        continue;
      }
      const d1 = distance(p1, [circle.cx, circle.cy]);
      const d2 = distance(p2, [circle.cx, circle.cy]);
      if (Math.abs(d1 - circle.r) > 1e-2 || Math.abs(d2 - circle.r) > 1e-2) {
        addIssue(
          'error',
          'CHORD_NOT_ON_CIRCLE',
          `Chord "${obj.id}" endpoints do not lie on circle "${circle.id}" (r=${circle.r}, d1=${d1.toFixed(4)}, d2=${d2.toFixed(4)}).`,
          obj.id
        );
      }
      const mid = midpoint(p1, p2);
      segments.set(obj.id, {
        id: obj.id,
        from: p1,
        to: p2,
        length: distance(p1, p2),
        midpoint: mid,
        style: obj.style || {},
        label: obj.label,
        show_length: false,
        show_endpoint_markers: true,
        visible: obj.visible !== false,
      });

      if (obj.show_midpoint) {
        points.set(`${obj.id}_midpoint`, {
          id: `${obj.id}_midpoint`,
          x: mid[0],
          y: mid[1],
          style: { marker_radius: 3.5, fill: '#f59e0b' },
          label: 'M',
          label_position: 'bottom-right',
          visible: true,
        });
      }
      if (obj.show_perpendicular_from_center) {
        segments.set(`${obj.id}_perp`, {
          id: `${obj.id}_perp`,
          from: [circle.cx, circle.cy],
          to: mid,
          length: distance([circle.cx, circle.cy], mid),
          midpoint: midpoint([circle.cx, circle.cy], mid),
          style: { stroke: '#94a3b8', stroke_width: 1.5, stroke_dasharray: '4 4' },
          show_length: false,
          show_endpoint_markers: false,
          visible: true,
        });
        angles.set(`${obj.id}_perp_angle`, {
          id: `${obj.id}_perp_angle`,
          vertex: mid,
          pointA: [circle.cx, circle.cy],
          pointB: p2,
          radius: Math.min(0.45, circle.r * 0.15),
          angleDeg: 90,
          rightAngle: true,
          style: { stroke: '#94a3b8', stroke_width: 1.5 },
          visible: true,
        });
      }
    } else if (obj.type === 'tangent') {
      const circle = circles.get(obj.geometry.circle_id);
      if (!circle) {
        addIssue('error', 'MISSING_CIRCLE_REF', `Tangent "${obj.id}" references unknown circle "${obj.geometry.circle_id}".`, obj.id);
        continue;
      }
      if (obj.geometry.at_point) {
        const pt = resolvePointRef(obj.geometry.at_point);
        if (!pt) {
          addIssue('error', 'INVALID_TANGENT_POINT', `Tangent "${obj.id}" has invalid at_point.`, obj.id);
          continue;
        }
        const tLine = tangentLineAtCirclePoint(circle.cx, circle.cy, circle.r, pt);
        if (!tLine) {
          addIssue(
            'error',
            'POINT_NOT_ON_CIRCLE',
            `Tangent "${obj.id}" point (${pt[0]}, ${pt[1]}) does not lie on circle "${circle.id}".`,
            obj.id
          );
          continue;
        }
        lines.set(obj.id, {
          id: obj.id,
          line: tLine,
          clippedSegment: clipLineToBox(tLine, cs.x_min, cs.x_max, cs.y_min, cs.y_max),
          style: obj.style || {},
          label: obj.label,
          label_position: 'auto',
          visible: obj.visible !== false,
        });
        if (obj.show_right_angle) {
          const dir: Point2D = [-(pt[1] - circle.cy), pt[0] - circle.cx];
          const ptOnTan: Point2D = [pt[0] + dir[0], pt[1] + dir[1]];
          angles.set(`${obj.id}_right_angle`, {
            id: `${obj.id}_right_angle`,
            vertex: pt,
            pointA: [circle.cx, circle.cy],
            pointB: ptOnTan,
            radius: Math.min(0.45, circle.r * 0.15),
            angleDeg: 90,
            rightAngle: true,
            style: { stroke: '#38bdf8', stroke_width: 1.5 },
            visible: true,
          });
        }
      } else if (obj.geometry.from_external_point) {
        const ext = resolvePointRef(obj.geometry.from_external_point);
        if (!ext) {
          addIssue('error', 'INVALID_EXTERNAL_POINT', `Tangent "${obj.id}" has invalid external point.`, obj.id);
          continue;
        }
        const pairs = tangentsFromExternalPoint(circle.cx, circle.cy, circle.r, ext);
        if (pairs.length === 0) {
          addIssue('error', 'POINT_INSIDE_CIRCLE', `External point for tangent "${obj.id}" is not outside circle "${circle.id}".`, obj.id);
          continue;
        }
        const branch = obj.geometry.branch ?? 'both';
        const selected = branch === 'both' ? pairs : [pairs[branch]].filter(Boolean);
        selected.forEach((pair, idx) => {
          const lineId = branch === 'both' ? `${obj.id}_${idx}` : obj.id;
          lines.set(lineId, {
            id: lineId,
            line: pair.line,
            clippedSegment: clipLineToBox(pair.line, cs.x_min, cs.x_max, cs.y_min, cs.y_max),
            style: obj.style || {},
            label: idx === 0 ? obj.label : undefined,
            label_position: 'auto',
            visible: obj.visible !== false,
          });
          points.set(`${lineId}_contact`, {
            id: `${lineId}_contact`,
            x: pair.contactPoint[0],
            y: pair.contactPoint[1],
            style: { marker_radius: 4, fill: '#22d3ee' },
            label_position: 'auto',
            visible: true,
          });
        });
      }
    } else if (obj.type === 'secant') {
      const circle = circles.get(obj.geometry.circle_id);
      if (!circle) {
        addIssue('error', 'MISSING_CIRCLE_REF', `Secant "${obj.id}" references unknown circle "${obj.geometry.circle_id}".`, obj.id);
        continue;
      }
      const line = parseLineSpec(obj.geometry.line, resolvePointRef);
      if (!line) {
        addIssue('error', 'INVALID_SECANT_LINE', `Secant "${obj.id}" has invalid line definition.`, obj.id);
        continue;
      }
      const hits = intersectCircleLine(circle.cx, circle.cy, circle.r, line);
      if (hits.length < 2) {
        addIssue('error', 'NOT_A_SECANT', `Secant "${obj.id}" does not intersect circle "${circle.id}" at two distinct points.`, obj.id);
      }
      lines.set(obj.id, {
        id: obj.id,
        line,
        clippedSegment: clipLineToBox(line, cs.x_min, cs.x_max, cs.y_min, cs.y_max),
        style: obj.style || {},
        label: obj.label,
        label_position: 'auto',
        visible: obj.visible !== false,
      });
      intersections.set(obj.id, hits);
      hits.forEach((pt, idx) => {
        const lbl = obj.intersection_labels?.[idx];
        const ptId = `${obj.id}_p${idx + 1}`;
        points.set(ptId, {
          id: ptId,
          x: pt[0],
          y: pt[1],
          style: { marker_radius: 4.5, fill: '#38bdf8' },
          label: lbl,
          label_position: idx === 0 ? 'top-left' : 'top-right',
          visible: true,
        });
      });
    }
  }

  // Pass 3: Intersections & Intersection-derived Points
  for (const obj of spec.objects || []) {
    if (obj.type !== 'intersection') continue;
    const { object_1, object_2 } = obj.geometry;
    let hits: Point2D[] = [];

    const c1 = circles.get(object_1);
    const c2 = circles.get(object_2);
    const l1 = resolveLineOrSegmentAsCanonical(object_1);
    const l2 = resolveLineOrSegmentAsCanonical(object_2);

    if (c1 && c2) {
      hits = intersectCircleCircle(c1, c2);
    } else if (c1 && l2) {
      hits = intersectCircleLine(c1.cx, c1.cy, c1.r, l2);
    } else if (l1 && c2) {
      hits = intersectCircleLine(c2.cx, c2.cy, c2.r, l1);
    } else if (l1 && l2) {
      hits = intersectLineLine(l1, l2);
    } else {
      addIssue(
        'error',
        'INVALID_INTERSECTION_REF',
        `Intersection "${obj.id}" references missing or unsupported objects ("${object_1}", "${object_2}").`,
        obj.id
      );
      continue;
    }

    if (hits.length === 0) {
      addIssue(
        'warning',
        'NO_REAL_INTERSECTION',
        `Intersection "${obj.id}" between "${object_1}" and "${object_2}" yielded 0 real points.`,
        obj.id
      );
    }

    intersections.set(obj.id, hits);
    if (obj.visible !== false) {
      hits.forEach((pt, idx) => {
        const lbl = obj.labels?.[idx];
        const ptId = `${obj.id}_${idx}`;
        points.set(ptId, {
          id: ptId,
          x: pt[0],
          y: pt[1],
          style: obj.style || { marker_radius: 4.5, fill: '#f43f5e' },
          label: lbl,
          label_position: idx === 0 ? 'top-right' : 'bottom-right',
          visible: true,
        });
      });
    }
  }

  for (const obj of spec.objects || []) {
    if (obj.type === 'point' && 'from_intersection' in obj.geometry) {
      const hits = intersections.get(obj.geometry.from_intersection);
      const idx = obj.geometry.index ?? 0;
      if (!hits || !hits[idx]) {
        addIssue(
          'error',
          'MISSING_INTERSECTION_POINT',
          `Point "${obj.id}" references intersection "${obj.geometry.from_intersection}"[${idx}], which does not exist.`,
          obj.id
        );
        continue;
      }
      points.set(obj.id, {
        id: obj.id,
        x: hits[idx][0],
        y: hits[idx][1],
        style: obj.style || {},
        label: obj.label,
        label_position: obj.label_position || 'auto',
        visible: obj.visible !== false,
      });
    }
  }

  // Pass 3b: Deferred Segments (e.g., segments referencing intersection-derived points)
  for (const obj of spec.objects || []) {
    if (obj.type !== 'segment' || segments.has(obj.id)) continue;
    const p1 = resolvePointRef(obj.geometry.from);
    const p2 = resolvePointRef(obj.geometry.to);
    if (!p1 || !p2) {
      addIssue('error', 'INVALID_SEGMENT', `Segment "${obj.id}" has invalid endpoint reference.`, obj.id);
      continue;
    }
    segments.set(obj.id, {
      id: obj.id,
      from: p1,
      to: p2,
      length: distance(p1, p2),
      midpoint: midpoint(p1, p2),
      style: obj.style || {},
      label: obj.label,
      show_length: obj.show_length === true,
      show_endpoint_markers: obj.show_endpoint_markers === true,
      visible: obj.visible !== false,
    });
  }

  // Pass 4: Arcs, Angles, Shaded Regions
  for (const obj of spec.objects || []) {
    if (obj.type === 'arc') {
      const circle = circles.get(obj.geometry.circle_id);
      if (!circle) {
        addIssue('error', 'MISSING_CIRCLE_REF', `Arc "${obj.id}" references unknown circle "${obj.geometry.circle_id}".`, obj.id);
        continue;
      }
      arcs.set(obj.id, {
        id: obj.id,
        cx: circle.cx,
        cy: circle.cy,
        r: circle.r,
        startAngleDeg: obj.geometry.start_angle_deg,
        endAngleDeg: obj.geometry.end_angle_deg,
        anticlockwise: obj.geometry.anticlockwise !== false,
        style: obj.style || {},
        label: obj.label,
        visible: obj.visible !== false,
      });
    } else if (obj.type === 'angle') {
      const v = resolvePointRef(obj.geometry.vertex);
      const a = resolvePointRef(obj.geometry.point_a);
      const b = resolvePointRef(obj.geometry.point_b);
      if (!v || !a || !b) {
        addIssue('error', 'INVALID_ANGLE_POINTS', `Angle "${obj.id}" has invalid point references.`, obj.id);
        continue;
      }
      const deg = angleBetweenPointsDeg(v, a, b);
      angles.set(obj.id, {
        id: obj.id,
        vertex: v,
        pointA: a,
        pointB: b,
        radius: obj.geometry.radius ?? 0.5,
        angleDeg: deg,
        rightAngle: obj.right_angle === true || approxEqual(deg, 90, 1e-2),
        style: obj.style || {},
        label: obj.label ?? (obj.show_degree_label ? `${Number(deg.toFixed(1))}°` : undefined),
        visible: obj.visible !== false,
      });
    } else if (obj.type === 'shaded_region') {
      if (obj.geometry.polygon) {
        const polyPts = obj.geometry.polygon
          .map((ref) => resolvePointRef(ref))
          .filter((p): p is Point2D => p !== null);
        if (polyPts.length < 3) {
          addIssue('error', 'INVALID_POLYGON', `Shaded region "${obj.id}" requires at least 3 valid vertices.`, obj.id);
          continue;
        }
        shadedRegions.set(obj.id, {
          id: obj.id,
          polygon: polyPts,
          style: obj.style || {},
          label: obj.label,
          visible: obj.visible !== false,
        });
      } else if (obj.geometry.circle_sector) {
        const sec = obj.geometry.circle_sector;
        const circle = circles.get(sec.circle_id);
        if (!circle) {
          addIssue('error', 'MISSING_CIRCLE_REF', `Shaded sector "${obj.id}" references unknown circle "${sec.circle_id}".`, obj.id);
          continue;
        }
        shadedRegions.set(obj.id, {
          id: obj.id,
          sector: {
            cx: circle.cx,
            cy: circle.cy,
            r: circle.r,
            startAngleDeg: sec.start_angle_deg,
            endAngleDeg: sec.end_angle_deg,
            anticlockwise: sec.anticlockwise !== false,
          },
          style: obj.style || {},
          label: obj.label,
          visible: obj.visible !== false,
        });
      }
    }
  }

  // Pass 4b: Calculus / Function Graph Objects
  const sampleExplicitCurve = (
    ast: MathAstNode,
    xStart: number,
    xEnd: number,
    samples: number
  ): Point2D[][] => {
    const branches: Point2D[][] = [];
    let current: Point2D[] = [];
    const step = (xEnd - xStart) / samples;
    let prevY: number | null = null;
    const jumpLimit = ySpan * 1.5;

    for (let i = 0; i <= samples; i++) {
      const x = xStart + i * step;
      const y = evaluateMathAst(ast, { x });
      if (!Number.isFinite(y) || y < cs.y_min - ySpan * 0.5 || y > cs.y_max + ySpan * 0.5) {
        if (current.length >= 2) branches.push(current);
        current = [];
        prevY = null;
        continue;
      }
      if (prevY !== null && Math.abs(y - prevY) > jumpLimit) {
        if (current.length >= 2) branches.push(current);
        current = [];
      }
      current.push([x, y]);
      prevY = y;
    }
    if (current.length >= 2) branches.push(current);
    return branches;
  };

  for (const obj of spec.objects || []) {
    if (obj.type !== 'function_graph') continue;
    const samples = obj.samples ?? 240;
    const [dMin, dMax] = obj.domain ?? [cs.x_min, cs.x_max];

    if (obj.parametric) {
      try {
        const xAst = parseMathExpression(obj.parametric.x);
        const yAst = parseMathExpression(obj.parametric.y);
        const [tMin, tMax] = obj.parametric.t_domain;
        const pts: Point2D[] = [];
        for (let i = 0; i <= samples; i++) {
          const t = tMin + ((tMax - tMin) * i) / samples;
          const x = evaluateMathAst(xAst, { t });
          const y = evaluateMathAst(yAst, { t });
          if (Number.isFinite(x) && Number.isFinite(y)) pts.push([x, y]);
        }
        curves.set(obj.id, {
          id: obj.id,
          branches: pts.length >= 2 ? [pts] : [],
          style: obj.style || {},
          label: obj.label,
          visible: obj.visible !== false,
        });
      } catch (e) {
        addIssue('error', 'INVALID_FUNCTION_EXPR', `Parametric curve "${obj.id}": ${(e as Error).message}`, obj.id);
      }
    } else if (obj.pieces && obj.pieces.length > 0) {
      const allBranches: Point2D[][] = [];
      for (const piece of obj.pieces) {
        try {
          const ast = parseMathExpression(piece.expression);
          allBranches.push(...sampleExplicitCurve(ast, piece.domain[0], piece.domain[1], Math.max(40, Math.floor(samples / obj.pieces.length))));
        } catch (e) {
          addIssue('error', 'INVALID_FUNCTION_EXPR', `Piecewise "${obj.id}": ${(e as Error).message}`, obj.id);
        }
      }
      curves.set(obj.id, {
        id: obj.id,
        branches: allBranches,
        style: obj.style || {},
        label: obj.label,
        visible: obj.visible !== false,
      });
    } else if (obj.function) {
      try {
        const ast = parseMathExpression(obj.function);
        functionAsts.set(obj.id, ast);
        curves.set(obj.id, {
          id: obj.id,
          branches: sampleExplicitCurve(ast, dMin, dMax, samples),
          style: obj.style || {},
          label: obj.label,
          visible: obj.visible !== false,
        });
      } catch (e) {
        addIssue('error', 'INVALID_FUNCTION_EXPR', `Function "${obj.id}": ${(e as Error).message}`, obj.id);
      }
    }
  }

  for (const obj of spec.objects || []) {
    if (obj.type === 'curve_tangent') {
      const ast = functionAsts.get(obj.geometry.function_id);
      if (!ast) {
        addIssue('error', 'MISSING_FUNCTION_REF', `Curve tangent "${obj.id}" references unknown function "${obj.geometry.function_id}".`, obj.id);
        continue;
      }
      const x0 = obj.geometry.at_x;
      const y0 = evaluateMathAst(ast, { x: x0 });
      const m = numericalDerivative(ast, 'x', x0);
      if (!Number.isFinite(y0) || !Number.isFinite(m)) {
        addIssue('error', 'INVALID_TANGENT_AT_X', `Curve tangent "${obj.id}" is undefined at x=${x0}.`, obj.id);
        continue;
      }
      const line: CanonicalLine = { A: m, B: -1, C: y0 - m * x0 };
      const [dMin, dMax] = obj.geometry.domain ?? [cs.x_min, cs.x_max];
      lines.set(obj.id, {
        id: obj.id,
        line,
        clippedSegment: clipLineToBox(line, dMin, dMax, cs.y_min, cs.y_max),
        style: obj.style || { stroke: '#34d399', stroke_width: 2 },
        label: obj.label,
        label_position: 'auto',
        visible: obj.visible !== false,
      });
      if (obj.show_contact_point !== false) {
        points.set(`${obj.id}_pt`, {
          id: `${obj.id}_pt`,
          x: x0,
          y: y0,
          style: { fill: '#fbbf24', marker_radius: 4.5 },
          label_position: 'top-left',
          visible: true,
        });
      }
    } else if (obj.type === 'curve_normal') {
      const ast = functionAsts.get(obj.geometry.function_id);
      if (!ast) {
        addIssue('error', 'MISSING_FUNCTION_REF', `Curve normal "${obj.id}" references unknown function "${obj.geometry.function_id}".`, obj.id);
        continue;
      }
      const x0 = obj.geometry.at_x;
      const y0 = evaluateMathAst(ast, { x: x0 });
      const m = numericalDerivative(ast, 'x', x0);
      if (!Number.isFinite(y0) || !Number.isFinite(m)) {
        addIssue('error', 'INVALID_NORMAL_AT_X', `Curve normal "${obj.id}" is undefined at x=${x0}.`, obj.id);
        continue;
      }
      // Handle zero tangent slope -> vertical normal x = x0
      const line: CanonicalLine =
        Math.abs(m) < 1e-6
          ? { A: 1, B: 0, C: -x0 }
          : { A: -1 / m, B: -1, C: y0 + x0 / m };
      const [dMin, dMax] = obj.geometry.domain ?? [cs.x_min, cs.x_max];
      lines.set(obj.id, {
        id: obj.id,
        line,
        clippedSegment: clipLineToBox(line, dMin, dMax, cs.y_min, cs.y_max),
        style: obj.style || { stroke: '#f472b6', stroke_width: 2, stroke_dasharray: '5 4' },
        label: obj.label,
        label_position: 'auto',
        visible: obj.visible !== false,
      });
      if (obj.show_right_angle) {
        const ptT: Point2D = [x0 + 1, y0 + m];
        const ptN: Point2D = Math.abs(m) < 1e-6 ? [x0, y0 + 1] : [x0 + 1, y0 - 1 / m];
        angles.set(`${obj.id}_right`, {
          id: `${obj.id}_right`,
          vertex: [x0, y0],
          pointA: ptT,
          pointB: ptN,
          radius: 0.5,
          angleDeg: 90,
          rightAngle: true,
          style: { stroke: '#94a3b8', stroke_width: 1.4 },
          visible: true,
        });
      }
    } else if (obj.type === 'critical_point') {
      const ast = functionAsts.get(obj.geometry.function_id);
      if (!ast) {
        addIssue('error', 'MISSING_FUNCTION_REF', `Critical point "${obj.id}" references unknown function "${obj.geometry.function_id}".`, obj.id);
        continue;
      }
      const x0 = obj.geometry.at_x;
      const y0 = evaluateMathAst(ast, { x: x0 });
      const dy = numericalDerivative(ast, 'x', x0);
      const d2y = numericalSecondDerivative(ast, 'x', x0);
      if (obj.geometry.kind === 'local_max' && (Math.abs(dy) > 1e-2 || d2y >= 0)) {
        addIssue('error', 'INVALID_LOCAL_MAX', `Critical point "${obj.id}" at x=${x0} is not a local maximum (f'=${dy.toFixed(4)}, f''=${d2y.toFixed(4)}).`, obj.id);
      } else if (obj.geometry.kind === 'local_min' && (Math.abs(dy) > 1e-2 || d2y <= 0)) {
        addIssue('error', 'INVALID_LOCAL_MIN', `Critical point "${obj.id}" at x=${x0} is not a local minimum (f'=${dy.toFixed(4)}, f''=${d2y.toFixed(4)}).`, obj.id);
      }
      const color = obj.geometry.kind === 'local_max' ? '#10b981' : obj.geometry.kind === 'local_min' ? '#f43f5e' : '#fbbf24';
      points.set(obj.id, {
        id: obj.id,
        x: x0,
        y: y0,
        style: obj.style || { fill: color, marker_radius: 5.5 },
        label: obj.label,
        label_position: obj.label_position || (obj.geometry.kind === 'local_max' ? 'top' : 'bottom'),
        visible: obj.visible !== false,
      });
    } else if (obj.type === 'interval_highlight') {
      const ast = functionAsts.get(obj.geometry.function_id);
      if (!ast) {
        addIssue('error', 'MISSING_FUNCTION_REF', `Interval highlight "${obj.id}" references unknown function "${obj.geometry.function_id}".`, obj.id);
        continue;
      }
      const { from_x, to_x, behavior } = obj.geometry;
      const checkPts = 12;
      for (let i = 1; i < checkPts; i++) {
        const xm = from_x + ((to_x - from_x) * i) / checkPts;
        const dy = numericalDerivative(ast, 'x', xm);
        if (behavior === 'increasing' && dy < -1e-2) {
          addIssue('error', 'INTERVAL_NOT_INCREASING', `Interval "${obj.id}" [${from_x}, ${to_x}] is not increasing at x=${xm.toFixed(2)} (f'=${dy.toFixed(3)}).`, obj.id);
          break;
        }
        if (behavior === 'decreasing' && dy > 1e-2) {
          addIssue('error', 'INTERVAL_NOT_DECREASING', `Interval "${obj.id}" [${from_x}, ${to_x}] is not decreasing at x=${xm.toFixed(2)} (f'=${dy.toFixed(3)}).`, obj.id);
          break;
        }
      }
      const defaultColor = behavior === 'increasing' ? '#10b981' : behavior === 'decreasing' ? '#f43f5e' : '#94a3b8';
      curves.set(obj.id, {
        id: obj.id,
        branches: sampleExplicitCurve(ast, from_x, to_x, 80),
        style: { stroke: defaultColor, stroke_width: 4, ...obj.style },
        label: obj.label,
        visible: obj.visible !== false,
      });
    } else if (obj.type === 'area_under_curve') {
      const ast1 = functionAsts.get(obj.geometry.function_id);
      if (!ast1) {
        addIssue('error', 'MISSING_FUNCTION_REF', `Area "${obj.id}" references unknown function "${obj.geometry.function_id}".`, obj.id);
        continue;
      }
      const ast2 = obj.geometry.second_function_id ? functionAsts.get(obj.geometry.second_function_id) : undefined;
      const { from_x, to_x } = obj.geometry;
      const steps = 80;
      const topPts: Point2D[] = [];
      const botPts: Point2D[] = [];
      for (let i = 0; i <= steps; i++) {
        const x = from_x + ((to_x - from_x) * i) / steps;
        const y1 = evaluateMathAst(ast1, { x });
        const y2 = ast2 ? evaluateMathAst(ast2, { x }) : 0;
        if (Number.isFinite(y1) && Number.isFinite(y2)) {
          topPts.push([x, y1]);
          botPts.push([x, y2]);
        }
      }
      const poly = [...topPts, ...botPts.reverse()];
      if (poly.length >= 3) {
        shadedRegions.set(obj.id, {
          id: obj.id,
          polygon: poly,
          style: obj.style || { fill: '#38bdf8', fill_opacity: 0.2 },
          label: obj.label,
          visible: obj.visible !== false,
        });
      }
    } else if (obj.type === 'angle_between_curves') {
      const ast1 = functionAsts.get(obj.geometry.function_1);
      const ast2 = functionAsts.get(obj.geometry.function_2);
      if (!ast1 || !ast2) {
        addIssue('error', 'MISSING_FUNCTION_REF', `Angle between curves "${obj.id}" references missing function.`, obj.id);
        continue;
      }
      const x0 = obj.geometry.at_x;
      const y1 = evaluateMathAst(ast1, { x: x0 });
      const y2 = evaluateMathAst(ast2, { x: x0 });
      if (!Number.isFinite(y1) || !Number.isFinite(y2) || Math.abs(y1 - y2) > 1e-2) {
        addIssue('error', 'CURVES_DO_NOT_INTERSECT', `Curves "${obj.geometry.function_1}" and "${obj.geometry.function_2}" do not intersect at x=${x0} (y1=${y1}, y2=${y2}).`, obj.id);
        continue;
      }
      const m1 = numericalDerivative(ast1, 'x', x0);
      const m2 = numericalDerivative(ast2, 'x', x0);
      const deg = Math.abs(1 + m1 * m2) < 1e-6 ? 90 : (Math.atan(Math.abs((m1 - m2) / (1 + m1 * m2))) * 180) / Math.PI;
      angles.set(obj.id, {
        id: obj.id,
        vertex: [x0, y1],
        pointA: [x0 + 1, y1 + m1],
        pointB: [x0 + 1, y1 + m2],
        radius: obj.geometry.radius ?? 0.6,
        angleDeg: deg,
        rightAngle: approxEqual(deg, 90, 1e-2),
        style: obj.style || { stroke: '#fbbf24', stroke_width: 1.8 },
        label: obj.label ?? `${Number(deg.toFixed(1))}°`,
        visible: obj.visible !== false,
      });
    }
  }

  // Pass 4c: Conic Sections (parabola, ellipse, hyperbola, general_conic, conic_tangent_normal)
  const conicSpecs = new Map<string, (typeof spec.objects)[number]>();
  for (const obj of spec.objects || []) {
    if (obj.type === 'parabola') {
      conicSpecs.set(obj.id, obj);
      const { vertex, a, orientation, rotation_deg = 0 } = obj.geometry;
      if (Math.abs(a) < 1e-6) {
        addIssue('error', 'INVALID_PARABOLA_PARAM', `Parabola "${obj.id}" must have non-zero focal parameter a.`, obj.id);
        continue;
      }
      const res = sampleParabola(vertex, a, orientation, cs.x_min, cs.x_max, cs.y_min, cs.y_max, rotation_deg);
      curves.set(obj.id, {
        id: obj.id,
        branches: res.branches,
        style: obj.style || { stroke: '#38bdf8', stroke_width: 2.5 },
        label: obj.label,
        visible: obj.visible !== false,
      });
      points.set(`${obj.id}_vertex`, {
        id: `${obj.id}_vertex`,
        x: vertex[0],
        y: vertex[1],
        style: { fill: '#f8fafc', marker_radius: 4.5 },
        label: 'V',
        label_position: 'bottom-left',
        visible: true,
      });
      if (obj.show_focus !== false) {
        points.set(`${obj.id}_focus`, {
          id: `${obj.id}_focus`,
          x: res.focus[0],
          y: res.focus[1],
          style: { fill: '#fbbf24', marker_radius: 5 },
          label: 'F',
          label_position: 'top-right',
          visible: true,
        });
      }
      if (obj.show_directrix !== false) {
        lines.set(`${obj.id}_directrix`, {
          id: `${obj.id}_directrix`,
          line: res.directrix,
          clippedSegment: clipLineToBox(res.directrix, cs.x_min, cs.x_max, cs.y_min, cs.y_max),
          style: { stroke: '#f472b6', stroke_width: 1.8, stroke_dasharray: '6 4' },
          label: 'Directrix',
          label_position: 'auto',
          visible: true,
        });
      }
      if (obj.show_axis) {
        lines.set(`${obj.id}_axis`, {
          id: `${obj.id}_axis`,
          line: res.axis,
          clippedSegment: clipLineToBox(res.axis, cs.x_min, cs.x_max, cs.y_min, cs.y_max),
          style: { stroke: '#64748b', stroke_width: 1.3, stroke_dasharray: '4 4' },
          visible: true,
        });
      }
      if (obj.show_latus_rectum) {
        segments.set(`${obj.id}_lr`, {
          id: `${obj.id}_lr`,
          from: res.latusRectum[0],
          to: res.latusRectum[1],
          length: distance(res.latusRectum[0], res.latusRectum[1]),
          midpoint: res.focus,
          style: { stroke: '#34d399', stroke_width: 1.8, stroke_dasharray: '4 3' },
          label: 'Latus Rectum',
          show_length: false,
          show_endpoint_markers: true,
          visible: true,
        });
      }
    } else if (obj.type === 'ellipse') {
      conicSpecs.set(obj.id, obj);
      const { center, a, b, rotation_deg = 0 } = obj.geometry;
      if (a <= 0 || b <= 0) {
        addIssue('error', 'INVALID_ELLIPSE_AXES', `Ellipse "${obj.id}" requires positive semi-axes a and b.`, obj.id);
        continue;
      }
      const res = sampleEllipse(center, a, b, rotation_deg);
      curves.set(obj.id, {
        id: obj.id,
        branches: res.branches,
        style: obj.style || { stroke: '#38bdf8', stroke_width: 2.5 },
        label: obj.label,
        visible: obj.visible !== false,
      });
      points.set(`${obj.id}_center`, {
        id: `${obj.id}_center`,
        x: center[0],
        y: center[1],
        style: { fill: '#f8fafc', marker_radius: 4 },
        label: 'O',
        label_position: 'bottom-left',
        visible: true,
      });
      if (obj.show_foci !== false) {
        res.foci.forEach((f, idx) => {
          points.set(`${obj.id}_f${idx + 1}`, {
            id: `${obj.id}_f${idx + 1}`,
            x: f[0],
            y: f[1],
            style: { fill: '#fbbf24', marker_radius: 4.5 },
            label: idx === 0 ? 'F₁' : 'F₂',
            label_position: 'top',
            visible: true,
          });
        });
      }
      if (obj.show_axes) {
        segments.set(`${obj.id}_major`, {
          id: `${obj.id}_major`,
          from: res.majorAxis[0],
          to: res.majorAxis[1],
          length: distance(res.majorAxis[0], res.majorAxis[1]),
          midpoint: center,
          style: { stroke: '#94a3b8', stroke_width: 1.4, stroke_dasharray: '4 4' },
          show_length: false,
          show_endpoint_markers: true,
          visible: true,
        });
        segments.set(`${obj.id}_minor`, {
          id: `${obj.id}_minor`,
          from: res.minorAxis[0],
          to: res.minorAxis[1],
          length: distance(res.minorAxis[0], res.minorAxis[1]),
          midpoint: center,
          style: { stroke: '#94a3b8', stroke_width: 1.4, stroke_dasharray: '4 4' },
          show_length: false,
          show_endpoint_markers: true,
          visible: true,
        });
      }
    } else if (obj.type === 'hyperbola') {
      conicSpecs.set(obj.id, obj);
      const { center, a, b, orientation, rotation_deg = 0 } = obj.geometry;
      if (a <= 0 || b <= 0) {
        addIssue('error', 'INVALID_HYPERBOLA_AXES', `Hyperbola "${obj.id}" requires positive semi-axes a and b.`, obj.id);
        continue;
      }
      const res = sampleHyperbola(center, a, b, orientation, cs.x_min, cs.x_max, cs.y_min, cs.y_max, rotation_deg);
      curves.set(obj.id, {
        id: obj.id,
        branches: res.branches,
        style: obj.style || { stroke: '#38bdf8', stroke_width: 2.5 },
        label: obj.label,
        visible: obj.visible !== false,
      });
      if (obj.show_foci !== false) {
        res.foci.forEach((f, idx) => {
          points.set(`${obj.id}_f${idx + 1}`, {
            id: `${obj.id}_f${idx + 1}`,
            x: f[0],
            y: f[1],
            style: { fill: '#fbbf24', marker_radius: 4.5 },
            label: idx === 0 ? 'F₁' : 'F₂',
            label_position: 'top',
            visible: true,
          });
        });
      }
      if (obj.show_asymptotes !== false) {
        res.asymptotes.forEach((asym, idx) => {
          lines.set(`${obj.id}_asym${idx + 1}`, {
            id: `${obj.id}_asym${idx + 1}`,
            line: asym,
            clippedSegment: clipLineToBox(asym, cs.x_min, cs.x_max, cs.y_min, cs.y_max),
            style: { stroke: '#f472b6', stroke_width: 1.6, stroke_dasharray: '6 4' },
            label: idx === 0 ? 'Asymptote' : undefined,
            label_position: 'auto',
            visible: true,
          });
        });
      }
    } else if (obj.type === 'general_conic') {
      const { A, B, C, D, E, F } = obj.geometry;
      const cls = classifyGeneralConic(A, B, C, D, E, F);
      if (cls.kind === 'imaginary' || cls.kind === 'degenerate') {
        addIssue('warning', `GENERAL_CONIC_${cls.kind.toUpperCase()}`, `General conic "${obj.id}" is ${cls.kind} (Δ=${cls.discriminant.toFixed(3)}).`, obj.id);
      }
    }
  }

  for (const obj of spec.objects || []) {
    if (obj.type !== 'conic_tangent_normal') continue;
    const conic = conicSpecs.get(obj.geometry.conic_id);
    if (!conic) {
      addIssue('error', 'MISSING_CONIC_REF', `conic_tangent_normal "${obj.id}" references unknown conic "${obj.geometry.conic_id}".`, obj.id);
      continue;
    }
    const [x0, y0] = obj.geometry.at_point;
    let gx = 0;
    let gy = 0;
    let errVal = 0;

    if (conic.type === 'parabola') {
      const { vertex: [h, k], a, orientation } = conic.geometry;
      if (orientation === 'horizontal') {
        // (y - k)^2 - 4a(x - h) = 0
        errVal = (y0 - k) * (y0 - k) - 4 * a * (x0 - h);
        gx = -4 * a;
        gy = 2 * (y0 - k);
      } else {
        // (x - h)^2 - 4a(y - k) = 0
        errVal = (x0 - h) * (x0 - h) - 4 * a * (y0 - k);
        gx = 2 * (x0 - h);
        gy = -4 * a;
      }
    } else if (conic.type === 'ellipse') {
      const { center: [h, k], a, b } = conic.geometry;
      errVal = ((x0 - h) * (x0 - h)) / (a * a) + ((y0 - k) * (y0 - k)) / (b * b) - 1;
      gx = (2 * (x0 - h)) / (a * a);
      gy = (2 * (y0 - k)) / (b * b);
    } else if (conic.type === 'hyperbola') {
      const { center: [h, k], a, b, orientation } = conic.geometry;
      if (orientation === 'horizontal') {
        errVal = ((x0 - h) * (x0 - h)) / (a * a) - ((y0 - k) * (y0 - k)) / (b * b) - 1;
        gx = (2 * (x0 - h)) / (a * a);
        gy = -(2 * (y0 - k)) / (b * b);
      } else {
        errVal = ((y0 - k) * (y0 - k)) / (a * a) - ((x0 - h) * (x0 - h)) / (b * b) - 1;
        gx = -(2 * (x0 - h)) / (b * b);
        gy = (2 * (y0 - k)) / (a * a);
      }
    }

    if (Math.abs(errVal) > 1e-2) {
      addIssue('error', 'POINT_NOT_ON_CONIC', `Point (${x0}, ${y0}) does not lie on conic "${conic.id}" (residual=${errVal.toFixed(4)}).`, obj.id);
      continue;
    }

    const tanLine: CanonicalLine = { A: gx, B: gy, C: -(gx * x0 + gy * y0) };
    const normLine: CanonicalLine = { A: -gy, B: gx, C: -(-gy * x0 + gx * y0) };

    if (obj.show_tangent !== false) {
      lines.set(`${obj.id}_tan`, {
        id: `${obj.id}_tan`,
        line: tanLine,
        clippedSegment: clipLineToBox(tanLine, cs.x_min, cs.x_max, cs.y_min, cs.y_max),
        style: { stroke: '#34d399', stroke_width: 2.2 },
        label: 'Tangent',
        label_position: 'auto',
        visible: true,
      });
    }
    if (obj.show_normal !== false) {
      lines.set(`${obj.id}_norm`, {
        id: `${obj.id}_norm`,
        line: normLine,
        clippedSegment: clipLineToBox(normLine, cs.x_min, cs.x_max, cs.y_min, cs.y_max),
        style: { stroke: '#f472b6', stroke_width: 2, stroke_dasharray: '5 4' },
        label: 'Normal',
        label_position: 'auto',
        visible: true,
      });
    }
    if (obj.show_right_angle !== false && obj.show_tangent !== false && obj.show_normal !== false) {
      angles.set(`${obj.id}_right`, {
        id: `${obj.id}_right`,
        vertex: [x0, y0],
        pointA: [x0 - gy, y0 + gx],
        pointB: [x0 + gx, y0 + gy],
        radius: 0.45,
        angleDeg: 90,
        rightAngle: true,
        style: { stroke: '#94a3b8', stroke_width: 1.4 },
        visible: true,
      });
    }
    points.set(`${obj.id}_pt`, {
      id: `${obj.id}_pt`,
      x: x0,
      y: y0,
      style: { fill: '#fbbf24', marker_radius: 5 },
      label: `P (${x0}, ${y0})`,
      label_position: 'top-left',
      visible: true,
    });
  }

  // Pass 4d: Slope Fields (dy/dx = f(x, y))
  for (const obj of spec.objects || []) {
    if (obj.type !== 'slope_field') continue;
    const xVar = obj.geometry.independent_variable || 'x';
    const yVar = obj.geometry.dependent_variable || 'y';
    const nx = Math.max(3, Math.min(30, obj.geometry.x_points ?? 15));
    const ny = Math.max(3, Math.min(30, obj.geometry.y_points ?? 15));
    let ast: MathAstNode;
    try {
      ast = parseMathExpression(obj.geometry.expression);
    } catch (e) {
      addIssue('error', 'INVALID_SLOPE_FIELD_EXPR', `Slope field "${obj.id}": ${(e as Error).message}`, obj.id);
      continue;
    }

    const dxStep = (cs.x_max - cs.x_min) / (nx + 1);
    const dyStep = (cs.y_max - cs.y_min) / (ny + 1);
    const halfLen = (obj.geometry.segment_length ?? Math.min(dxStep, dyStep) * 0.42);

    for (let ix = 1; ix <= nx; ix++) {
      const x = cs.x_min + ix * dxStep;
      for (let iy = 1; iy <= ny; iy++) {
        const y = cs.y_min + iy * dyStep;
        let m: number;
        try {
          m = evaluateMathAst(ast, { [xVar]: x, [yVar]: y });
        } catch {
          continue;
        }
        if (!Number.isFinite(m)) continue;

        const norm = Math.hypot(1, m);
        const ux = (1 / norm) * halfLen;
        const uy = (m / norm) * halfLen;
        const segId = `${obj.id}_${ix}_${iy}`;
        segments.set(segId, {
          id: segId,
          from: [x - ux, y - uy],
          to: [x + ux, y + uy],
          length: 2 * halfLen,
          midpoint: [x, y],
          style: obj.style || { stroke: '#38bdf8', stroke_width: 1.4, opacity: 0.85 },
          show_length: false,
          show_endpoint_markers: false,
          visible: obj.visible !== false,
        });
      }
    }
  }

  // Pass 5: Mathematical Constraint Validation
  for (const con of spec.constraints || []) {
    const tol = con.tolerance ?? 1e-3;

    if (con.type === 'perpendicular') {
      const l1 = resolveLineOrSegmentAsCanonical(con.object_1);
      const l2 = con.object_2 ? resolveLineOrSegmentAsCanonical(con.object_2) : null;
      if (!l1 || !l2) {
        addIssue('error', 'CONSTRAINT_MISSING_OBJECT', `Perpendicular constraint references missing object(s).`, con.object_1);
        continue;
      }
      const n1 = Math.hypot(l1.A, l1.B);
      const n2 = Math.hypot(l2.A, l2.B);
      const cosTheta = Math.abs((l1.A * l2.A + l1.B * l2.B) / (n1 * n2));
      if (cosTheta > tol) {
        addIssue(
          'error',
          'CONSTRAINT_PERPENDICULAR_FAILED',
          `"${con.object_1}" and "${con.object_2}" are not perpendicular (|cos θ| = ${cosTheta.toFixed(4)}).`,
          con.object_1
        );
      } else if (con.at) {
        const atPt = points.get(con.at);
        if (!atPt) {
          addIssue('error', 'CONSTRAINT_MISSING_AT_POINT', `Perpendicular constraint "at" point "${con.at}" not found.`, con.at);
        } else {
          const d1 = pointToLineDistance([atPt.x, atPt.y], l1);
          const d2 = pointToLineDistance([atPt.x, atPt.y], l2);
          if (d1 > tol || d2 > tol) {
            addIssue(
              'error',
              'CONSTRAINT_AT_POINT_MISMATCH',
              `Point "${con.at}" does not lie on intersection of "${con.object_1}" and "${con.object_2}".`,
              con.at
            );
          }
        }
      }
    } else if (con.type === 'point_on_circle') {
      const pt = points.get(con.object_1);
      const circle = con.object_2 ? circles.get(con.object_2) : undefined;
      if (!pt || !circle) {
        addIssue('error', 'CONSTRAINT_MISSING_OBJECT', `point_on_circle constraint references missing object.`, con.object_1);
        continue;
      }
      const d = distance([pt.x, pt.y], [circle.cx, circle.cy]);
      if (Math.abs(d - circle.r) > tol) {
        addIssue(
          'error',
          'CONSTRAINT_POINT_NOT_ON_CIRCLE',
          `Point "${pt.id}" distance from center is ${d.toFixed(4)}, expected radius ${circle.r}.`,
          pt.id
        );
      }
    } else if (con.type === 'tangent_to_circle') {
      const line = resolveLineOrSegmentAsCanonical(con.object_1);
      const circle = con.object_2 ? circles.get(con.object_2) : undefined;
      if (!line || !circle) {
        addIssue('error', 'CONSTRAINT_MISSING_OBJECT', `tangent_to_circle constraint references missing object.`, con.object_1);
        continue;
      }
      const d = pointToLineDistance([circle.cx, circle.cy], line);
      if (Math.abs(d - circle.r) > tol) {
        addIssue(
          'error',
          'CONSTRAINT_NOT_TANGENT',
          `Line "${con.object_1}" distance from circle "${circle.id}" center is ${d.toFixed(4)}, expected ${circle.r}.`,
          con.object_1
        );
      }
    } else if (con.type === 'diameter') {
      const seg = segments.get(con.object_1);
      const circle = con.object_2 ? circles.get(con.object_2) : undefined;
      if (!seg || !circle) {
        addIssue('error', 'CONSTRAINT_MISSING_OBJECT', `diameter constraint references missing object.`, con.object_1);
        continue;
      }
      const proj = projectPointOntoLine([circle.cx, circle.cy], {
        A: seg.to[1] - seg.from[1],
        B: -(seg.to[0] - seg.from[0]),
        C: seg.to[0] * seg.from[1] - seg.from[0] * seg.to[1],
      });
      const centerDist = distance(proj, [circle.cx, circle.cy]);
      if (centerDist > tol || Math.abs(seg.length - 2 * circle.r) > tol) {
        addIssue(
          'error',
          'CONSTRAINT_NOT_DIAMETER',
          `Segment "${seg.id}" is not a diameter of circle "${circle.id}".`,
          seg.id
        );
      }
    } else if (con.type === 'equal_length') {
      const s1 = segments.get(con.object_1);
      const s2 = con.object_2 ? segments.get(con.object_2) : undefined;
      if (!s1 || !s2) {
        addIssue('error', 'CONSTRAINT_MISSING_OBJECT', `equal_length constraint references missing segment.`, con.object_1);
        continue;
      }
      if (Math.abs(s1.length - s2.length) > tol) {
        addIssue(
          'error',
          'CONSTRAINT_EQUAL_LENGTH_FAILED',
          `Segments "${s1.id}" (${s1.length.toFixed(4)}) and "${s2.id}" (${s2.length.toFixed(4)}) have unequal lengths.`,
          s1.id
        );
      }
    } else if (con.type === 'collinear') {
      const p1 = points.get(con.object_1);
      const p2 = con.object_2 ? points.get(con.object_2) : undefined;
      const p3 = con.at ? points.get(con.at) : undefined;
      if (!p1 || !p2 || !p3) {
        addIssue('error', 'CONSTRAINT_MISSING_OBJECT', `collinear constraint requires 3 points.`, con.object_1);
        continue;
      }
      const area2 = Math.abs(
        p1.x * (p2.y - p3.y) + p2.x * (p3.y - p1.y) + p3.x * (p1.y - p2.y)
      );
      if (area2 > tol) {
        addIssue('error', 'CONSTRAINT_NOT_COLLINEAR', `Points "${p1.id}", "${p2.id}", "${p3.id}" are not collinear.`, p1.id);
      }
    }
  }

  // Ensure dot is referenced if needed
  void dot;

  return {
    spec,
    circles,
    points,
    lines,
    segments,
    arcs,
    angles,
    shadedRegions,
    curves,
    intersections,
    issues,
    transform: {
      scale,
      scaleX,
      scaleY,
      originSvgX,
      originSvgY,
      viewBoxWidth: canvasWidth,
      viewBoxHeight: canvasHeight,
      mathMinX: cs.x_min,
      mathMaxX: cs.x_max,
      mathMinY: cs.y_min,
      mathMaxY: cs.y_max,
    },
  };
}
