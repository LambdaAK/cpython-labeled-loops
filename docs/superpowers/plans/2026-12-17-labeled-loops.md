# Labeled Loops Implementation Plan

**Goal:** `break NAME` and `continue NAME` target an enclosing loop labeled `NAME: for/while ...`.

**Architecture:** The parser stores an optional `label` on loop, break and continue nodes.
The compiler keeps each loop's label in its frame block (`fb_datum`, unused for loops today)
and unwinds to the matching one. No new bytecode.

**Tech Stack:** C, CPython's PEG grammar and ASDL, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-17-labeled-loops-design.md`

## Global Constraints

- Error text exactly as in the spec's table.
- New `label` fields go last, so existing positional `ast` calls keep working.
- Generated files are only changed by `make regen-ast regen-pegen`.

## Review Focus

- `x: int` and `x: int = 1` still parse as annotations.
- A label with the same name as a variable, or a soft keyword such as `match`.
- A jump that crosses `with`, `finally`, `except ... as` and inner iterators in one go.
- `break outer` inside a loop that is itself inside a `finally`.
- `break` and a name on the next line stay two statements.

Each has a test in the task that owns the code.

## Task 1: Syntax

**Files:** `Parser/Python.asdl`, `Grammar/python.gram`, `Parser/action_helpers.c`,
`Parser/pegen.h`, `Lib/_ast_unparse.py`, test `Lib/test/test_labeled_loops.py`

**Produces:** `label` (`identifier?`) on `For`, `AsyncFor`, `While`, `Break`, `Continue`;
`stmt_ty _PyPegen_labeled_loop(Parser *p, expr_ty label, stmt_ty loop, EXTRA)`

- [ ] Write `SyntaxTests`: labels land on each node, positions start at the label, annotations
      are unchanged, `feature_version` is checked, and `ast.unparse` round-trips. See them fail.
- [ ] Add the fields, the `labeled_loop` rule and the helper. Regenerate and build.
- [ ] See them pass. Commit.

## Task 2: Jumps

**Files:** `Python/codegen.c`, `Python/compile.c`, `Include/internal/pycore_compile.h`

**Produces:** `_PyCompile_FBlockInfo *_PyCompile_FindLabeledLoop(compiler *c, identifier label)`

- [ ] Write `BreakTests` and `ContinueTests`: two and three levels, `while`, `async for`,
      `else`, `with`, `finally`, `except ... as`, generators. See them fail.
- [ ] Store the label in `fb_datum` and make unwinding stop only at the matching loop.
- [ ] See them pass. Commit.

## Task 3: Errors and warnings

**Files:** `Python/codegen.c`, `Python/ast_preprocess.c`

- [ ] Write `ErrorTests`: both messages, nested functions and classes, a loop's own `else`,
      `except*`, and the PEP 765 warning. See them fail.
- [ ] Add the checks. See them pass. Commit.

## Task 4: Docs and the full suite

**Files:** `Doc/reference/compound_stmts.rst`, `Doc/reference/simple_stmts.rst`,
`Doc/library/ast.rst`, `Lib/test/test_ast/data/ast_repr.txt`

- [ ] Document the syntax, refresh the `ast` repr snapshot, and run the full suite.
- [ ] Compare with the baseline from commit `ce751b0`. Commit.
