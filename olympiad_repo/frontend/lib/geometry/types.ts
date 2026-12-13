export type Point2D = [number, number];

export type LabelPosition =
  | 'auto'
  | 'top'
  | 'bottom'
  | 'left'
  | 'right'
  | 'top-left'
  | 'top-right'
  | 'bottom-left'
  | 'bottom-right';

export interface GeometryStyle {
  stroke?: string;
  stroke_width?: number;
  stroke_dasharray?: string;
  fill?: string;
  fill_opacity?: number;
  opacity?: number;
  marker_radius?: number;
  marker_shape?: 'circle' | 'cross' | 'ring';
  label_color?: string;
}

export interface LineEquationSpec {
  general?: { A: number; B: number; C: number };
  slope_intercept?: { m: number; c: number };
  two_points?: [Point2D | string, Point2D | string];
  equation?: string;
  vertical_x?: number;
  horizontal_y?: number;
}

export interface CircleObjectSpec {
  id: string;
  type: 'circle';
  geometry: {
    center?: Point2D | string;
    radius?: number;
    general?: { g: number; f: number; c: number };
  };
  style?: GeometryStyle;
  label?: string;
  label_position?: LabelPosition;
  visible?: boolean;
}

export interface PointObjectSpec {
  id: string;
  type: 'point';
  geometry:
    | { coordinates: Point2D }
    | { from_intersection: string; index?: number };
  style?: GeometryStyle;
  label?: string;
  label_position?: LabelPosition;
  visible?: boolean;
}

export interface LineObjectSpec {
  id: string;
  type: 'line';
  geometry: LineEquationSpec;
  style?: GeometryStyle;
  label?: string;
  label_position?: LabelPosition;
  visible?: boolean;
}

export interface SegmentObjectSpec {
  id: string;
  type: 'segment';
  geometry: {
    from: Point2D | string;
    to: Point2D | string;
  };
  style?: GeometryStyle;
  label?: string;
  show_length?: boolean;
  show_endpoint_markers?: boolean;
  visible?: boolean;
}

export interface TangentObjectSpec {
  id: string;
  type: 'tangent';
  geometry: {
    circle_id: string;
    at_point?: Point2D | string;
    from_external_point?: Point2D | string;
    branch?: 0 | 1 | 'both';
  };
  style?: GeometryStyle;
  label?: string;
  show_right_angle?: boolean;
  visible?: boolean;
}

export interface ChordObjectSpec {
  id: string;
  type: 'chord';
  geometry: {
    circle_id: string;
    from: Point2D | string;
    to: Point2D | string;
  };
  style?: GeometryStyle;
  label?: string;
  show_midpoint?: boolean;
  show_perpendicular_from_center?: boolean;
  visible?: boolean;
}

export interface SecantObjectSpec {
  id: string;
  type: 'secant';
  geometry: {
    circle_id: string;
    line: LineEquationSpec;
  };
  style?: GeometryStyle;
  label?: string;
  intersection_labels?: [string, string];
  visible?: boolean;
}

export interface ArcObjectSpec {
  id: string;
  type: 'arc';
  geometry: {
    circle_id: string;
    start_angle_deg: number;
    end_angle_deg: number;
    anticlockwise?: boolean;
  };
  style?: GeometryStyle;
  label?: string;
  visible?: boolean;
}

export interface AngleObjectSpec {
  id: string;
  type: 'angle';
  geometry: {
    vertex: Point2D | string;
    point_a: Point2D | string;
    point_b: Point2D | string;
    radius?: number;
  };
  style?: GeometryStyle;
  label?: string;
  show_degree_label?: boolean;
  right_angle?: boolean;
  visible?: boolean;
}

export interface IntersectionObjectSpec {
  id: string;
  type: 'intersection';
  geometry: {
    object_1: string;
    object_2: string;
  };
  style?: GeometryStyle;
  labels?: string[];
  visible?: boolean;
}

export interface ShadedRegionObjectSpec {
  id: string;
  type: 'shaded_region';
  geometry: {
    polygon?: Array<Point2D | string>;
    circle_sector?: {
      circle_id: string;
      start_angle_deg: number;
      end_angle_deg: number;
      anticlockwise?: boolean;
    };
  };
  style?: GeometryStyle;
  label?: string;
  visible?: boolean;
}

export interface FunctionGraphObjectSpec {
  id: string;
  type: 'function_graph';
  function?: string;
  domain?: [number, number];
  pieces?: Array<{ domain: [number, number]; expression: string }>;
  parametric?: { x: string; y: string; t_domain: [number, number] };
  samples?: number;
  style?: GeometryStyle;
  label?: string;
  visible?: boolean;
}

export interface CurveTangentObjectSpec {
  id: string;
  type: 'curve_tangent';
  geometry: {
    function_id: string;
    at_x: number;
    domain?: [number, number];
  };
  style?: GeometryStyle;
  label?: string;
  show_contact_point?: boolean;
  visible?: boolean;
}

