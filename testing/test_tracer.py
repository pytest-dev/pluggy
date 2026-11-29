import enum
import os
import pathlib
from unittest.mock import Mock

import pytest

from pluggy import HookimplMarker
from pluggy import HookspecMarker
from pluggy import PluginManager
from pluggy._tracing import TagTracer


hookspec = HookspecMarker("example")
hookimpl = HookimplMarker("example")


@pytest.fixture
def rootlogger() -> TagTracer:
    return TagTracer()


def test_simple(rootlogger: TagTracer) -> None:
    log = rootlogger.get("pytest")
    log("hello")
    out: list[str] = []
    rootlogger.setwriter(out.append)
    log("world")
    assert len(out) == 1
    assert out[0] == "world [pytest]\n"
    sublog = log.get("collection")
    sublog("hello")
    assert out[1] == "hello [pytest:collection]\n"


def test_indent(rootlogger: TagTracer) -> None:
    log = rootlogger.get("1")
    out = []
    log.root.setwriter(lambda arg: out.append(arg))
    log("hello")
    log.root.indent += 1
    log("line1")
    log("line2")
    log.root.indent += 1
    log("line3")
    log("line4")
    log.root.indent -= 1
    log("line5")
    log.root.indent -= 1
    log("last")
    assert len(out) == 7
    names = [x[: x.rfind(" [")] for x in out]
    assert names == [
        "hello",
        "  line1",
        "  line2",
        "    line3",
        "    line4",
        "  line5",
        "last",
    ]


def test_readable_output_dictargs(rootlogger: TagTracer) -> None:
    out = rootlogger._format_message(["test"], [1])
    assert out == "1 [test]\n"

    out2 = rootlogger._format_message(["test"], ["test", {"a": 1}])
    assert out2 == "test [test]\n    a: 1\n"


def test_setprocessor(rootlogger: TagTracer) -> None:
    log = rootlogger.get("1")
    log2 = log.get("2")
    assert log2.tags == tuple("12")
    out = []
    rootlogger.setprocessor(tuple("12"), lambda *args: out.append(args))
    log("not seen")
    log2("seen")
    assert len(out) == 1
    tags, args = out[0]
    assert "1" in tags
    assert "2" in tags
    assert args == ("seen",)
    l2 = []
    rootlogger.setprocessor("1:2", lambda *args: l2.append(args))
    log2("seen")
    tags, args = l2[0]
    assert args == ("seen",)


def test_plugin_tracing(pm: PluginManager) -> None:
    class Api:
        @hookspec
        def hello(self, arg: object) -> None:
            "api hook 1"

    pm.add_hookspecs(Api)
    hook = pm.hook
    test_hc = hook.hello

    class Plugin:
        @hookimpl
        def hello(self, arg):
            return arg + 1

    plugin = Plugin()

    trace_out: list[str] = []
    pm.trace.root.setwriter(trace_out.append)
    pm.register(plugin)
    pm.enable_tracing()

    out = test_hc(arg=3)
    assert out == [4]

    assert trace_out == [
        "  hello [hook]\n      arg: 3\n",
        "  finish hello --> [4] [hook]\n",
    ]


def test_undo_monitoring_keeps_later_monitoring(pm: PluginManager) -> None:
    class Api:
        @hookspec
        def hello(self, arg: object) -> None:
            "api hook 1"

    class Plugin:
        @hookimpl
        def hello(self, arg):
            return arg

    pm.add_hookspecs(Api)
    pm.register(Plugin())
    first: list[str] = []
    second: list[str] = []
    undo_first = pm.add_hookcall_monitoring(
        lambda name, impls, kwargs: first.append(name),
        lambda outcome, name, impls, kwargs: None,
    )
    undo_second = pm.add_hookcall_monitoring(
        lambda name, impls, kwargs: second.append(name),
        lambda outcome, name, impls, kwargs: None,
    )
    undo_first()
    pm.hook.hello(arg=1)
    assert first == []
    assert second == ["hello"]
    undo_second()


