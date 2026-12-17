"""Tests for labeled loops: ``outer: for ...``, ``break outer``, ``continue outer``."""

import ast
import textwrap
import unittest
import warnings


def run(coro):
    """Run a coroutine that never really waits for anything."""
    try:
        coro.send(None)
    except StopIteration as exc:
        return exc.value
    raise AssertionError("coroutine did not finish")


async def arange(n):
    for i in range(n):
        yield i


class Recorder:
    """A context manager that records when it is entered and exited."""

    def __init__(self, log, name):
        self.log = log
        self.name = name

    def __enter__(self):
        self.log.append(f"enter {self.name}")

    def __exit__(self, *exc_info):
        self.log.append(f"exit {self.name}")
        assert exc_info == (None, None, None)

    async def __aenter__(self):
        self.__enter__()

    async def __aexit__(self, *exc_info):
        self.__exit__(*exc_info)


class SyntaxTests(unittest.TestCase):

    def parse_one(self, source, **kwargs):
        [node] = ast.parse(textwrap.dedent(source), **kwargs).body
        return node

    def test_label_is_stored(self):
        for header, kind in [
            ("for x in y", ast.For),
            ("while x", ast.While),
            ("async for x in y", ast.AsyncFor),
        ]:
            with self.subTest(header):
                node = self.parse_one(f"outer: {header}:\n  break outer\n  continue outer")
                self.assertIsInstance(node, kind)
                self.assertEqual(node.label, "outer")
                self.assertEqual([stmt.label for stmt in node.body], ["outer", "outer"])

    def test_label_is_optional(self):
        node = self.parse_one("for x in y:\n  break\n  continue")
        self.assertIsNone(node.label)
        self.assertEqual([stmt.label for stmt in node.body], [None, None])

    def test_other_fields_are_kept(self):
        node = self.parse_one("outer: for x in y:  # type: int\n  a\nelse:\n  b",
                              type_comments=True)
        self.assertEqual(node.target.id, "x")
        self.assertEqual(node.iter.id, "y")
        self.assertEqual(node.type_comment, "int")
        self.assertEqual(node.body[0].value.id, "a")
        self.assertEqual(node.orelse[0].value.id, "b")

    def test_position_includes_label(self):
        node = self.parse_one("outer: while x:\n  break outer")
        self.assertEqual((node.lineno, node.col_offset), (1, 0))
        self.assertEqual((node.end_lineno, node.end_col_offset), (2, 13))
        self.assertEqual((node.body[0].col_offset, node.body[0].end_col_offset), (2, 13))

    def test_one_line_loop(self):
        node = self.parse_one("outer: for x in y: break outer")
        self.assertEqual(node.body[0].label, "outer")

    def test_soft_keywords_can_be_labels(self):
        for label in ("match", "case", "type", "lazy", "_"):
            with self.subTest(label):
                node = self.parse_one(f"{label}: for x in y:\n  break {label}")
                self.assertEqual(node.label, label)
                self.assertEqual(node.body[0].label, label)

    def test_annotations_still_parse(self):
        for source in ("outer: int", "outer: int = 1", "outer: x if y else z"):
            with self.subTest(source):
                self.assertIsInstance(self.parse_one(source), ast.AnnAssign)

    def test_name_on_next_line_is_not_a_label(self):
        node = self.parse_one("while x:\n  break\n  outer")
        self.assertIsNone(node.body[0].label)
        self.assertIsInstance(node.body[1], ast.Expr)

    def test_invalid_syntax(self):
        for source in (
            "outer:\nfor x in y: pass",
            "outer: if x: pass",
            "outer: async with x: pass",
            "a: b: for x in y: pass",
            "a.b: for x in y: pass",
            "if: for x in y: pass",
            "while x: break a b",
            "while x: break 'a'",
            "while x: break a.b",
            "while x: continue 2",
        ):
            with self.subTest(source):
                self.assertRaises(SyntaxError, ast.parse, source)

    def test_errors_inside_labeled_loop(self):
        with self.assertRaisesRegex(SyntaxError, "expected ':'"):
            ast.parse("outer: for x in y\n  pass")
        with self.assertRaisesRegex(
                IndentationError, "expected an indented block after 'while' statement on line 1"):
            ast.parse("outer: while x:\npass")

    def test_feature_version(self):
        for source in ("outer: for x in y: pass", "outer: while x: pass",
                       "while x: break outer", "while x: continue outer"):
            with self.subTest(source):
                ast.parse(source, feature_version=(3, 16))
                with self.assertRaisesRegex(SyntaxError, "only supported in Python 3.16"):
                    ast.parse(source, feature_version=(3, 15))

    def test_unparse_round_trip(self):
        source = textwrap.dedent("""\
            outer: for x in y:
                middle: while z:
                    break outer
                else:
                    continue outer

            async def f():
                inner: async for x in y:
                    break inner
                    break
                    continue""")
        self.assertEqual(ast.unparse(ast.parse(source)), source)

    def test_old_constructor_calls_still_work(self):
        name = ast.Name("x", ast.Store())
        self.assertIsNone(ast.For(name, name, [ast.Pass()], [], None).label)
        self.assertIsNone(ast.While(name, [ast.Pass()], []).label)
        self.assertIsNone(ast.Break().label)
        self.assertIsNone(ast.Continue().label)


