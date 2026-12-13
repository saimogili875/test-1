# AdeptEduverse Application of Derivatives (AOD) — Question JSON & Graph Engine Report

## 1. Existing System & Chapter Mapping
- **Website Chapter Mapping**: `Dropper` → `Mathematics` → **`Application of Derivative`** (singular, matching the live Syllabus Library). Original PDF titles (`Application of Derivatives exercise.pdf`) are preserved strictly in `metadata.source_pdf`.
- **Backward Compatibility**: All existing database models (`Question`, `QuestionOption`), serializers (`AdminQuestionSerializer`), and student/admin KaTeX rendering (`<MathText />` + `<GeometryDiagram />`) remain intact with zero schema or API contract modifications.

## 2. Schemas & Safe Expression Architecture
1. **AOD Question JSON v2.0 (`frontend/lib/geometry/question-schema.ts`)**:
   - Supports `metadata.source_question_number`, `mathematics: { function_ids, derivative_required, diagram_ids }`, `content`, `answer`, `solution.steps`, and `validation`.
2. **Mathematical Expression JSON (`frontend/lib/geometry/expression-schema.ts`)**:
   - Declarative `MathExpressionSpec` supporting explicit, parametric, piecewise, and implicit functions, `derivative`, `second_derivative`, `evaluation`, `tangent`, and `normal`.
   - Validated numerically via `validateMathExpressionSpec()` using the safe parser.
3. **Safe Mathematical Expression Parser (`frontend/lib/geometry/expr-parser.ts`)**:
   - Pure TypeScript recursive-descent parser and AST evaluator (**zero `eval()` or `new Function()`**).
   - Supports arithmetic, right-associative `^`, implicit multiplication, constants (`pi`, `e`), trig/inverse-trig/hyperbolic/log/exp/root/abs functions, and central-difference numerical differentiation (`numericalDerivative`, `numericalSecondDerivative`).
4. **Unified Geometry & Calculus Graph Engine (`frontend/lib/geometry/types.ts`, `engine.ts`, `svg-renderer.ts`)**:
   - Extends the Circle geometry engine rather than duplicating it.
   - Supports `function_graph` (with discontinuity splitting), `curve_tangent`, `curve_normal` (including zero/undefined tangent slopes), `critical_point` (`local_max`, `local_min`, `stationary`, `inflection`), `interval_highlight` (`increasing`, `decreasing`, `constant`), `area_under_curve`, and `angle_between_curves`.

## 3. 20-Question AOD Processing Plan (Pending Owner Approval)
1. Visually inspect both `Application of Derivatives exercise.pdf` (primary authority) and `Application_of_Derivatives_Selected_20_Questions.pdf`.
2. Extract Q1–Q10 (`single_correct`, `easy`), Q11–Q15 (`numerical`, `medium`), and Q16–Q20 (`multiple_correct`, `medium`) with exact wording, options, and source answer keys.
3. Independently solve all 20 questions, show full 3–4 step KaTeX derivations, and flag any source discrepancies or unclear OCR symbols without silently altering them.
4. Generate Question JSON v2.0, Expression JSON (where applicable), and Graph JSON (only for questions where visualization genuinely helps, e.g., Q1, Q2, Q3, Q4, Q5, Q9, Q11, Q12, Q14, Q15).
5. Validate all JSON, LaTeX, expressions, and graphs before generating Admin and Student previews.
