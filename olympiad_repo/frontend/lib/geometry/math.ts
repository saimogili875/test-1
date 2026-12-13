import type { CanonicalLine, LineEquationSpec, Point2D } from './types';

export const GEOMETRY_EPS = 1e-6;

export function approxEqual(a: number, b: number, eps = GEOMETRY_EPS): boolean {
  return Math.abs(a - b) <= eps;
}

export function distance(a: Point2D, b: Point2D): number {
  return Math.hypot(b[0] - a[0], b[1] - a[1]);
}

export function midpoint(a: Point2D, b: Point2D): Point2D {
  return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
}

export function dot(u: Point2D, v: Point2D): number {
  return u[0] * v[0] + u[1] * v[1];
}

export function pointToLineDistance(p: Point2D, line: CanonicalLine): number {
  const denom = Math.hypot(line.A, line.B);
  if (denom < GEOMETRY_EPS) return Infinity;
  return Math.abs(line.A * p[0] + line.B * p[1] + line.C) / denom;
}

export function projectPointOntoLine(p: Point2D, line: CanonicalLine): Point2D {
  const denom = line.A * line.A + line.B * line.B;
  if (denom < GEOMETRY_EPS) return p;
  const val = (line.A * p[0] + line.B * p[1] + line.C) / denom;
  return [p[0] - line.A * val, p[1] - line.B * val];
}

export function parseSimpleLinearEquation(eq: string): CanonicalLine | null {
  const clean = eq.replace(/\s+/g, '').toLowerCase();
  const parts = clean.split('=');
  if (parts.length !== 2) return null;

  const parseLinearSide = (expr: string): { A: number; B: number; C: number } | null => {
    // Normalize leading + and split terms like +3x, -4y, +5, -2.5
    const normalized = expr.startsWith('+') || expr.startsWith('-') ? expr : `+${expr}`;
    const termRegex = /([+-](?:\d+(?:\.\d+)?|\.\d+)?(?:[xy])?)/g;
    let A = 0;
    let B = 0;
    let C = 0;
    let matchedLen = 0;
    let m: RegExpExecArray | null;
    while ((m = termRegex.exec(normalized)) !== null) {
      if (!m[0]) break;
      matchedLen += m[0].length;
      const term = m[0];
      if (term.endsWith('x')) {
        const coeffStr = term.slice(0, -1);
        A += coeffStr === '+' ? 1 : coeffStr === '-' ? -1 : parseFloat(coeffStr);
      } else if (term.endsWith('y')) {
        const coeffStr = term.slice(0, -1);
        B += coeffStr === '+' ? 1 : coeffStr === '-' ? -1 : parseFloat(coeffStr);
      } else {
        C += parseFloat(term);
      }
    }
    if (matchedLen !== normalized.length || Number.isNaN(A) || Number.isNaN(B) || Number.isNaN(C)) {
      return null;
    }
    return { A, B, C };
  };

  const lhs = parseLinearSide(parts[0]);
  const rhs = parseLinearSide(parts[1]);
  if (!lhs || !rhs) return null;

  const A = lhs.A - rhs.A;
  const B = lhs.B - rhs.B;
  const C = lhs.C - rhs.C;
  if (Math.hypot(A, B) < GEOMETRY_EPS) return null;
  return { A, B, C };
}

export function parseLineSpec(
  spec: LineEquationSpec,
  resolvePoint: (ref: Point2D | string) => Point2D | null
): CanonicalLine | null {
  if (spec.general) {
    const { A, B, C } = spec.general;
    if (Math.hypot(A, B) < GEOMETRY_EPS) return null;
    return { A, B, C };
  }
  if (spec.vertical_x !== undefined) {
    return { A: 1, B: 0, C: -spec.vertical_x };
  }
  if (spec.horizontal_y !== undefined) {
    return { A: 0, B: 1, C: -spec.horizontal_y };
  }
  if (spec.slope_intercept) {
    const { m, c } = spec.slope_intercept;
    // y = mx + c  =>  mx - y + c = 0
    return { A: m, B: -1, C: c };
  }
  if (spec.two_points) {
    const p1 = resolvePoint(spec.two_points[0]);
    const p2 = resolvePoint(spec.two_points[1]);
    if (!p1 || !p2) return null;
    const dx = p2[0] - p1[0];
    const dy = p2[1] - p1[1];
    if (Math.hypot(dx, dy) < GEOMETRY_EPS) return null;
    // (y2 - y1)x - (x2 - x1)y + (x2*y1 - x1*y2) = 0
    return {
      A: dy,
      B: -dx,
      C: p2[0] * p1[1] - p1[0] * p2[1],
    };
  }
  if (spec.equation) {
    return parseSimpleLinearEquation(spec.equation);
  }
  return null;
}

