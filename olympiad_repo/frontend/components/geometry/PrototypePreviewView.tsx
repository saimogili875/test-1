'use client';

import React, { useMemo, useState } from 'react';
import { CheckCircle2, AlertTriangle, ChevronDown, ChevronUp, Code2, Eye } from 'lucide-react';
import { MathText } from '@/components/ui/math-text';
import { GeometryDiagram } from '@/components/ui/geometry-diagram';
import { GEOMETRY_DIAGRAM_REGISTRY } from '@/lib/geometry/registry';
import { resolveGeometryDiagram } from '@/lib/geometry/engine';
import { validateQuestionV2, type QuestionV2 } from '@/lib/geometry/question-schema';

const PROTOTYPE_QUESTIONS: QuestionV2[] = [
  {
    schema_version: '2.0',
    question_id: 'PROTO-Q1',
    metadata: {
      subject: 'Mathematics',
      chapter: 'Circle',
      topic: 'Centre and Radius',
      difficulty: 'easy',
      question_type: 'single_correct',
    },
    content: {
      question_text:
        'A circle $C$ has centre $O(0,0)$ and passes through the point $P(2.8, 2.1)$. Find the radius $OP$ of the circle.\n\n[[diagram:PROTO-CIRCLE-01]]',
      options: {
        A: '$2.5$',
        B: '$3.5$',
        C: '$4.0$',
        D: '$4.5$',
      },
    },
    answer: {
      correct_options: ['B'],
      answer_source: 'verified_manual',
      verification_status: 'verified',
    },
    solution: {
      steps: [
        { step: 1, text: 'The radius is the distance from the centre $O(0,0)$ to $P(2.8, 2.1)$.' },
        { step: 2, text: 'Using the distance formula: $r = \\sqrt{(2.8 - 0)^2 + (2.1 - 0)^2} = \\sqrt{7.84 + 4.41} = \\sqrt{12.25} = 3.5$.' },
      ],
      final_answer: '3.5',
    },
    diagrams: [{ diagram_id: 'PROTO-CIRCLE-01', diagram_type: 'geometry', render_mode: 'svg', placement: 'question' }],
    validation: { json_valid: true, latex_valid: true, diagram_valid: true, mathematics_verified: true },
  },
  {
    schema_version: '2.0',
    question_id: 'PROTO-Q2',
    metadata: {
      subject: 'Mathematics',
      chapter: 'Circle',
      topic: 'Tangent to a Circle',
      difficulty: 'easy',
      question_type: 'single_correct',
    },
    content: {
      question_text:
        'A tangent is drawn to the circle $x^2 + y^2 = 9$ at the point $P(1.8, 2.4)$. What is the angle between the radius $OP$ and the tangent at $P$?\n\n[[diagram:PROTO-CIRCLE-02]]',
      options: {
        A: '$45^\\circ$',
        B: '$60^\\circ$',
        C: '$90^\\circ$',
        D: '$120^\\circ$',
      },
    },
    answer: {
      correct_options: ['C'],
      answer_source: 'verified_manual',
      verification_status: 'verified',
    },
    solution: {
      steps: [
        { step: 1, text: 'At the point of tangency $P(x_1, y_1)$, the tangent to $x^2 + y^2 = r^2$ is $xx_1 + yy_1 = r^2$.' },
        { step: 2, text: 'The radius $OP$ is along $(x_1, y_1)$, which is normal to the tangent, so $\\angle OPT = 90^\\circ$.' },
      ],
      final_answer: '90°',
    },
    diagrams: [{ diagram_id: 'PROTO-CIRCLE-02', diagram_type: 'geometry', render_mode: 'svg', placement: 'question' }],
    validation: { json_valid: true, latex_valid: true, diagram_valid: true, mathematics_verified: true },
  },
  {
    schema_version: '2.0',
    question_id: 'PROTO-Q3',
    metadata: {
      subject: 'Mathematics',
      chapter: 'Circle',
      topic: 'Chord and Perpendicular Bisector',
      difficulty: 'medium',
      question_type: 'single_correct',
    },
    content: {
      question_text:
        'For a circle of radius $4$ centred at $O(0,0)$, chord $AB$ joins $A(-3.2, 2.4)$ and $B(3.2, 2.4)$. Find the perpendicular distance $OM$ from the centre $O$ to the chord $AB$.\n\n[[diagram:PROTO-CIRCLE-03]]',
      options: {
        A: '$1.8$',
        B: '$2.4$',
        C: '$3.2$',
        D: '$4.0$',
      },
    },
    answer: {
      correct_options: ['B'],
      answer_source: 'verified_manual',
      verification_status: 'verified',
    },
    solution: {
      steps: [
        { step: 1, text: 'The midpoint $M$ of chord $AB$ is $\\left(\\frac{-3.2 + 3.2}{2}, \\frac{2.4 + 2.4}{2}\\right) = (0, 2.4)$.' },
        { step: 2, text: 'Since $OM \\perp AB$, the perpendicular distance is $OM = 2.4$.' },
      ],
      final_answer: '2.4',
    },
    diagrams: [{ diagram_id: 'PROTO-CIRCLE-03', diagram_type: 'geometry', render_mode: 'svg', placement: 'question' }],
    validation: { json_valid: true, latex_valid: true, diagram_valid: true, mathematics_verified: true },
  },
  {
    schema_version: '2.0',
    question_id: 'PROTO-Q4',
    metadata: {
      subject: 'Mathematics',
      chapter: 'Circle',
      topic: 'Secant Intersection',
      difficulty: 'medium',
      question_type: 'single_correct',
    },
    content: {
      question_text:
        'The line $y = 0.75x + 1$ intersects the circle $x^2 + y^2 = 12.25$ at two distinct points $P$ and $Q$. Which statement is true about the line?\n\n[[diagram:PROTO-CIRCLE-04]]',
      options: {
        A: 'It is a tangent to the circle',
        B: 'It is a secant intersecting at $P$ and $Q$',
        C: 'It does not intersect the circle',
        D: 'It passes through the origin',
      },
    },
    answer: {
      correct_options: ['B'],
      answer_source: 'verified_manual',
      verification_status: 'verified',
    },
    solution: {
      steps: [
        { step: 1, text: 'Distance from $O(0,0)$ to $0.75x - y + 1 = 0$ is $d = \\frac{|1|}{\\sqrt{0.75^2 + 1^2}} = \\frac{1}{1.25} = 0.8$.' },
        { step: 2, text: 'Since $d = 0.8 < r = 3.5$, the line is a secant intersecting the circle at two distinct points $P$ and $Q$.' },
      ],
      final_answer: 'B',
    },
    diagrams: [{ diagram_id: 'PROTO-CIRCLE-04', diagram_type: 'geometry', render_mode: 'svg', placement: 'question' }],
    validation: { json_valid: true, latex_valid: true, diagram_valid: true, mathematics_verified: true },
  },
  {
    schema_version: '2.0',
    question_id: 'PROTO-Q5',
    metadata: {
      subject: 'Mathematics',
      chapter: 'Circle',
      topic: 'Intersecting Circles',
      difficulty: 'medium',
      question_type: 'single_correct',
    },
    content: {
      question_text:
        'Circle $C_1$ has centre $O_1(-1, 0)$ and radius $3$, and circle $C_2$ has centre $O_2(2.5, 0)$ and radius $2.5$. They intersect at $A$ and $B$. Find the distance between their centres $O_1O_2$.\n\n[[diagram:PROTO-CIRCLE-05]]',
      options: {
        A: '$2.5$',
        B: '$3.0$',
        C: '$3.5$',
        D: '$5.5$',
      },
    },
    answer: {
      correct_options: ['C'],
      answer_source: 'verified_manual',
      verification_status: 'verified',
    },
    solution: {
      steps: [
        { step: 1, text: 'The distance between centres $O_1(-1, 0)$ and $O_2(2.5, 0)$ is $d = |2.5 - (-1)| = 3.5$.' },
        { step: 2, text: 'Since $|r_1 - r_2| = 0.5 < d = 3.5 < r_1 + r_2 = 5.5$, the circles intersect at two real points $A$ and $B$.' },
      ],
      final_answer: '3.5',
    },
    diagrams: [{ diagram_id: 'PROTO-CIRCLE-05', diagram_type: 'geometry', render_mode: 'svg', placement: 'question' }],
    validation: { json_valid: true, latex_valid: true, diagram_valid: true, mathematics_verified: true },
  },
];

