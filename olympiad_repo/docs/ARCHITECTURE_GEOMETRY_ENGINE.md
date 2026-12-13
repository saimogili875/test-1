# AdeptEduverse Mathematical Question & Geometry Engine — Architecture Report

## 1. Existing System Inspection Summary
- **Database (`backend/apps/questions/models.py`)**: `Question` stores `question_text`, `question_image_url`, `solution_text`, `solution_image_url`, `difficulty`, `question_type` (`SINGLE` | `MULTIPLE` | `NUMERICAL`), `numerical_lower_bound`, `numerical_upper_bound`, and `QuestionOption` stores `option_text`, `image_url`, `is_correct`. No database schema changes are required.
- **API (`backend/apps/adminpanel/serializers.py`, `backend/apps/questions/views.py`)**: `AdminQuestionSerializer` and `DPPQuestionsView` / `DPPSubmitView` pass `question_text`, `solution_text`, and image URLs directly. Existing API contracts remain 100% intact.
- **KaTeX & Frontend Rendering (`frontend/components/ui/math-text.tsx`)**: All admin (`QuestionFormModal.tsx`, `QuestionList.tsx`) and student (`tests/[id]/attempt/page.tsx`, `tests/[id]/result/page.tsx`) interfaces render math and images through `<MathText />` using `katex` (`$...$` and `$$...$$`).
- **Backward-Compatible Integration**: `<MathText />` now parses `[[diagram:DIAGRAM_ID]]` tokens and renders `<GeometryDiagram />` inline with SVG output, so every admin and student surface shares one rendering pipeline without breaking existing questions.

## 2. Implemented Architecture
1. **Question JSON v2.0 (`frontend/lib/geometry/question-schema.ts`)**: Structured schema (`metadata`, `content`, `answer`, `solution.steps`, `diagrams`, `validation`), LaTeX delimiter/brace validator (`validateLatexString`), and legacy mapper (`toLegacyQuestionText`).
2. **Geometry JSON v1.0 (`frontend/lib/geometry/types.ts`)**: Chapter-agnostic declarative schema supporting `circle` (centre-radius & general equation $x^2+y^2+2gx+2fy+c=0$), `point`, `line` (general, slope-intercept, two-point, vertical, horizontal), `segment`, `tangent` (at point & from external point), `chord`, `secant`, `arc`, `angle`, `intersection` (line-line, circle-line, circle-circle), `shaded_region`, and mathematical `constraints`.
3. **Geometry Calculation Engine (`frontend/lib/geometry/math.ts`, `engine.ts`)**: Separates pure mathematical computation and constraint verification from SVG drawing, enforcing equal-axis scaling (`equal_axis_scale: true`) so circles never distort into ellipses.
4. **SVG Renderer (`frontend/lib/geometry/svg-renderer.ts`)**: Produces responsive, aspect-ratio-preserved SVG diagrams with grid, axes, arrows, right-angle markers, and non-clipped labels.
5. **UI Components & Preview Routes**:
   - `frontend/components/ui/geometry-diagram.tsx`
   - `frontend/components/ui/math-text.tsx`
   - `frontend/components/geometry/PrototypePreviewView.tsx`
   - `frontend/app/geometry-preview/page.tsx` (Student test view)
   - `frontend/app/admin/(panel)/geometry-preview/page.tsx` (Admin preview)

## 3. Circle Chapter Processing Plan (Pending Owner Approval)
1. Inspect the Circle PDF visually page-by-page (no OCR-only assumptions).
2. Classify each question: **Workflow A** (preserve original PDF diagram image as an asset when complex/illustrative) vs. **Workflow B** (construct exact Geometry JSON v1.0 + SVG when mathematically specified) vs. text-only.
3. Independently solve every question, preserve printed source answer keys, and flag any discrepancies.
4. Generate Question JSON v2.0 + Geometry JSON v1.0, run automated validation (`validateQuestionV2` + `resolveGeometryDiagram`), and generate Admin + Student previews before any database writes.
