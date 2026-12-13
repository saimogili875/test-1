import type { CanonicalLine, Point2D } from './types';

function rotatePt(p: Point2D, origin: Point2D, deg: number): Point2D {
  if (!deg) return p;
  const rad = (deg * Math.PI) / 180;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  const dx = p[0] - origin[0];
  const dy = p[1] - origin[1];
  return [origin[0] + dx * c - dy * s, origin[1] + dx * s + dy * c];
}

function rotateLine(line: CanonicalLine, origin: Point2D, deg: number): CanonicalLine {
  if (!deg) return line;
  // Pick two points on line, rotate them, reconstruct canonical line
  let p1: Point2D;
  let p2: Point2D;
  if (Math.abs(line.B) > 1e-8) {
    p1 = [origin[0] - 1, -(line.A * (origin[0] - 1) + line.C) / line.B];
    p2 = [origin[0] + 1, -(line.A * (origin[0] + 1) + line.C) / line.B];
  } else {
    const x = -line.C / line.A;
    p1 = [x, origin[1] - 1];
    p2 = [x, origin[1] + 1];
  }
  const r1 = rotatePt(p1, origin, deg);
  const r2 = rotatePt(p2, origin, deg);
  const dx = r2[0] - r1[0];
  const dy = r2[1] - r1[1];
  return { A: dy, B: -dx, C: r2[0] * r1[1] - r1[0] * r2[1] };
}

export function sampleParabola(
  vertex: Point2D,
  a: number,
  orientation: 'horizontal' | 'vertical',
  xMin: number,
  xMax: number,
  yMin: number,
  yMax: number,
  rotationDeg = 0
): {
  branches: Point2D[][];
  focus: Point2D;
  directrix: CanonicalLine;
  axis: CanonicalLine;
  latusRectum: [Point2D, Point2D];
} {
  const [h, k] = vertex;
  const span = Math.max(xMax - xMin, yMax - yMin) * 1.5;
  const tMax = Math.sqrt(Math.max(1, span / Math.max(1e-4, Math.abs(a)))) * 1.2;
  const pts: Point2D[] = [];
  const steps = 180;

  for (let i = 0; i <= steps; i++) {
    const t = -tMax + ((2 * tMax) * i) / steps;
    const raw: Point2D =
      orientation === 'horizontal'
        ? [h + a * t * t, k + 2 * a * t]
        : [h + 2 * a * t, k + a * t * t];
    const p = rotatePt(raw, vertex, rotationDeg);
    if (p[0] >= xMin - 2 && p[0] <= xMax + 2 && p[1] >= yMin - 2 && p[1] <= yMax + 2) {
      pts.push(p);
    }
  }

  const focusRaw: Point2D = orientation === 'horizontal' ? [h + a, k] : [h, k + a];
  const directrixRaw: CanonicalLine =
    orientation === 'horizontal' ? { A: 1, B: 0, C: -(h - a) } : { A: 0, B: 1, C: -(k - a) };
  const axisRaw: CanonicalLine =
    orientation === 'horizontal' ? { A: 0, B: 1, C: -k } : { A: 1, B: 0, C: -h };
  const lr1Raw: Point2D = orientation === 'horizontal' ? [h + a, k - 2 * a] : [h - 2 * a, k + a];
  const lr2Raw: Point2D = orientation === 'horizontal' ? [h + a, k + 2 * a] : [h + 2 * a, k + a];

  return {
    branches: pts.length >= 2 ? [pts] : [],
    focus: rotatePt(focusRaw, vertex, rotationDeg),
    directrix: rotateLine(directrixRaw, vertex, rotationDeg),
    axis: rotateLine(axisRaw, vertex, rotationDeg),
    latusRectum: [rotatePt(lr1Raw, vertex, rotationDeg), rotatePt(lr2Raw, vertex, rotationDeg)],
  };
}

export function sampleEllipse(
  center: Point2D,
  a: number,
  b: number,
  rotationDeg = 0
): {
  branches: Point2D[][];
  foci: [Point2D, Point2D];
  eccentricity: number;
  majorAxis: [Point2D, Point2D];
  minorAxis: [Point2D, Point2D];
  directrices: [CanonicalLine, CanonicalLine] | null;
} {
  const [h, k] = center;
  const pts: Point2D[] = [];
  const steps = 180;
  for (let i = 0; i <= steps; i++) {
    const t = (2 * Math.PI * i) / steps;
    pts.push(rotatePt([h + a * Math.cos(t), k + b * Math.sin(t)], center, rotationDeg));
  }

  const horizontalMajor = a >= b;
  const major = Math.max(a, b);
  const minor = Math.min(a, b);
  const c = Math.sqrt(Math.max(0, major * major - minor * minor));
  const e = major > 0 ? c / major : 0;

  const f1Raw: Point2D = horizontalMajor ? [h - c, k] : [h, k - c];
  const f2Raw: Point2D = horizontalMajor ? [h + c, k] : [h, k + c];
  const maj1Raw: Point2D = horizontalMajor ? [h - a, k] : [h, k - b];
  const maj2Raw: Point2D = horizontalMajor ? [h + a, k] : [h, k + b];
  const min1Raw: Point2D = horizontalMajor ? [h, k - b] : [h - a, k];
  const min2Raw: Point2D = horizontalMajor ? [h, k + b] : [h + a, k];

  let directrices: [CanonicalLine, CanonicalLine] | null = null;
  if (e > 1e-6) {
    const d = major / e;
    const d1: CanonicalLine = horizontalMajor ? { A: 1, B: 0, C: -(h - d) } : { A: 0, B: 1, C: -(k - d) };
    const d2: CanonicalLine = horizontalMajor ? { A: 1, B: 0, C: -(h + d) } : { A: 0, B: 1, C: -(k + d) };
    directrices = [rotateLine(d1, center, rotationDeg), rotateLine(d2, center, rotationDeg)];
  }

  return {
    branches: [pts],
    foci: [rotatePt(f1Raw, center, rotationDeg), rotatePt(f2Raw, center, rotationDeg)],
    eccentricity: e,
    majorAxis: [rotatePt(maj1Raw, center, rotationDeg), rotatePt(maj2Raw, center, rotationDeg)],
    minorAxis: [rotatePt(min1Raw, center, rotationDeg), rotatePt(min2Raw, center, rotationDeg)],
    directrices,
  };
}

