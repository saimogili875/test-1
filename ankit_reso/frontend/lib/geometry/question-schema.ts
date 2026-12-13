import type { GeometryDiagramSpec, ValidationIssue } from './types';

export type QuestionTypeV2 = 'single_correct' | 'multiple_correct' | 'numerical';
export type DifficultyV2 = 'easy' | 'medium' | 'hard';

export interface QuestionDiagramRef {
  diagram_id: string;
  diagram_type: 'geometry' | 'image';
  render_mode: 'svg' | 'image';
  placement?: 'question' | 'solution';
  asset_path?: string;
  source_page?: number;
}

export interface QuestionSolutionStep {
  step: number;
  text: string;
}

export interface QuestionV2 {
  schema_version: '2.0';
  question_id: string;
  metadata: {
    subject: string;
    chapter: string;
    topic?: string;
    course?: string;
    batch?: string;
    difficulty: DifficultyV2;
    question_type: QuestionTypeV2;
    source_pdf?: string;
    source_page?: number | null;
    source_question_number?: string;
  };
  mathematics?: {
    function_ids?: string[];
    derivative_required?: boolean;
    diagram_ids?: string[];
  };
  content: {
    question_text: string;
    options?: Record<string, string>;
    numerical?: {
      exact_value?: number | string;
      lower_bound?: number;
      upper_bound?: number;
    };
  };
  answer: {
    correct_options?: string[];
    numerical_answer?: number | string;
    answer_source: 'original_pdf' | 'verified_manual';
    verification_status: 'verified' | 'discrepancy' | 'needs_review';
  };
  solution: {
    steps: QuestionSolutionStep[];
    final_answer?: string;
  };
  diagrams: QuestionDiagramRef[];
  validation: {
    json_valid: boolean;
    latex_valid: boolean;
    diagram_valid: boolean;
    mathematics_verified: boolean;
  };
}

export interface QuestionValidationResult {
  valid: boolean;
  errors: string[];
  warnings: string[];
  latexIssues: string[];
  diagramIssues: ValidationIssue[];
}

/**
 * Validates KaTeX/LaTeX delimiters ($...$ and $$...$$) and balanced braces.
 */
export function validateLatexString(input: string, fieldLabel: string): string[] {
  const issues: string[] = [];
  if (!input) return issues;

  // Check balanced $$ blocks
  const blockMatches = input.match(/\$\$/g);
  if (blockMatches && blockMatches.length % 2 !== 0) {
    issues.push(`${fieldLabel}: Unclosed display math delimiter ($$).`);
  }

  // Strip $$...$$ blocks before checking single $ delimiters
  const withoutBlocks = input.replace(/\$\$[\s\S]*?\$\$/g, ' ');
  let singleCount = 0;
  for (let i = 0; i < withoutBlocks.length; i++) {
    if (withoutBlocks[i] === '$' && (i === 0 || withoutBlocks[i - 1] !== '\\')) {
      singleCount++;
    }
  }
  if (singleCount % 2 !== 0) {
    issues.push(`${fieldLabel}: Unclosed inline math delimiter ($).`);
  }

  // Check balanced curly braces inside math segments
  const mathRegex = /\$\$([\s\S]*?)\$\$|\$((?:\\.|[^$\n])+)\$/g;
  let m: RegExpExecArray | null;
  while ((m = mathRegex.exec(input)) !== null) {
    const expr = m[1] ?? m[2] ?? '';
    let depth = 0;
    for (let i = 0; i < expr.length; i++) {
      if (expr[i] === '\\') {
        i++; // skip escaped character
        continue;
      }
      if (expr[i] === '{') depth++;
      else if (expr[i] === '}') depth--;
      if (depth < 0) {
        issues.push(`${fieldLabel}: Extra closing brace '}' in math expression "${expr.slice(0, 40)}".`);
        break;
      }
    }
    if (depth > 0) {
      issues.push(`${fieldLabel}: Unclosed '{' in math expression "${expr.slice(0, 40)}".`);
    }
  }

  return issues;
}