export interface CurveNormalObjectSpec {
  id: string;
  type: 'curve_normal';
  geometry: {
    function_id: string;
    at_x: number;
    domain?: [number, number];
  };
  style?: GeometryStyle;
  label?: string;
  show_right_angle?: boolean;
  visible?: boolean;
}

export interface CriticalPointObjectSpec {
  id: string;
  type: 'critical_point';
  geometry: {
    function_id: string;
    at_x: number;
    kind: 'local_max' | 'local_min' | 'stationary' | 'inflection' | 'non_differentiable';
  };
  style?: GeometryStyle;
  label?: string;
  label_position?: LabelPosition;
  visible?: boolean;
}

export interface IntervalHighlightObjectSpec {
  id: string;
  type: 'interval_highlight';
  geometry: {
    function_id: string;
    from_x: number;
    to_x: number;
    behavior: 'increasing' | 'decreasing' | 'constant';
    left_open?: boolean;
    right_open?: boolean;
  };
  style?: GeometryStyle;
  label?: string;
  visible?: boolean;
}

export interface AreaUnderCurveObjectSpec {
  id: string;
  type: 'area_under_curve';
  geometry: {
    function_id: string;
    second_function_id?: string;
    from_x: number;
    to_x: number;
  };
  style?: GeometryStyle;
  label?: string;
  visible?: boolean;
}

export interface AngleBetweenCurvesObjectSpec {
  id: string;
  type: 'angle_between_curves';
  geometry: {
    function_1: string;
    function_2: string;
    at_x: number;
    radius?: number;
  };
  style?: GeometryStyle;
  label?: string;
  visible?: boolean;
}

export interface ParabolaObjectSpec {
  id: string;
  type: 'parabola';
  geometry: {
    vertex: Point2D;
    /** Semi-latus rectum / focal parameter a (y^2 = 4ax or x^2 = 4ay) */
    a: number;
    orientation: 'horizontal' | 'vertical';
    rotation_deg?: number;
  };
  style?: GeometryStyle;
  label?: string;
  show_focus?: boolean;
  show_directrix?: boolean;
  show_axis?: boolean;
  show_latus_rectum?: boolean;
  visible?: boolean;
}

export interface EllipseObjectSpec {
  id: string;
  type: 'ellipse';
  geometry: {
    center: Point2D;
    a: number;
    b: number;
    rotation_deg?: number;
  };
  style?: GeometryStyle;
  label?: string;
  show_foci?: boolean;
  show_axes?: boolean;
  show_directrices?: boolean;
  visible?: boolean;
}

export interface HyperbolaObjectSpec {
  id: string;
  type: 'hyperbola';
  geometry: {
    center: Point2D;
    a: number;
    b: number;
    orientation: 'horizontal' | 'vertical';
    rotation_deg?: number;
  };
  style?: GeometryStyle;
  label?: string;
  show_foci?: boolean;
  show_asymptotes?: boolean;
  show_directrices?: boolean;
  visible?: boolean;
}

export interface GeneralConicObjectSpec {
  id: string;
  type: 'general_conic';
  geometry: {
    /** Ax^2 + Bxy + Cy^2 + Dx + Ey + F = 0 */
    A: number;
    B: number;
    C: number;
    D: number;
    E: number;
    F: number;
  };
  style?: GeometryStyle;
  label?: string;
  visible?: boolean;
}

export interface ConicTangentNormalObjectSpec {
  id: string;
  type: 'conic_tangent_normal';
  geometry: {
    conic_id: string;
    at_point: Point2D;
  };
  show_tangent?: boolean;
  show_normal?: boolean;
  show_right_angle?: boolean;
  style?: GeometryStyle;
  visible?: boolean;
}

export interface SlopeFieldObjectSpec {
  id: string;
  type: 'slope_field';
  geometry: {
    /** dy/dx = expression in terms of independent & dependent variables (default x, y) */
    expression: string;
    independent_variable?: string;
    dependent_variable?: string;
    x_points?: number;
    y_points?: number;
    segment_length?: number;
  };
  style?: GeometryStyle;
  label?: string;
  visible?: boolean;
}

export type GeometryObjectSpec =
  | CircleObjectSpec
  | PointObjectSpec
  | LineObjectSpec
  | SegmentObjectSpec
  | TangentObjectSpec
  | ChordObjectSpec
  | SecantObjectSpec
  | ArcObjectSpec
  | AngleObjectSpec
  | IntersectionObjectSpec
  | ShadedRegionObjectSpec
  | FunctionGraphObjectSpec
  | CurveTangentObjectSpec
  | CurveNormalObjectSpec
  | CriticalPointObjectSpec
  | IntervalHighlightObjectSpec
  | AreaUnderCurveObjectSpec
  | AngleBetweenCurvesObjectSpec
  | ParabolaObjectSpec
  | EllipseObjectSpec
  | HyperbolaObjectSpec
  | GeneralConicObjectSpec
  | ConicTangentNormalObjectSpec
  | SlopeFieldObjectSpec;

