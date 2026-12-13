/**
 * Safe recursive-descent mathematical expression parser & AST evaluator.
 * Never uses eval(), new Function(), or dynamic code execution.
 */

export type MathAstNode =
  | { type: 'number'; value: number }
  | { type: 'variable'; name: string }
  | { type: 'unary'; op: '+' | '-'; arg: MathAstNode }
  | { type: 'binary'; op: '+' | '-' | '*' | '/' | '^'; left: MathAstNode; right: MathAstNode }
  | { type: 'call'; fn: string; args: MathAstNode[] };

interface Token {
  type: 'number' | 'ident' | 'op' | 'lparen' | 'rparen' | 'comma';
  value: string;
}

const CONSTANTS: Record<string, number> = {
  pi: Math.PI,
  e: Math.E,
};

const FUNCTIONS: Record<string, (...args: number[]) => number> = {
  sin: (x) => Math.sin(x),
  cos: (x) => Math.cos(x),
  tan: (x) => {
    const c = Math.cos(x);
    return Math.abs(c) < 1e-12 ? NaN : Math.sin(x) / c;
  },
  cot: (x) => {
    const s = Math.sin(x);
    return Math.abs(s) < 1e-12 ? NaN : Math.cos(x) / s;
  },
  sec: (x) => {
    const c = Math.cos(x);
    return Math.abs(c) < 1e-12 ? NaN : 1 / c;
  },
  csc: (x) => {
    const s = Math.sin(x);
    return Math.abs(s) < 1e-12 ? NaN : 1 / s;
  },
  asin: (x) => (x < -1 || x > 1 ? NaN : Math.asin(x)),
  acos: (x) => (x < -1 || x > 1 ? NaN : Math.acos(x)),
  atan: (x) => Math.atan(x),
  sinh: (x) => Math.sinh(x),
  cosh: (x) => Math.cosh(x),
  tanh: (x) => Math.tanh(x),
  sqrt: (x) => (x < 0 ? NaN : Math.sqrt(x)),
  cbrt: (x) => Math.cbrt(x),
  abs: (x) => Math.abs(x),
  ln: (x) => (x <= 0 ? NaN : Math.log(x)),
  log: (x) => (x <= 0 ? NaN : Math.log10(x)),
  exp: (x) => Math.exp(x),
  floor: (x) => Math.floor(x),
  ceil: (x) => Math.ceil(x),
  min: (...args) => Math.min(...args),
  max: (...args) => Math.max(...args),
};

export function tokenizeMathExpr(input: string): Token[] {
  const tokens: Token[] = [];
  let i = 0;
  const s = input.trim();

  while (i < s.length) {
    const ch = s[i];
    if (/\s/.test(ch)) {
      i++;
      continue;
    }
    if (/[0-9.]/.test(ch)) {
      let numStr = '';
      let dotCount = 0;
      while (i < s.length && /[0-9.]/.test(s[i])) {
        if (s[i] === '.') dotCount++;
        if (dotCount > 1) throw new Error(`Invalid number literal near "${numStr}"`);
        numStr += s[i++];
      }
      if (numStr === '.') throw new Error('Unexpected "." in expression');
      tokens.push({ type: 'number', value: numStr });
      continue;
    }
    if (/[a-zA-Z_]/.test(ch)) {
      let ident = '';
      while (i < s.length && /[a-zA-Z0-9_]/.test(s[i])) {
        ident += s[i++];
      }
      tokens.push({ type: 'ident', value: ident });
      continue;
    }
    if ('+-*/^'.includes(ch)) {
      tokens.push({ type: 'op', value: ch });
      i++;
      continue;
    }
    if (ch === '(') {
      tokens.push({ type: 'lparen', value: '(' });
      i++;
      continue;
    }
    if (ch === ')') {
      tokens.push({ type: 'rparen', value: ')' });
      i++;
      continue;
    }
    if (ch === ',') {
      tokens.push({ type: 'comma', value: ',' });
      i++;
      continue;
    }
    throw new Error(`Unsupported character "${ch}" in expression "${input}"`);
  }

  // Insert implicit multiplication tokens:
  // 2x -> 2*x, 2(x+1) -> 2*(x+1), x(x+1) -> x*(x+1), (x+1)(x-1) -> (x+1)*(x-1), )x -> )*x
  const withImplicit: Token[] = [];
  for (let idx = 0; idx < tokens.length; idx++) {
    const curr = tokens[idx];
    const prev = withImplicit[withImplicit.length - 1];
    if (prev) {
      const prevEndsValue =
        prev.type === 'number' ||
        prev.type === 'rparen' ||
        (prev.type === 'ident' && !(prev.value.toLowerCase() in FUNCTIONS && curr.type === 'lparen'));
      const currStartsValue = curr.type === 'ident' || curr.type === 'lparen' || curr.type === 'number';
      if (prevEndsValue && currStartsValue) {
        withImplicit.push({ type: 'op', value: '*' });
      }
    }
    withImplicit.push(curr);
  }

  return withImplicit;
}