export function validateQuestionV2(
  q: QuestionV2,
  diagramMap?: Map<string, GeometryDiagramSpec>
): QuestionValidationResult {
  const errors: string[] = [];
  const warnings: string[] = [];
  const latexIssues: string[] = [];
  const diagramIssues: ValidationIssue[] = [];

  if (q.schema_version !== '2.0') {
    errors.push(`Unsupported schema_version "${String(q.schema_version)}"; expected "2.0".`);
  }
  if (!q.question_id || !q.question_id.trim()) {
    errors.push('question_id is required.');
  }
  if (!q.metadata?.subject || !q.metadata?.chapter) {
    errors.push('metadata.subject and metadata.chapter are required.');
  }
  if (!['single_correct', 'multiple_correct', 'numerical'].includes(q.metadata?.question_type)) {
    errors.push(`Invalid metadata.question_type: "${String(q.metadata?.question_type)}".`);
  }
  if (!q.content?.question_text?.trim()) {
    errors.push('content.question_text cannot be empty.');
  } else {
    latexIssues.push(...validateLatexString(q.content.question_text, `${q.question_id}.question_text`));
  }

  if (q.metadata?.question_type === 'numerical') {
    if (
      q.answer?.numerical_answer === undefined &&
      q.content?.numerical?.exact_value === undefined &&
      q.content?.numerical?.lower_bound === undefined
    ) {
      errors.push(`${q.question_id}: Numerical question must define an answer or numerical bounds.`);
    }
  } else {
    const opts = q.content?.options || {};
    const keys = Object.keys(opts);
    if (keys.length < 2) {
      errors.push(`${q.question_id}: MCQ requires at least 2 options.`);
    }
    for (const k of keys) {
      latexIssues.push(...validateLatexString(opts[k], `${q.question_id}.options.${k}`));
    }
    const correct = q.answer?.correct_options || [];
    if (q.metadata?.question_type === 'single_correct' && correct.length !== 1) {
      errors.push(`${q.question_id}: single_correct must have exactly 1 correct option.`);
    }
    if (q.metadata?.question_type === 'multiple_correct' && correct.length < 1) {
      errors.push(`${q.question_id}: multiple_correct must have at least 1 correct option.`);
    }
    for (const c of correct) {
      if (!opts[c]) {
        errors.push(`${q.question_id}: correct option "${c}" does not exist in content.options.`);
      }
    }
  }

  for (const step of q.solution?.steps || []) {
    latexIssues.push(...validateLatexString(step.text, `${q.question_id}.solution.step_${step.step}`));
  }

  if (diagramMap) {
    for (const ref of q.diagrams || []) {
      if (ref.diagram_type === 'geometry' && !diagramMap.has(ref.diagram_id)) {
        diagramIssues.push({
          level: 'error',
          diagram_id: ref.diagram_id,
          code: 'MISSING_DIAGRAM_REFERENCE',
          message: `Question ${q.question_id} references unknown geometry diagram "${ref.diagram_id}".`,
        });
      }
    }
  }

  return {
    valid: errors.length === 0 && latexIssues.length === 0 && diagramIssues.filter((d) => d.level === 'error').length === 0,
    errors,
    warnings,
    latexIssues,
    diagramIssues,
  };
}

/**
 * Converts a QuestionV2 record into a backward-compatible payload for the existing
 * AdeptEduverse QuestionFormModal / AdminQuestionSerializer API without modifying DB schema.
 */
export function toLegacyQuestionText(q: QuestionV2): {
  question_text: string;
  solution_text: string;
  question_type: 'SINGLE' | 'MULTIPLE' | 'NUMERICAL';
  difficulty: 'EASY' | 'MEDIUM' | 'HARD';
  options: Array<{ option_text: string; is_correct: boolean }>;
} {
  const qDiagrams = (q.diagrams || []).filter((d) => (d.placement || 'question') === 'question');
  const sDiagrams = (q.diagrams || []).filter((d) => d.placement === 'solution');

  const qTokens = qDiagrams
    .filter((d) => d.diagram_type === 'geometry')
    .map((d) => `[[diagram:${d.diagram_id}]]`)
    .join('\n');

  const sTokens = sDiagrams
    .filter((d) => d.diagram_type === 'geometry')
    .map((d) => `[[diagram:${d.diagram_id}]]`)
    .join('\n');

  const question_text = qTokens
    ? `${q.content.question_text.trim()}\n\n${qTokens}`
    : q.content.question_text.trim();

  const stepLines = (q.solution?.steps || []).map((s) => `${s.step}. ${s.text}`).join('\n');
  const solution_text = sTokens ? `${stepLines}\n\n${sTokens}` : stepLines;

  const typeMap: Record<QuestionTypeV2, 'SINGLE' | 'MULTIPLE' | 'NUMERICAL'> = {
    single_correct: 'SINGLE',
    multiple_correct: 'MULTIPLE',
    numerical: 'NUMERICAL',
  };
  const diffMap: Record<DifficultyV2, 'EASY' | 'MEDIUM' | 'HARD'> = {
    easy: 'EASY',
    medium: 'MEDIUM',
    hard: 'HARD',
  };

  const correctSet = new Set(q.answer.correct_options || []);
  const options =
    q.metadata.question_type === 'numerical'
      ? []
      : Object.entries(q.content.options || {}).map(([key, text]) => ({
          option_text: text,
          is_correct: correctSet.has(key),
        }));

  return {
    question_text,
    solution_text,
    question_type: typeMap[q.metadata.question_type],
    difficulty: diffMap[q.metadata.difficulty],
    options,
  };
}