export function PrototypePreviewView({ initialMode = 'student' }: { initialMode?: 'admin' | 'student' }) {
  const [mode, setMode] = useState<'admin' | 'student'>(initialMode);
  const [openSolutions, setOpenSolutions] = useState<Record<string, boolean>>({});
  const [openJson, setOpenJson] = useState<Record<string, boolean>>({});

  const results = useMemo(() => {
    return PROTOTYPE_QUESTIONS.map((q) => {
      const diagId = q.diagrams[0]?.diagram_id;
      const spec = diagId ? GEOMETRY_DIAGRAM_REGISTRY.get(diagId) : undefined;
      const scene = spec ? resolveGeometryDiagram(spec) : null;
      const qValidation = validateQuestionV2(q, GEOMETRY_DIAGRAM_REGISTRY);
      const diagErrors = scene ? scene.issues.filter((i) => i.level === 'error') : [];
      return {
        q,
        diagId,
        spec,
        scene,
        qValidation,
        diagErrors,
      };
    });
  }, []);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 p-4 sm:p-8">
      <div className="max-w-5xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-800 pb-5">
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-sky-400">
              AdeptEduverse Mathematical Geometry Engine
            </p>
            <h1 className="text-2xl font-bold text-white mt-1">
              Circle Chapter — 5 Prototype Diagrams ({mode === 'admin' ? 'Admin Preview' : 'Student View'})
            </h1>
          </div>

          <div className="inline-flex rounded-xl bg-slate-900 p-1 border border-slate-800 self-start">
            <button
              type="button"
              onClick={() => setMode('admin')}
              className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors ${
                mode === 'admin' ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Eye className="w-3.5 h-3.5" />
              Admin Preview
            </button>
            <button
              type="button"
              onClick={() => setMode('student')}
              className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors ${
                mode === 'student' ? 'bg-emerald-600 text-white' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <CheckCircle2 className="w-3.5 h-3.5" />
              Student View
            </button>
          </div>
        </div>

        <div className="space-y-6">
          {results.map(({ q, diagId, spec, scene, qValidation, diagErrors }, idx) => {
            const isValid = qValidation.valid && diagErrors.length === 0;
            const solOpen = Boolean(openSolutions[q.question_id]);
            const jsonOpen = Boolean(openJson[q.question_id]);
            const solutionText = q.solution.steps.map((s) => `${s.step}. ${s.text}`).join('\n');

            return (
              <div
                key={q.question_id}
                className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-4 shadow-lg"
                data-proto-card={diagId}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="px-2.5 py-0.5 rounded-md bg-sky-500/15 border border-sky-500/30 text-sky-300 text-xs font-bold">
                      TEST {idx + 1} · {diagId}
                    </span>
                    <span className="text-xs text-slate-400">{spec?.diagram_metadata.topic}</span>
                  </div>

                  {mode === 'admin' && (
                    <div className="flex items-center gap-2">
                      {isValid ? (
                        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-xs font-semibold">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          Validated ({scene?.circles.size ?? 0} circles, {scene?.points.size ?? 0} pts,{' '}
                          {spec?.constraints?.length ?? 0} constraints)
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-rose-500/15 border border-rose-500/30 text-rose-300 text-xs font-semibold">
                          <AlertTriangle className="w-3.5 h-3.5" />
                          Validation Failed
                        </span>
                      )}
                      <button
                        type="button"
                        onClick={() => setOpenJson((prev) => ({ ...prev, [q.question_id]: !prev[q.question_id] }))}
                        className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-300 flex items-center gap-1"
                      >
                        <Code2 className="w-3.5 h-3.5" />
                        {jsonOpen ? 'Hide JSON' : 'Geometry JSON'}
                      </button>
                    </div>
                  )}
                </div>

                {/* Question Text + Inline SVG Diagram via MathText */}
                <div className="text-sm sm:text-base text-slate-100 leading-relaxed bg-slate-950/70 p-4 rounded-xl border border-slate-800">
                  <MathText content={q.content.question_text} />
                </div>

                {/* Options */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {Object.entries(q.content.options || {}).map(([key, val]) => {
                    const isCorrect = q.answer.correct_options?.includes(key);
                    const highlightCorrect = mode === 'admin' && isCorrect;
                    return (
                      <div
                        key={key}
                        className={`p-3 rounded-xl border text-xs sm:text-sm flex items-center gap-3 ${
                          highlightCorrect
                            ? 'bg-emerald-500/10 border-emerald-500/40 text-emerald-200 font-semibold'
                            : 'bg-slate-950/60 border-slate-800 text-slate-200'
                        }`}
                      >
                        <span
                          className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold shrink-0 ${
                            highlightCorrect ? 'bg-emerald-500 text-white' : 'bg-slate-800 text-slate-400'
                          }`}
                        >
                          {key}
                        </span>
                        <div className="flex-1 min-w-0">
                          <MathText content={val} inline />
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Expandable Solution */}
                <div>
                  <button
                    type="button"
                    onClick={() => setOpenSolutions((prev) => ({ ...prev, [q.question_id]: !prev[q.question_id] }))}
                    className="text-xs font-semibold text-sky-400 hover:text-sky-300 flex items-center gap-1"
                  >
                    {solOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    {solOpen ? 'Hide Solution' : 'View Solution & Explanation'}
                  </button>
                  {solOpen && (
                    <div className="mt-2 p-4 rounded-xl bg-slate-950 border border-slate-800 text-xs sm:text-sm text-slate-300 leading-relaxed">
                      <MathText content={solutionText} />
                    </div>
                  )}
                </div>

                {/* Admin Geometry JSON Inspector */}
                {mode === 'admin' && jsonOpen && spec && (
                  <pre className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-[11px] font-mono text-slate-300 overflow-x-auto max-h-72">
                    {JSON.stringify(spec, null, 2)}
                  </pre>
                )}

                {/* Direct GeometryDiagram fallback check (hidden unless needed) */}
                {!spec && <GeometryDiagram diagramId={diagId} />}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
