import { evaluateMathAst, numericalDerivative, parseMathExpression } from './expr-parser';

export type DEMethod =
  | 'separation_of_variables'
  | 'homogeneous_substitution'
  | 'integrating_factor'
  | 'exact_equation'
  | 'reduction_of_order'
  | 'auxiliary_equation'
  | 'other';

export interface DifferentialEquationSpec {
  expression_id: string;
  differential_equation: {
    independent_variable: string;
    dependent_variable: string;
    order: number;
    degree?: number | null;
    /** For first-order dy/dx = rhs_expression */
    rhs_expression?: string;
    equation_latex: string;
    domain_restrictions?: string;
  };
  initial_conditions?: {
    x0: number;
    y0: number;
    derivatives?: number[];
  };
  solution: {
    general_solution?: string;
    particular_solution?: string;
    integration_constants?: string[];
    complementary_function?: string;
    particular_integral?: string;
  };
  method: DEMethod;
}

export interface DEValidationResult {
  expression_id: string;
  valid: boolean;
  errors: string[];
}

/**
 * Validates a DifferentialEquationSpec safely using the recursive-descent AST parser.
 * For first-order equations with rhs_expression and particular_solution y(x),
 * verifies numerically at sample points that y'(x) ≈ f(x, y(x)) and y(x0) ≈ y0.
 */
export function validateDifferentialEquationSpec(spec: DifferentialEquationSpec): DEValidationResult {
  const errors: string[] = [];
  const xVar = spec.differential_equation?.independent_variable || 'x';
  const yVar = spec.differential_equation?.dependent_variable || 'y';

  if (!spec.expression_id) {
    errors.push('expression_id is required.');
  }
  if (!spec.differential_equation?.order || spec.differential_equation.order < 1) {
    errors.push(`${spec.expression_id}: derivative order must be >= 1.`);
  }

  let rhsAst: ReturnType<typeof parseMathExpression> | null = null;
  if (spec.differential_equation?.rhs_expression) {
    try {
      rhsAst = parseMathExpression(spec.differential_equation.rhs_expression);
    } catch (e) {
      errors.push(`${spec.expression_id} rhs_expression: ${(e as Error).message}`);
    }
  }

  let partAst: ReturnType<typeof parseMathExpression> | null = null;
  if (spec.solution?.particular_solution) {
    try {
      partAst = parseMathExpression(spec.solution.particular_solution);
    } catch (e) {
      errors.push(`${spec.expression_id} particular_solution: ${(e as Error).message}`);
    }
  }

  // Verify initial condition y(x0) = y0
  if (partAst && spec.initial_conditions) {
    const { x0, y0 } = spec.initial_conditions;
    const calcY0 = evaluateMathAst(partAst, { [xVar]: x0 });
    if (!Number.isFinite(calcY0) || Math.abs(calcY0 - y0) > 1e-3) {
      errors.push(
        `${spec.expression_id}: particular_solution(${x0}) = ${calcY0}, expected initial condition y(${x0}) = ${y0}.`
      );
    }
  }

  // Verify dy/dx = f(x, y) at test points
  if (rhsAst && partAst && spec.differential_equation.order === 1) {
    const testX = spec.initial_conditions ? spec.initial_conditions.x0 + 0.5 : 0.5;
    const yVal = evaluateMathAst(partAst, { [xVar]: testX });
    const dyVal = numericalDerivative(partAst, xVar, testX);
    const rhsVal = evaluateMathAst(rhsAst, { [xVar]: testX, [yVar]: yVal });
    if (Number.isFinite(dyVal) && Number.isFinite(rhsVal)) {
      if (Math.abs(dyVal - rhsVal) > 1e-2) {
        errors.push(
          `${spec.expression_id}: dy/dx at ${xVar}=${testX} is ${dyVal.toFixed(4)}, but rhs f(${xVar},${yVar}) is ${rhsVal.toFixed(4)}.`
        );
      }
    }
  }

  return {
    expression_id: spec.expression_id,
    valid: errors.length === 0,
    errors,
  };
}