export function intersectLineLine(l1: CanonicalLine, l2: CanonicalLine): Point2D[] {
  const det = l1.A * l2.B - l2.A * l1.B;
  if (Math.abs(det) < GEOMETRY_EPS) {
    return []; // Parallel or coincident
  }
  const x = (l1.B * l2.C - l2.B * l1.C) / det;
  const y = (l1.C * l2.A - l2.C * l1.A) / det;
  return [[x, y]];
}

export function intersectCircleLine(
  cx: number,
  cy: number,
  r: number,
  line: CanonicalLine
): Point2D[] {
  const normSq = line.A * line.A + line.B * line.B;
  if (normSq < GEOMETRY_EPS || r <= 0) return [];

  // Translate circle center to origin: A(x' + cx) + B(y' + cy) + C = 0
  const Cprime = line.A * cx + line.B * cy + line.C;
  const distSq = (Cprime * Cprime) / normSq;
  const rSq = r * r;

  if (distSq > rSq + GEOMETRY_EPS) {
    return []; // No real intersection
  }

  const x0 = -(line.A * Cprime) / normSq;
  const y0 = -(line.B * Cprime) / normSq;

  if (Math.abs(distSq - rSq) <= GEOMETRY_EPS) {
    return [[cx + x0, cy + y0]]; // Tangent (1 point)
  }

  const d = Math.sqrt(Math.max(0, rSq - distSq));
  const mult = d / Math.sqrt(normSq);
  const p1: Point2D = [cx + x0 + line.B * mult, cy + y0 - line.A * mult];
  const p2: Point2D = [cx + x0 - line.B * mult, cy + y0 + line.A * mult];
  return [p1, p2];
}

export function intersectCircleCircle(
  c1: { cx: number; cy: number; r: number },
  c2: { cx: number; cy: number; r: number }
): Point2D[] {
  const dx = c2.cx - c1.cx;
  const dy = c2.cy - c1.cy;
  const d = Math.hypot(dx, dy);

  // Concentric or identical
  if (d < GEOMETRY_EPS) return [];
  // Disjoint or one strictly inside another
  if (d > c1.r + c2.r + GEOMETRY_EPS) return [];
  if (d < Math.abs(c1.r - c2.r) - GEOMETRY_EPS) return [];

  const a = (c1.r * c1.r - c2.r * c2.r + d * d) / (2 * d);
  const hSq = c1.r * c1.r - a * a;
  const px = c1.cx + (a * dx) / d;
  const py = c1.cy + (a * dy) / d;

  if (hSq <= GEOMETRY_EPS) {
    return [[px, py]]; // Externally or internally tangent
  }

  const h = Math.sqrt(hSq);
  const rx = (-dy * h) / d;
  const ry = (dx * h) / d;
  return [
    [px + rx, py + ry],
    [px - rx, py - ry],
  ];
}

export function tangentLineAtCirclePoint(
  cx: number,
  cy: number,
  r: number,
  pt: Point2D
): CanonicalLine | null {
  const dist = Math.hypot(pt[0] - cx, pt[1] - cy);
  if (Math.abs(dist - r) > 1e-3) {
    return null; // Point is not on circle
  }
  // (x1 - cx)(x - cx) + (y1 - cy)(y - cy) = r^2
  const A = pt[0] - cx;
  const B = pt[1] - cy;
  const C = -(A * pt[0] + B * pt[1]);
  return { A, B, C };
}

