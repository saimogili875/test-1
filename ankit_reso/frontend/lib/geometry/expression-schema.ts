import { evaluateMathAst, numericalDerivative, parseMathExpression } from './expr-parser';

export interface MathExpressionPiece {
  domain: [number, number];
  expression: string;
}

export interface MathExpressionSpec {
  expression_id: string;
  function: {
    type?: 'explicit' | 'parametric' | 'piecewise' | 'implicit';
    variable: string;
    expression?: string;
    x_expression?: string;
    y_expression?: string;
    pieces?: MathExpressionPiece[];
    domain?: [number, number];
  };
  derivative?: {
    order: number;
    expression: string;
  };
  second_derivative?: {
    expression: string;
  };
  evaluation?: {
    at_x: number;
    function_value: number;
    derivative_value?: number;
    second_derivative_value?: number;
  };
  tangent?: {
    point: [number, number];
    slope: number | null;
    equation: string;
  };
  normal?: {
    point: [number, number];
    slope: number | null;
    equation: string;
  };
}

export interface ExpressionValidationResult {
  expression_id: string;
  valid: boolean;
  errors: string[];
}

export function validateMathExpressionSpec(spec: MathExpressionSpec): ExpressionValidationResult {
  const errors: string[] = [];
  const varName = spec.function?.variable || 'x';

  if (!spec.expression_id) {
    errors.push('expression_id is required.');
  }

  let fnAst: ReturnType<typeof parseMathExpression> | null = null;
  if (spec.function?.type === 'parametric') {
    try {
      if (!spec.function.x_expression || !spec.function.y_expression) {
        errors.push(`${spec.expression_id}: Parametric function requires x_expression and y_expression.`);
      } else {
        parseMathExpression(spec.function.x_expression);
        parseMathExpression(spec.function.y_expression);
      }
    } catch (e) {
      errors.push(`${spec.expression_id}: ${(e as Error).message}`);
    }
  } else if (spec.function?.type === 'piecewise') {
    for (const p of spec.function.pieces || []) {
      try {
        parseMathExpression(p.expression);
      } catch (e) {
        errors.push(`${spec.expression_id}: ${(e as Error).message}`);
      }
    }
  } else {
    try {
      if (!spec.function?.expression) {
        errors.push(`${spec.expression_id}: function.expression is required.`);
      } else {
        fnAst = parseMathExpression(spec.function.expression);
      }
    } catch (e) {
      errors.push(`${spec.expression_id}: ${(e as Error).message}`);
    }
  }

  let derivAst: ReturnType<typeof parseMathExpression> | null = null;
  if (spec.derivative?.expression) {
    try {
      derivAst = parseMathExpression(spec.derivative.expression);
    } catch (e) {
      errors.push(`${spec.expression_id} derivative: ${(e as Error).message}`);
    }
  }

  // Numerical cross-check at evaluation.at_x
  if (fnAst && spec.evaluation) {
    const { at_x, function_value, derivative_value } = spec.evaluation;
    const calcY = evaluateMathAst(fnAst, { [varName]: at_x });
    if (!Number.isFinite(calcY) || Math.abs(calcY - function_value) > 1e-3) {
      errors.push(
        `${spec.expression_id}: f(${at_x}) evaluated to ${calcY}, expected ${function_value}.`
      );
    }
    if (derivative_value !== undefined) {
      const calcDy = numericalDerivative(fnAst, varName, at_x);
      if (!Number.isFinite(calcDy) || Math.abs(calcDy - derivative_value) > 1e-2) {
        errors.push(
          `${spec.expression_id}: f'(${at_x}) numerically evaluated to ${calcDy}, expected ${derivative_value}.`
        );
      }
      if (derivAst) {
        const symDy = evaluateMathAst(derivAst, { [varName]: at_x });
        if (!Number.isFinite(symDy) || Math.abs(symDy - derivative_value) > 1e-3) {
          errors.push(
            `${spec.expression_id}: derivative expression "${spec.derivative?.expression}" at ${at_x} evaluated to ${symDy}, expected ${derivative_value}.`
          );
        }
      }
    }
  }

  // Cross-check tangent & normal if present
  if (fnAst && spec.tangent) {
    const [tx, ty] = spec.tangent.point;
    const calcY = evaluateMathAst(fnAst, { [varName]: tx });
    if (Math.abs(calcY - ty) > 1e-3) {
      errors.push(`${spec.expression_id}: Tangent point (${tx}, ${ty}) is not on curve (f(${tx})=${calcY}).`);
    }
    if (spec.tangent.slope !== null) {
      const calcSlope = numericalDerivative(fnAst, varName, tx);
      if (Math.abs(calcSlope - spec.tangent.slope) > 1e-2) {
        errors.push(
          `${spec.expression_id}: Tangent slope at x=${tx} is ${calcSlope.toFixed(4)}, expected ${spec.tangent.slope}.`
        );
      }
    }
  }

  if (spec.tangent && spec.normal) {
    const mT = spec.tangent.slope;
    const mN = spec.normal.slope;
    if (mT !== null && mN !== null) {
      if (Math.abs(mT * mN + 1) > 1e-2) {
        errors.push(`${spec.expression_id}: Normal slope ${mN} is not perpendicular to tangent slope ${mT}.`);
      }
    }
  }

  return {
    expression_id: spec.expression_id,
    valid: errors.length === 0,
    errors,
  };
}