def test_dbl_plugin_tracing(pm: PluginManager) -> None:
    class Api:
        @hookspec
        def hello(self, arg: object) -> None:
            "api hook 1"

    pm.add_hookspecs(Api)
    hook = pm.hook
    test_hc = hook.hello

    class Plugin:
        @hookimpl
        def hello(self, arg):
            return arg + 1

        @hookimpl(specname="hello")
        def hello_again(self, arg):
            return arg + 100

    plugin = Plugin()

    trace_out: list[str] = []
    pm.trace.root.setwriter(trace_out.append)
    pm.register(plugin)
    pm.enable_tracing()

    out = test_hc(arg=3)
    assert out == [103, 4]

    assert trace_out == [
        "  hello [hook]\n      arg: 3\n",
        "  finish hello --> [103, 4] [hook]\n",
    ]

    trace_out.clear()
    pm.unregister(plugin)
    out = test_hc(arg=3)
    assert out == []

    assert trace_out == [
        "  hello [hook]\n      arg: 3\n",
        "  finish hello --> [] [hook]\n",
    ]


class FakeStr:
    """Claims to be a str the way a specced Mock does, through ``__class__``."""

    __class__ = property(lambda self: str)

    def __str__(self) -> str:
        return "fake str"


def echo_pm(pm: PluginManager) -> list[str]:
    class Api:
        @hookspec(firstresult=True)
        def echo(self, value: object) -> object:
            "Return the value."

    class Plugin:
        @hookimpl
        def echo(self, value: object) -> object:
            return value

    pm.add_hookspecs(Api)
    pm.register(Plugin())
    trace_out: list[str] = []
    pm.trace.root.setwriter(trace_out.append)
    pm.enable_tracing()
    return trace_out


@pytest.mark.parametrize(
    "value",
    [Mock(spec=str), Mock(spec=dict), FakeStr()],
    ids=["mock-spec-str", "mock-spec-dict", "fake-class-str"],
)
def test_tracing_impostor_value_is_traced_as_itself(
    pm: PluginManager, value: object
) -> None:
    """isinstance() trusts __class__, so impostors once crashed the call (#792)."""
    trace_out = echo_pm(pm)
    assert pm.hook.echo(value=value) is value
    assert trace_out == [
        f"  echo [hook]\n      value: {value}\n",
        f"  finish echo --> {value} [hook]\n",
    ]


def test_tracing_dict_result_is_not_read_as_arguments(pm: PluginManager) -> None:
    trace_out = echo_pm(pm)
    assert pm.hook.echo(value={"a": 1}) == {"a": 1}
    assert trace_out == [
        "  echo [hook]\n      value: {'a': 1}\n",
        "  finish echo --> {'a': 1} [hook]\n",
    ]


def test_broken_str_subclass_value_does_not_raise(rootlogger: TagTracer) -> None:
    class BrokenLines(str):
        def splitlines(self, keepends: bool = False) -> list[str]:
            raise RuntimeError("splitlines is broken")

    out = rootlogger._format_message(["test"], ["test", {"arg": BrokenLines("x")}])
    assert "RuntimeError('splitlines is broken') raised in format()" in out
    assert "BrokenLines object at 0x" in out


class BrokenRepr:
    def __repr__(self) -> str:
        raise RuntimeError("repr is broken")


class BrokenStr:
    def __str__(self) -> str:
        raise RuntimeError("str is broken")


class SurrogateRepr:
    def __repr__(self) -> str:
        return "\ud800"


def test_plain_tokens_stay_bare(rootlogger: TagTracer) -> None:
    """A value that reads unambiguously as itself is not dressed up."""
    out = rootlogger._format_message(["test"], ["call", {"name": "value", "n": 1}])
    assert out == "call [test]\n    name: value\n    n: 1\n"


