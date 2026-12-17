# Labeled loops

## Intent

Let `break` and `continue` target an outer loop by name, as Rust, Java and Go do.
Today Python needs a flag variable or an extra function for this.

```python
outer: for row in grid:
    for cell in row:
        if cell == target:
            break outer
```

This is a personal fork. PEP 3136 proposed the same idea in 2007 and was rejected, so
there is no plan to submit it upstream.

## Behavior

- A label goes before `for`, `while` or `async for`, on the same line.
- `break NAME` leaves the loop with that label. `continue NAME` starts its next round.
- Plain `break` and `continue` are unchanged.
- Every `with`, `finally` and `except ... as` block that is jumped out of still cleans up.
- `break NAME` skips the `else` of the loop it leaves, and of every loop inside it.
- A label is not a variable. It never clashes with one, and it creates no name at run time.
- Separate loops may reuse a label. Nested loops may not.
- A label is not visible inside a nested function or class.

| Mistake | SyntaxError |
|---|---|
| No such label | `no enclosing loop is labeled 'outr'` |
| Nested loops share a label | `label 'outer' is already used by an enclosing loop` |

As with plain `break` (PEP 765), jumping out of a `finally` block gives a SyntaxWarning.
`ast.parse(..., feature_version=(3, 15))` rejects labels.

## Non-goals

Labels on `if`, `with` or other blocks, `break` with a value, and new bytecode.

## Approaches

1. **`outer: for x in xs:`** (chosen). Matches Rust, Java and Go, and is a syntax error today.
2. **`for x in xs as outer:`** Rejected: it reads as if `outer` holds `xs`.
3. **`break 2`** Rejected: it breaks silently when someone adds or removes a loop.

## How it works

The compiler keeps a stack of the blocks it is inside. `break` pops that stack, emitting
cleanup for each block, until it meets a loop. A labeled `break` keeps going until it
meets the loop with the right label. `return` already unwinds through loops this way.