export function parseMathExpression(input: string): MathAstNode {
  if (!input || !input.trim()) {
    throw new Error('Empty mathematical expression.');
  }
  const tokens = tokenizeMathExpr(input);
  let pos = 0;

  const peek = () => tokens[pos];
  const consume = () => tokens[pos++];

  function parseAddSub(): MathAstNode {
    let node = parseMulDiv();
    while (peek()?.type === 'op' && (peek()!.value === '+' || peek()!.value === '-')) {
      const op = consume().value as '+' | '-';
      const right = parseMulDiv();
      node = { type: 'binary', op, left: node, right };
    }
    return node;
  }

  function parseMulDiv(): MathAstNode {
    let node = parseUnary();
    while (peek()?.type === 'op' && (peek()!.value === '*' || peek()!.value === '/')) {
      const op = consume().value as '*' | '/';
      const right = parseUnary();
      node = { type: 'binary', op, left: node, right };
    }
    return node;
  }

  function parseUnary(): MathAstNode {
    if (peek()?.type === 'op' && (peek()!.value === '+' || peek()!.value === '-')) {
      const op = consume().value as '+' | '-';
      return { type: 'unary', op, arg: parseUnary() };
    }
    return parsePower();
  }

  function parsePower(): MathAstNode {
    const base = parsePrimary();
    if (peek()?.type === 'op' && peek()!.value === '^') {
      consume();
      // Right-associative: 2^3^2 = 2^(3^2), and -x^2 is handled as -(x^2) since unary wraps power
      const exponent = parseUnary();
      return { type: 'binary', op: '^', left: base, right: exponent };
    }
    return base;
  }

  function parsePrimary(): MathAstNode {
    const tok = peek();
    if (!tok) throw new Error(`Unexpected end of expression "${input}".`);

    if (tok.type === 'number') {
      consume();
      return { type: 'number', value: parseFloat(tok.value) };
    }

    if (tok.type === 'ident') {
      consume();
      const lower = tok.value.toLowerCase();
      if (peek()?.type === 'lparen') {
        if (!(lower in FUNCTIONS)) {
          throw new Error(`Unknown function "${tok.value}" in expression "${input}".`);
        }
        consume(); // '('
        const args: MathAstNode[] = [];
        if (peek()?.type !== 'rparen') {
          args.push(parseAddSub());
          while (peek()?.type === 'comma') {
            consume();
            args.push(parseAddSub());
          }
        }
        if (peek()?.type !== 'rparen') {
          throw new Error(`Expected closing ")" after arguments to "${tok.value}".`);
        }
        consume();
        return { type: 'call', fn: lower, args };
      }
      if (lower in CONSTANTS) {
        return { type: 'number', value: CONSTANTS[lower] };
      }
      return { type: 'variable', name: tok.value };
    }

    if (tok.type === 'lparen') {
      consume();
      const inner = parseAddSub();
      if (peek()?.type !== 'rparen') {
        throw new Error(`Unclosed "(" in expression "${input}".`);
      }
      consume();
      return inner;
    }

    throw new Error(`Unexpected token "${tok.value}" in expression "${input}".`);
  }

  const ast = parseAddSub();
  if (pos < tokens.length) {
    throw new Error(`Unexpected trailing token "${tokens[pos].value}" in expression "${input}".`);
  }
  return ast;
}

export function evaluateMathAst(ast: MathAstNode, vars: Record<string, number>): number {
  switch (ast.type) {
    case 'number':
      return ast.value;
    case 'variable': {
      if (!(ast.name in vars)) {
        throw new Error(`Undefined variable "${ast.name}".`);
      }
      return vars[ast.name];
    }
    case 'unary': {
      const v = evaluateMathAst(ast.arg, vars);
      return ast.op === '-' ? -v : v;
    }
    case 'binary': {
      const l = evaluateMathAst(ast.left, vars);
      const r = evaluateMathAst(ast.right, vars);
      switch (ast.op) {
        case '+':
          return l + r;
        case '-':
          return l - r;
        case '*':
          return l * r;
        case '/':
          return Math.abs(r) < 1e-12 ? NaN : l / r;
        case '^': {
          // Handle odd roots of negative numbers if exponent is simple fraction? Standard Math.pow returns NaN for non-integer fractional powers of negatives.
          return Math.pow(l, r);
        }
      }
    }
    case 'call': {
      const fn = FUNCTIONS[ast.fn];
      if (!fn) throw new Error(`Unsupported function "${ast.fn}".`);
      const args = ast.args.map((a) => evaluateMathAst(a, vars));
      return fn(...args);
    }
  }
}

export function numericalDerivative(
  ast: MathAstNode,
  variable: string,
  x: number,
  h = 1e-5
): number {
  const fPlus = evaluateMathAst(ast, { [variable]: x + h });
  const fMinus = evaluateMathAst(ast, { [variable]: x - h });
  if (!Number.isFinite(fPlus) || !Number.isFinite(fMinus)) return NaN;
  return (fPlus - fMinus) / (2 * h);
}

export function numericalSecondDerivative(
  ast: MathAstNode,
  variable: string,
  x: number,
  h = 1e-4
): number {
  const fPlus = evaluateMathAst(ast, { [variable]: x + h });
  const f0 = evaluateMathAst(ast, { [variable]: x });
  const fMinus = evaluateMathAst(ast, { [variable]: x - h });
  if (!Number.isFinite(fPlus) || !Number.isFinite(f0) || !Number.isFinite(fMinus)) return NaN;
  return (fPlus - 2 * f0 + fMinus) / (h * h);
}