def test_whitespace_strings_are_quoted(rootlogger: TagTracer) -> None:
    """Quotes show where a value starts and ends once it carries whitespace."""
    out = rootlogger._format_message(["test"], ["call", {"val": " padded "}])
    assert out == "call [test]\n    val: ' padded '\n"


def test_empty_string_is_visible(rootlogger: TagTracer) -> None:
    """An empty value is otherwise indistinguishable from no value at all."""
    out = rootlogger._format_message(["test"], ["call", {"left": "", "right": "x"}])
    assert out == "call [test]\n    left: ''\n    right: x\n"


def test_enum_shows_member_name(rootlogger: TagTracer) -> None:
    class Exit(enum.IntEnum):
        FAILED = 1

    out = rootlogger._format_message(["test"], ["call", {"status": Exit.FAILED}])
    assert out == "call [test]\n    status: <Exit.FAILED: 1>\n"


def test_str_enum_shows_member_name(rootlogger: TagTracer) -> None:
    """A StrEnum member is a str, and its str() is the bare value."""

    class Mode(str, enum.Enum):  # the shape of enum.StrEnum, which 3.10 lacks
        __str__ = str.__str__
        PLAIN = "plain"

    out = rootlogger._format_message(["test"], ["call", {"mode": Mode.PLAIN}])
    assert out == "call [test]\n    mode: <Mode.PLAIN: 'plain'>\n"


def test_pathlike_shows_its_type(rootlogger: TagTracer) -> None:
    """Two arguments printing the same path may well be different types."""
    out = rootlogger._format_message(
        ["test"], ["call", {"p": pathlib.PurePosixPath("/x")}]
    )
    assert out == "call [test]\n    p: PurePosixPath('/x')\n"


def test_multiline_value_is_indented_under_its_key(rootlogger: TagTracer) -> None:
    """A block stays attached to its key instead of escaping to column 0."""
    out = rootlogger._format_message(
        ["test"], ["call", {"expl": "first\nsecond\nthird"}]
    )
    assert out == "call [test]\n    expl:\n      first\n      second\n      third\n"


@pytest.mark.parametrize("value", ["first\rsecond", "first\r\nsecond"])
def test_carriage_return_breaks_the_block(rootlogger: TagTracer, value: str) -> None:
    """Inline, a bare CR returns the cursor and the value overwrites its key."""
    out = rootlogger._format_message(["test"], ["call", {"expl": value}])
    assert out == "call [test]\n    expl:\n      first\n      second\n"


def test_trailing_newline_string_is_quoted(rootlogger: TagTracer) -> None:
    out = rootlogger._format_message(["test"], ["call", {"val": "line\n"}])
    assert out == "call [test]\n    val: 'line\\n'\n"


def test_non_str_with_line_breaks_is_indented(rootlogger: TagTracer) -> None:
    class Report:
        def __str__(self) -> str:
            return "first\rsecond\n"

    out = rootlogger._format_message(["test"], ["call", {"report": Report()}])
    assert out == "call [test]\n    report:\n      first\n      second\n"


def test_dictargs_escape_surrogate_values(rootlogger: TagTracer) -> None:
    out = rootlogger._format_message(["test"], ["test", {"arg": "\ud800"}])
    assert out == "test [test]\n    arg: '\\ud800'\n"
    out.encode()


def test_escape_surrogates_from_repr(rootlogger: TagTracer) -> None:
    """A surrogate coming out of the object's own repr is escaped too."""
    out = rootlogger._format_message(["test"], ["test", {"arg": SurrogateRepr()}])
    assert out == "test [test]\n    arg: \\ud800\n"
    out.encode()


def test_escape_surrogates_in_labels(rootlogger: TagTracer) -> None:
    out = rootlogger._format_message(["test"], ["\ud800"])
    assert out == "\\ud800 [test]\n"
    out.encode()