class BreakTests(unittest.TestCase):

    def test_two_levels(self):
        seen = []
        outer: for i in range(3):
            for j in range(3):
                if (i, j) == (1, 1):
                    break outer
                seen.append((i, j))
        self.assertEqual(seen, [(0, 0), (0, 1), (0, 2), (1, 0)])
        self.assertEqual((i, j), (1, 1))

    def test_middle_of_three(self):
        seen = []
        a: for i in range(2):
            b: for j in range(2):
                c: for k in range(2):
                    seen.append((i, j, k))
                    break b
        self.assertEqual(seen, [(0, 0, 0), (1, 0, 0)])

    def test_innermost_loop_by_name(self):
        seen = []
        for i in range(2):
            inner: for j in range(3):
                break inner
            seen.append((i, j))
        self.assertEqual(seen, [(0, 0), (1, 0)])

    def test_while_loops(self):
        n = 0
        outer: while True:
            while True:
                n += 1
                if n == 5:
                    break outer
        self.assertEqual(n, 5)

    def test_mixed_loops(self):
        n = 0
        outer: while True:
            for i in range(10):
                while True:
                    n += 1
                    if i == 3:
                        break outer
                    break
        self.assertEqual((i, n), (3, 4))

    def test_skips_else_of_every_loop_left(self):
        log = []
        outer: for i in range(2):
            for j in range(2):
                break outer
            else:
                log.append("inner else")
        else:
            log.append("outer else")
        self.assertEqual(log, [])

    def test_break_from_inner_else(self):
        log = []
        outer: for i in range(3):
            for j in range(2):
                pass
            else:
                log.append(i)
                break outer
        else:
            log.append("outer else")
        self.assertEqual(log, [0])

    def test_label_does_not_touch_variables(self):
        x = "unchanged"
        x: for i in range(2):
            for j in range(2):
                break x
        self.assertEqual(x, "unchanged")

        def f():
            only_a_label: for i in range(1):
                break only_a_label
            return locals()
        self.assertEqual(f(), {"i": 0})

    def test_separate_loops_can_share_a_label(self):
        seen = []
        outer: for i in range(3):
            for j in range(3):
                break outer
        seen.append((i, j))
        outer: for i in range(5, 8):
            for j in range(5, 8):
                break outer
        seen.append((i, j))
        self.assertEqual(seen, [(0, 0), (5, 5)])

    def test_same_label_in_nested_function(self):
        def f():
            outer: for i in range(3):
                for j in range(3):
                    break outer
            return i
        outer: for i in range(3):
            def g():
                outer: for k in range(3):
                    for _ in range(3):
                        break outer
                return k
            for j in range(3):
                break outer
        self.assertEqual((f(), g(), i), (0, 0, 0))

    def test_runs_with_and_finally(self):
        log = []
        outer: for i in range(3):
            with Recorder(log, "a"):
                for j in range(3):
                    try:
                        with Recorder(log, "b"):
                            break outer
                    finally:
                        log.append("finally")
        self.assertEqual(log, ["enter a", "enter b", "exit b", "finally", "exit a"])

    def test_leaves_except_handler(self):
        outer: for i in range(3):
            for j in range(3):
                try:
                    1 / 0
                except ZeroDivisionError as exc:
                    break outer
        self.assertNotIn("exc", locals())
        import sys
        self.assertIsNone(sys.exception())

    def test_break_in_finally_body_of_outer_jump(self):
        # The jump to 'a' runs a finally block that has a labeled loop of its own.
        log = []
        a: for i in range(3):
            try:
                for j in range(3):
                    break a
            finally:
                b: for k in range(3):
                    for m in range(3):
                        break b
                log.append((i, j, k, m))
        self.assertEqual(log, [(0, 0, 0, 0)])

    def test_iterators_are_released(self):
        closed = []

        def numbers(name):
            try:
                yield from range(3)
            finally:
                closed.append(name)

        outer: for i in numbers("outer"):
            for j in numbers("middle"):
                for k in numbers("inner"):
                    break outer
        import gc
        gc.collect()
        self.assertEqual(sorted(closed), ["inner", "middle", "outer"])

    def test_in_generator(self):
        def pairs():
            outer: for i in range(3):
                for j in range(3):
                    if i + j == 3:
                        break outer
                    yield i, j
        self.assertEqual(list(pairs()), [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1)])

    def test_async_for(self):
        async def f(log):
            outer: async for i in arange(3):
                async with Recorder(log, "cm"):
                    async for j in arange(3):
                        for k in range(3):
                            if j == 1:
                                break outer
            return i, j, k
        log = []
        self.assertEqual(run(f(log)), (0, 1, 0))
        self.assertEqual(log, ["enter cm", "exit cm"])

    def test_in_class_and_module(self):
        source = textwrap.dedent("""\
            outer: for i in range(3):
                for j in range(3):
                    break outer
            """)
        ns = {}
        exec(source, ns)
        self.assertEqual((ns["i"], ns["j"]), (0, 0))
        self.assertNotIn("outer", ns)

        class C:
            outer: for i in range(3):
                for j in range(3):
                    break outer
        self.assertEqual((C.i, C.j), (0, 0))
        self.assertNotHasAttr(C, "outer")