export interface GeometryConstraintSpec {
  type:
    | 'perpendicular'
    | 'tangent_to_circle'
    | 'point_on_circle'
    | 'equal_length'
    | 'diameter'
    | 'collinear';
  object_1: string;
  object_2?: string;
  at?: string;
  tolerance?: number;
}

export interface GeometryDiagramSpec {
  schema_version: '1.0';
  diagram_id: string;
  diagram_metadata: {
    chapter: string;
    topic: string;
    description: string;
    source_pdf?: string;
    source_page?: number;
  };
  canvas: {
    width: number;
    height: number;
    aspect_ratio: string;
    padding?: number;
  };
  coordinate_system: {
    type: 'cartesian';
    origin: Point2D;
    x_min: number;
    x_max: number;
    y_min: number;
    y_max: number;
    equal_axis_scale: boolean;
    show_x_axis: boolean;
    show_y_axis: boolean;
    show_grid: boolean;
    show_ticks?: boolean;
    grid_step?: number;
  };
  objects: GeometryObjectSpec[];
  constraints?: GeometryConstraintSpec[];
  rendering: {
    format: 'svg';
    responsive: boolean;
    preserve_aspect_ratio: boolean;
    theme?: 'dark' | 'light';
  };
}

export interface ValidationIssue {
  level: 'error' | 'warning';
  diagram_id: string;
  object_id?: string;
  code: string;
  message: string;
}

/** Normalized canonical line Ax + By + C = 0 */
export interface CanonicalLine {
  A: number;
  B: number;
  C: number;
}

export interface ResolvedCircle {
  id: string;
  cx: number;
  cy: number;
  r: number;
  equation: string;
  circumference: number;
  style: GeometryStyle;
  label?: string;
  label_position?: LabelPosition;
  visible: boolean;
}

export interface ResolvedPoint {
  id: string;
  x: number;
  y: number;
  style: GeometryStyle;
  label?: string;
  label_position: LabelPosition;
  visible: boolean;
}

export interface ResolvedLine {
  id: string;
  line: CanonicalLine;
  clippedSegment: [Point2D, Point2D] | null;
  style: GeometryStyle;
  label?: string;
  label_position?: LabelPosition;
  visible: boolean;
}

export interface ResolvedSegment {
  id: string;
  from: Point2D;
  to: Point2D;
  length: number;
  midpoint: Point2D;
  style: GeometryStyle;
  label?: string;
  show_length: boolean;
  show_endpoint_markers: boolean;
  visible: boolean;
}

export interface ResolvedArc {
  id: string;
  cx: number;
  cy: number;
  r: number;
  startAngleDeg: number;
  endAngleDeg: number;
  anticlockwise: boolean;
  style: GeometryStyle;
  label?: string;
  visible: boolean;
}

export interface ResolvedAngle {
  id: string;
  vertex: Point2D;
  pointA: Point2D;
  pointB: Point2D;
  radius: number;
  angleDeg: number;
  rightAngle: boolean;
  style: GeometryStyle;
  label?: string;
  visible: boolean;
}

export interface ResolvedShadedRegion {
  id: string;
  polygon?: Point2D[];
  sector?: {
    cx: number;
    cy: number;
    r: number;
    startAngleDeg: number;
    endAngleDeg: number;
    anticlockwise: boolean;
  };
  style: GeometryStyle;
  label?: string;
  visible: boolean;
}

export interface ResolvedCurvePath {
  id: string;
  /** Multiple contiguous branches (split at discontinuities / domain gaps) */
  branches: Point2D[][];
  style: GeometryStyle;
  label?: string;
  visible: boolean;
}

export interface ResolvedGeometryScene {
  spec: GeometryDiagramSpec;
  circles: Map<string, ResolvedCircle>;
  points: Map<string, ResolvedPoint>;
  lines: Map<string, ResolvedLine>;
  segments: Map<string, ResolvedSegment>;
  arcs: Map<string, ResolvedArc>;
  angles: Map<string, ResolvedAngle>;
  shadedRegions: Map<string, ResolvedShadedRegion>;
  curves: Map<string, ResolvedCurvePath>;
  intersections: Map<string, Point2D[]>;
  issues: ValidationIssue[];
  /** Unified coordinate transform (scaleX === scaleY when equal_axis_scale !== false) */
  transform: {
    scale: number;
    scaleX: number;
    scaleY: number;
    originSvgX: number;
    originSvgY: number;
    viewBoxWidth: number;
    viewBoxHeight: number;
    mathMinX: number;
    mathMaxX: number;
    mathMinY: number;
    mathMaxY: number;
  };
}