export function tangentsFromExternalPoint(
  cx: number,
  cy: number,
  r: number,
  ext: Point2D
): Array<{ contactPoint: Point2D; line: CanonicalLine }> {
  const dx = ext[0] - cx;
  const dy = ext[1] - cy;
  const dSq = dx * dx + dy * dy;
  const rSq = r * r;
  if (dSq <= rSq + GEOMETRY_EPS) return [];

  // Points of tangency lie on circle and on chord of contact: dx*(x-cx) + dy*(y-cy) = r^2
  const chordOfContact: CanonicalLine = {
    A: dx,
    B: dy,
    C: -(dx * cx + dy * cy + rSq),
  };
  const contacts = intersectCircleLine(cx, cy, r, chordOfContact);
  return contacts.map((cp) => ({
    contactPoint: cp,
    line: {
      A: cp[0] - cx,
      B: cp[1] - cy,
      C: -((cp[0] - cx) * cp[0] + (cp[1] - cy) * cp[1]),
    },
  }));
}

export function clipLineToBox(
  line: CanonicalLine,
  xMin: number,
  xMax: number,
  yMin: number,
  yMax: number
): [Point2D, Point2D] | null {
  const candidates: Point2D[] = [];

  if (Math.abs(line.B) > GEOMETRY_EPS) {
    const yAtMinX = -(line.A * xMin + line.C) / line.B;
    if (yAtMinX >= yMin - GEOMETRY_EPS && yAtMinX <= yMax + GEOMETRY_EPS) {
      candidates.push([xMin, yAtMinX]);
    }
    const yAtMaxX = -(line.A * xMax + line.C) / line.B;
    if (yAtMaxX >= yMin - GEOMETRY_EPS && yAtMaxX <= yMax + GEOMETRY_EPS) {
      candidates.push([xMax, yAtMaxX]);
    }
  }

  if (Math.abs(line.A) > GEOMETRY_EPS) {
    const xAtMinY = -(line.B * yMin + line.C) / line.A;
    if (xAtMinY >= xMin - GEOMETRY_EPS && xAtMinY <= xMax + GEOMETRY_EPS) {
      candidates.push([xAtMinY, yMin]);
    }
    const xAtMaxY = -(line.B * yMax + line.C) / line.A;
    if (xAtMaxY >= xMin - GEOMETRY_EPS && xAtMaxY <= xMax + GEOMETRY_EPS) {
      candidates.push([xAtMaxY, yMax]);
    }
  }

  // Deduplicate corner hits
  const unique: Point2D[] = [];
  for (const pt of candidates) {
    if (!unique.some((u) => distance(u, pt) < 1e-4)) {
      unique.push(pt);
    }
  }

  if (unique.length < 2) return null;
  return [unique[0], unique[1]];
}

export function angleBetweenPointsDeg(vertex: Point2D, pA: Point2D, pB: Point2D): number {
  const u: Point2D = [pA[0] - vertex[0], pA[1] - vertex[1]];
  const v: Point2D = [pB[0] - vertex[0], pB[1] - vertex[1]];
  const nu = Math.hypot(u[0], u[1]);
  const nv = Math.hypot(v[0], v[1]);
  if (nu < GEOMETRY_EPS || nv < GEOMETRY_EPS) return 0;
  const cosVal = Math.max(-1, Math.min(1, dot(u, v) / (nu * nv)));
  return (Math.acos(cosVal) * 180) / Math.PI;
}

export function formatCircleEquation(cx: number, cy: number, r: number): string {
  const fmtShift = (v: number, axis: 'x' | 'y') => {
    if (approxEqual(v, 0)) return axis;
    return v > 0 ? `(${axis} - ${Number(v.toFixed(3))})` : `(${axis} + ${Number(Math.abs(v).toFixed(3))})`;
  };
  const rSq = Number((r * r).toFixed(3));
  return `${fmtShift(cx, 'x')}^2 + ${fmtShift(cy, 'y')}^2 = ${rSq}`;
}