class ContinueTests(unittest.TestCase):

    def test_two_levels(self):
        seen = []
        outer: for i in range(3):
            for j in range(3):
                if j == 1:
                    continue outer
                seen.append((i, j))
            seen.append("not reached")
        self.assertEqual(seen, [(0, 0), (1, 0), (2, 0)])

    def test_outer_else_still_runs(self):
        log = []
        outer: for i in range(2):
            for j in range(2):
                continue outer
            else:
                log.append("inner else")
        else:
            log.append("outer else")
        self.assertEqual(log, ["outer else"])

    def test_while_rechecks_condition(self):
        n = 0
        outer: while n < 4:
            n += 1
            while True:
                continue outer
        self.assertEqual(n, 4)

    def test_middle_of_three(self):
        seen = []
        for i in range(2):
            b: for j in range(2):
                for k in range(2):
                    seen.append((i, j, k))
                    continue b
        self.assertEqual(seen, [(0, 0, 0), (0, 1, 0), (1, 0, 0), (1, 1, 0)])

    def test_runs_with_and_finally_every_round(self):
        log = []
        outer: for i in range(2):
            with Recorder(log, i):
                for j in range(2):
                    try:
                        continue outer
                    finally:
                        log.append("finally")
        self.assertEqual(log, ["enter 0", "finally", "exit 0",
                               "enter 1", "finally", "exit 1"])

    def test_async_for(self):
        async def f():
            seen = []
            outer: async for i in arange(3):
                async for j in arange(3):
                    seen.append((i, j))
                    continue outer
            return seen
        self.assertEqual(run(f()), [(0, 0), (1, 0), (2, 0)])


class ErrorTests(unittest.TestCase):

    def check(self, source, message, lineno):
        with self.assertRaises(SyntaxError) as cm:
            compile(textwrap.dedent(source), "<test>", "exec")
        self.assertEqual(cm.exception.msg, message)
        self.assertEqual(cm.exception.lineno, lineno)

    def test_unknown_label(self):
        for keyword in ("break", "continue"):
            with self.subTest(keyword):
                self.check(f"""\
                    outer: for x in y:
                        for z in x:
                            {keyword} outr
                    """, "no enclosing loop is labeled 'outr'", 3)

    def test_label_outside_any_loop(self):
        self.check("break outer", "no enclosing loop is labeled 'outer'", 1)
        self.check("continue outer", "no enclosing loop is labeled 'outer'", 1)

    def test_loop_already_finished(self):
        self.check("""\
            outer: for x in y:
                pass
            for x in y:
                break outer
            """, "no enclosing loop is labeled 'outer'", 4)

    def test_own_else_is_outside_the_loop(self):
        self.check("""\
            outer: for x in y:
                pass
            else:
                break outer
            """, "no enclosing loop is labeled 'outer'", 4)

    def test_not_visible_in_nested_scope(self):
        for header in ("def f():", "class C:", "async def f():"):
            with self.subTest(header):
                self.check(f"""\
                    outer: for x in y:
                        {header}
                            for z in x:
                                break outer
                    """, "no enclosing loop is labeled 'outer'", 4)

    def test_nested_loops_cannot_share_a_label(self):
        for header in ("for z in x", "while x"):
            with self.subTest(header):
                self.check(f"""\
                    outer: for x in y:
                        for w in x:
                            outer: {header}:
                                pass
                    """, "label 'outer' is already used by an enclosing loop", 3)

    def test_label_reused_in_else(self):
        compile("outer: for x in y: pass\nelse:\n  outer: for x in y: break outer",
                "<test>", "exec")

    def test_cannot_leave_except_star(self):
        self.check("""\
            outer: for x in y:
                try:
                    pass
                except* ValueError:
                    for z in x:
                        break outer
            """, "'break', 'continue' and 'return' cannot appear in an except* block", 6)

    def test_plain_errors_unchanged(self):
        self.check("break", "'break' outside loop", 1)
        self.check("continue", "'continue' not properly in loop", 1)


class FinallyWarningTests(unittest.TestCase):
    """PEP 765: warn when a jump leaves a 'finally' block."""

    def warnings_for(self, source):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            compile(textwrap.dedent(source), "<test>", "exec")
        return [(str(w.message), w.lineno) for w in caught]

    def test_jump_out_of_finally_from_inner_loop(self):
        for keyword in ("break", "continue"):
            with self.subTest(keyword):
                self.assertEqual(self.warnings_for(f"""\
                    outer: for x in y:
                        try:
                            pass
                        finally:
                            for z in x:
                                {keyword} outer
                    """), [(f"'{keyword}' in a 'finally' block", 6)])

    def test_jump_that_stays_inside_finally(self):
        self.assertEqual(self.warnings_for("""\
            try:
                pass
            finally:
                outer: for x in y:
                    for z in x:
                        break outer
            """), [])


if __name__ == "__main__":
    unittest.main()