export function sampleHyperbola(
  center: Point2D,
  a: number,
  b: number,
  orientation: 'horizontal' | 'vertical',
  xMin: number,
  xMax: number,
  yMin: number,
  yMax: number,
  rotationDeg = 0
): {
  branches: Point2D[][];
  foci: [Point2D, Point2D];
  vertices: [Point2D, Point2D];
  eccentricity: number;
  asymptotes: [CanonicalLine, CanonicalLine];
} {
  const [h, k] = center;
  const maxSpan = Math.max(Math.abs(xMax - h), Math.abs(xMin - h), Math.abs(yMax - k), Math.abs(yMin - k)) + 2;
  const tLimit = Math.acosh(Math.max(1.1, maxSpan / Math.max(0.1, Math.min(a, b))));
  const steps = 120;

  const branchPos: Point2D[] = [];
  const branchNeg: Point2D[] = [];

  for (let i = 0; i <= steps; i++) {
    const t = -tLimit + ((2 * tLimit) * i) / steps;
    const ch = Math.cosh(t);
    const sh = Math.sinh(t);
    const pPos: Point2D =
      orientation === 'horizontal' ? [h + a * ch, k + b * sh] : [h + b * sh, k + a * ch];
    const pNeg: Point2D =
      orientation === 'horizontal' ? [h - a * ch, k + b * sh] : [h + b * sh, k - a * ch];

    const rpPos = rotatePt(pPos, center, rotationDeg);
    const rpNeg = rotatePt(pNeg, center, rotationDeg);
    if (rpPos[0] >= xMin - 2 && rpPos[0] <= xMax + 2 && rpPos[1] >= yMin - 2 && rpPos[1] <= yMax + 2) {
      branchPos.push(rpPos);
    }
    if (rpNeg[0] >= xMin - 2 && rpNeg[0] <= xMax + 2 && rpNeg[1] >= yMin - 2 && rpNeg[1] <= yMax + 2) {
      branchNeg.push(rpNeg);
    }
  }

  const c = Math.hypot(a, b);
  const e = c / a;
  const f1Raw: Point2D = orientation === 'horizontal' ? [h - c, k] : [h, k - c];
  const f2Raw: Point2D = orientation === 'horizontal' ? [h + c, k] : [h, k + c];
  const v1Raw: Point2D = orientation === 'horizontal' ? [h - a, k] : [h, k - a];
  const v2Raw: Point2D = orientation === 'horizontal' ? [h + a, k] : [h, k + a];

  // Asymptotes: (y - k) = ±(b/a)(x - h) for horizontal; (y - k) = ±(a/b)(x - h) for vertical
  const m = orientation === 'horizontal' ? b / a : a / b;
  const asym1: CanonicalLine = { A: m, B: -1, C: k - m * h };
  const asym2: CanonicalLine = { A: -m, B: -1, C: k + m * h };

  const branches: Point2D[][] = [];
  if (branchPos.length >= 2) branches.push(branchPos);
  if (branchNeg.length >= 2) branches.push(branchNeg);

  return {
    branches,
    foci: [rotatePt(f1Raw, center, rotationDeg), rotatePt(f2Raw, center, rotationDeg)],
    vertices: [rotatePt(v1Raw, center, rotationDeg), rotatePt(v2Raw, center, rotationDeg)],
    eccentricity: e,
    asymptotes: [rotateLine(asym1, center, rotationDeg), rotateLine(asym2, center, rotationDeg)],
  };
}

export interface GeneralConicAnalysis {
  kind: 'ellipse' | 'circle' | 'parabola' | 'hyperbola' | 'degenerate' | 'imaginary';
  discriminant: number;
  determinant3x3: number;
}

export function classifyGeneralConic(
  A: number,
  B: number,
  C: number,
  D: number,
  E: number,
  F: number
): GeneralConicAnalysis {
  const disc = B * B - 4 * A * C;
  // 3x3 symmetric matrix determinant for Ax^2 + Bxy + Cy^2 + Dx + Ey + F = 0
  const b = B / 2;
  const d = D / 2;
  const e = E / 2;
  const det =
    A * (C * F - e * e) -
    b * (b * F - e * d) +
    d * (b * e - C * d);

  if (Math.abs(det) < 1e-8) {
    return { kind: 'degenerate', discriminant: disc, determinant3x3: det };
  }
  if (Math.abs(disc) < 1e-8) {
    return { kind: 'parabola', discriminant: disc, determinant3x3: det };
  }
  if (disc < 0) {
    // Check if imaginary ellipse: (A + C) * det > 0
    if ((A + C) * det > 0) {
      return { kind: 'imaginary', discriminant: disc, determinant3x3: det };
    }
    if (Math.abs(B) < 1e-8 && Math.abs(A - C) < 1e-8) {
      return { kind: 'circle', discriminant: disc, determinant3x3: det };
    }
    return { kind: 'ellipse', discriminant: disc, determinant3x3: det };
  }
  return { kind: 'hyperbola', discriminant: disc, determinant3x3: det };
}