def test_non_ascii_values_are_kept(rootlogger: TagTracer) -> None:
    """Legible text is not mangled, only lone surrogates are escaped."""
    out = rootlogger._format_message(["test"], ["héllo", {"arg": "wörld"}])
    assert out == "héllo [test]\n    arg: wörld\n"
    out.encode()


def test_broken_repr_value_does_not_raise(rootlogger: TagTracer) -> None:
    out = rootlogger._format_message(["test"], ["test", {"arg": BrokenRepr()}])
    assert "RuntimeError('repr is broken') raised in str()" in out
    assert "BrokenRepr object at 0x" in out
    out.encode()


def test_broken_str_label_does_not_raise(rootlogger: TagTracer) -> None:
    out = rootlogger._format_message(["test"], [BrokenStr()])
    assert "RuntimeError('str is broken') raised in str()" in out
    assert "BrokenStr object at 0x" in out
    out.encode()


def test_keyboard_interrupt_from_str_propagates(rootlogger: TagTracer) -> None:
    """Ctrl-C during a traced call still interrupts, it is not swallowed."""

    class Interrupting:
        def __str__(self) -> str:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        rootlogger._format_message(["test"], ["test", {"arg": Interrupting()}])


def test_broken_exception_repr_falls_back_to_type_name(rootlogger: TagTracer) -> None:
    """The exception explaining the failure may itself be unpresentable."""

    class BadError(Exception):
        def __repr__(self) -> str:
            raise RuntimeError("exception repr is broken")

    class Broken:
        def __str__(self) -> str:
            raise BadError

    out = rootlogger._format_message(["test"], ["test", {"arg": Broken()}])
    assert "<[unpresentable BadError raised in str()] Broken object at 0x" in out


def test_error_from_exception_repr_is_not_rendered(
    rootlogger: TagTracer,
) -> None:
    """Rendering stops at the type name, so a chain of broken reprs cannot escape."""

    class Unpresentable(Exception):
        def __repr__(self) -> str:
            raise ValueError("repr is broken")  # pragma: no cover

        def __str__(self) -> str:
            raise ValueError("str is broken")  # pragma: no cover

    class BadError(Exception):
        def __repr__(self) -> str:
            raise Unpresentable

        def __str__(self) -> str:
            raise Unpresentable  # pragma: no cover

    class Broken:
        def __str__(self) -> str:
            raise BadError

    out = rootlogger._format_message(["test"], ["test", {"arg": Broken()}])
    assert "<[unpresentable BadError raised in str()] Broken object at 0x" in out


def test_keyboard_interrupt_from_exception_repr_propagates(
    rootlogger: TagTracer,
) -> None:
    """Ctrl-C while rendering the failure explanation propagates as well."""

    class InterruptingError(Exception):
        def __repr__(self) -> str:
            raise KeyboardInterrupt

    class Broken:
        def __str__(self) -> str:
            raise InterruptingError

    with pytest.raises(KeyboardInterrupt):
        rootlogger._format_message(["test"], ["test", {"arg": Broken()}])


class BrokenPath(os.PathLike[str]):
    """A path-like whose repr is broken, as in #424 but for a traced path."""

    def __fspath__(self) -> str:
        raise NotImplementedError("the tracer must not resolve the path")

    def __repr__(self) -> str:
        raise RuntimeError("repr is broken")


def test_broken_repr_on_pathlike_does_not_raise(rootlogger: TagTracer) -> None:
    out = rootlogger._format_message(["test"], ["test", {"p": BrokenPath()}])
    assert "RuntimeError('repr is broken') raised in repr()" in out
    assert "BrokenPath object at 0x" in out
    out.encode()


def test_keyboard_interrupt_from_repr_propagates(rootlogger: TagTracer) -> None:
    """Ctrl-C while rendering a value that goes through repr still interrupts."""

    class Interrupting(os.PathLike[str]):
        def __fspath__(self) -> str:
            raise NotImplementedError("the tracer must not resolve the path")

        def __repr__(self) -> str:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        rootlogger._format_message(["test"], ["test", {"p": Interrupting()}])
