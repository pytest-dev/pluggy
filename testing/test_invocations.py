from collections.abc import Iterator
from functools import partial
from typing import Any

import pytest

from pluggy import HookimplMarker
from pluggy import HookspecMarker
from pluggy import PluginManager
from pluggy import PluginValidationError


hookspec = HookspecMarker("example")
hookimpl = HookimplMarker("example")


def test_argmismatch(pm: PluginManager) -> None:
    class Api:
        @hookspec
        def hello(self, arg):
            "api hook 1"

    pm.add_hookspecs(Api)

    class Plugin:
        @hookimpl
        def hello(self, argwrong):
            pass

    with pytest.raises(PluginValidationError) as exc:
        pm.register(Plugin())

    assert "argwrong" in str(exc.value)


def test_only_kwargs(pm: PluginManager) -> None:
    class Api:
        @hookspec
        def hello(self, arg):
            "api hook 1"

    pm.add_hookspecs(Api)
    with pytest.raises(TypeError) as exc:
        pm.hook.hello(3)  # type: ignore[call-arg]

    message = "__call__() takes 1 positional argument but 2 were given"
    assert message in str(exc.value)


def test_opt_in_args(pm: PluginManager) -> None:
    """Verify that two hookimpls with mutex args can serve
    under the same spec.
    """

    class Api:
        @hookspec
        def hello(self, arg1, arg2, common_arg):
            "api hook 1"

    class Plugin1:
        @hookimpl
        def hello(self, arg1, common_arg):
            return arg1 + common_arg

    class Plugin2:
        @hookimpl
        def hello(self, arg2, common_arg):
            return arg2 + common_arg

    pm.add_hookspecs(Api)
    pm.register(Plugin1())
    pm.register(Plugin2())

    results = pm.hook.hello(arg1=1, arg2=2, common_arg=0)
    assert results == [2, 1]


def test_call_order(pm: PluginManager) -> None:
    class Api:
        @hookspec
        def hello(self, arg):
            "api hook 1"

    pm.add_hookspecs(Api)

    class Plugin1:
        @hookimpl
        def hello(self, arg):
            return 1

    class Plugin2:
        @hookimpl
        def hello(self, arg):
            return 2

    class Plugin3:
        @hookimpl
        def hello(self, arg):
            return 3

    class Plugin4:
        @hookimpl(hookwrapper=True)
        def hello(self, arg):
            assert arg == 0
            outcome = yield
            assert outcome.get_result() == [3, 2, 1]
            assert outcome.exception is None
            assert outcome.excinfo is None

    class Plugin5:
        @hookimpl(wrapper=True)
        def hello(self, arg):
            assert arg == 0
            result = yield
            assert result == [3, 2, 1]
            return result

    pm.register(Plugin1())
    pm.register(Plugin2())
    pm.register(Plugin3())
    pm.register(Plugin4())  # hookwrapper should get same list result
    pm.register(Plugin5())  # hookwrapper should get same list result
    res = pm.hook.hello(arg=0)
    assert res == [3, 2, 1]


def test_firstresult_definition(pm: PluginManager) -> None:
    class Api:
        @hookspec(firstresult=True)
        def hello(self, arg):
            "api hook 1"

    pm.add_hookspecs(Api)

    class Plugin1:
        @hookimpl
        def hello(self, arg):
            return arg + 1  # pragma: no cover

    class Plugin2:
        @hookimpl
        def hello(self, arg):
            return arg - 1

    class Plugin3:
        @hookimpl
        def hello(self, arg):
            return None

    class Plugin4:
        @hookimpl(wrapper=True)
        def hello(self, arg):
            assert arg == 3
            outcome = yield
            assert outcome == 2
            return outcome

    class Plugin5:
        @hookimpl(hookwrapper=True)
        def hello(self, arg):
            assert arg == 3
            outcome = yield
            assert outcome.get_result() == 2

    pm.register(Plugin1())  # discarded - not the last registered plugin
    pm.register(Plugin2())  # used as result
    pm.register(Plugin3())  # None result is ignored
    pm.register(Plugin4())  # wrapper should get same non-list result
    pm.register(Plugin5())  # hookwrapper should get same non-list result
    res = pm.hook.hello(arg=3)
    assert res == 2


def test_firstresult_force_result_hookwrapper(pm: PluginManager) -> None:
    """Verify forcing a result in a wrapper."""

    class Api:
        @hookspec(firstresult=True)
        def hello(self, arg):
            "api hook 1"

    pm.add_hookspecs(Api)

    class Plugin1:
        @hookimpl
        def hello(self, arg):
            return arg + 1

    class Plugin2:
        @hookimpl(hookwrapper=True)
        def hello(self, arg):
            assert arg == 3
            outcome = yield
            assert outcome.get_result() == 4
            outcome.force_result(0)

    class Plugin3:
        @hookimpl
        def hello(self, arg):
            return None

    pm.register(Plugin1())
    pm.register(Plugin2())  # wrapper
    pm.register(Plugin3())  # ignored since returns None
    res = pm.hook.hello(arg=3)
    assert res == 0  # this result is forced and not a list


def test_firstresult_force_result(pm: PluginManager) -> None:
    """Verify forcing a result in a wrapper."""

    class Api:
        @hookspec(firstresult=True)
        def hello(self, arg):
            "api hook 1"

    pm.add_hookspecs(Api)

    class Plugin1:
        @hookimpl
        def hello(self, arg):
            return arg + 1

    class Plugin2:
        @hookimpl(wrapper=True)
        def hello(self, arg):
            assert arg == 3
            outcome = yield
            assert outcome == 4
            return 0

    class Plugin3:
        @hookimpl
        def hello(self, arg):
            return None

    pm.register(Plugin1())
    pm.register(Plugin2())  # wrapper
    pm.register(Plugin3())  # ignored since returns None
    res = pm.hook.hello(arg=3)
    assert res == 0  # this result is forced and not a list


def test_firstresult_returns_none(pm: PluginManager) -> None:
    """If None results are returned by underlying implementations ensure
    the multi-call loop returns a None value.
    """

    class Api:
        @hookspec(firstresult=True)
        def hello(self, arg):
            "api hook 1"

    pm.add_hookspecs(Api)

    class Plugin1:
        @hookimpl
        def hello(self, arg):
            return None

    pm.register(Plugin1())
    res = pm.hook.hello(arg=3)
    assert res is None


def test_firstresult_no_plugin(pm: PluginManager) -> None:
    """If no implementations/plugins have been registered for a firstresult
    hook the multi-call loop should return a None value.
    """

    class Api:
        @hookspec(firstresult=True)
        def hello(self, arg):
            "api hook 1"

    pm.add_hookspecs(Api)
    res = pm.hook.hello(arg=3)
    assert res is None


def test_no_hookspec(pm: PluginManager) -> None:
    """A hook with hookimpls can still be called even if no hookspec
    was registered for it (and call_pending wasn't called to check
    against it).
    """

    class Plugin:
        @hookimpl
        def hello(self, arg):
            return "Plugin.hello"

    pm.register(Plugin())

    assert pm.hook.hello(arg=10, extra=20) == ["Plugin.hello"]


def test_non_wrapper_generator(pm: PluginManager) -> None:
    """A hookimpl can be a generator without being a wrapper,
    meaning it returns an iterator result."""

    class Api:
        @hookspec
        def hello(self) -> Iterator[int]:
            raise NotImplementedError()

    pm.add_hookspecs(Api)

    class Plugin1:
        @hookimpl
        def hello(self):
            yield 1

    class Plugin2:
        @hookimpl
        def hello(self):
            yield 2
            yield 3

    class Plugin3:
        @hookimpl(wrapper=True)
        def hello(self):
            return (yield)

    pm.register(Plugin1())
    pm.register(Plugin2())  # wrapper
    res = pm.hook.hello()
    assert [y for x in res for y in x] == [2, 3, 1]
    pm.register(Plugin3())
    res = pm.hook.hello()
    assert [y for x in res for y in x] == [2, 3, 1]


@pytest.mark.parametrize(
    "kind",
    [
        pytest.param(hookimpl(wrapper=True), id="wrapper"),
        pytest.param(hookimpl(hookwrapper=True), id="legacy-wrapper"),
    ],
)
def test_wrappers_yield_twice_fails(pm: PluginManager, kind: Any) -> None:
    class Plugin:
        @kind
        def wrap(self):
            yield
            yield

    pm.register(Plugin())
    with pytest.raises(
        RuntimeError, match="wrap_controller at 'wrap'.* has second yield"
    ):
        pm.hook.wrap()


@pytest.mark.parametrize(
    "kind",
    [
        pytest.param(hookimpl(wrapper=True), id="wrapper"),
        pytest.param(hookimpl(hookwrapper=True), id="legacy-wrapper"),
    ],
)
def test_wrappers_yield_never_fails(pm: PluginManager, kind: Any) -> None:
    class Plugin:
        @kind
        def wrap(self):
            if False:
                yield  # type: ignore[unreachable]

    pm.register(Plugin())
    with pytest.raises(RuntimeError, match="wrap_controller at 'wrap'.* did not yield"):
        pm.hook.wrap()


class TestHookspecDefaultArgumentValue:
    """Tests for the hookspec functionality of providing a default value for args."""

    def test_basic(self, pm: PluginManager) -> None:
        """Basic scenario with old and new impls."""
        default = object()

        class Api:
            @hookspec
            def hello(self, arg, new_arg=default):
                pass

        class NewPlugin:
            @hookimpl
            def hello(self, arg, new_arg):
                return "new", arg, new_arg

        class OldPlugin:
            @hookimpl
            def hello(self, arg):
                return "old", arg

        pm.add_hookspecs(Api)
        pm.register(NewPlugin())
        pm.register(OldPlugin())

        assert pm.hook.hello(arg=1) == [("old", 1), ("new", 1, default)]

        assert pm.hook.hello(arg=1, new_arg="call") == [("old", 1), ("new", 1, "call")]

    def test_added_after_registration(self, pm: PluginManager) -> None:
        """If spec is registered after plugin, the default still works."""

        class Plugin:
            @hookimpl
            def hello(self, arg, new_arg):
                return arg, new_arg

        pm.register(Plugin())

        class Api:
            @hookspec
            def hello(self, arg, new_arg="default"):
                pass

        pm.add_hookspecs(Api)

        assert pm.hook.hello(arg=1) == [(1, "default")]

    def test_old_spec_new_impl(self, pm: PluginManager) -> None:
        """Test what happens when old spec version is used with new impl version.

        The impl must provide its *own* default if it wants to keep supporting
        old spec versions.
        """

        class Api:
            @hookspec
            def hello(self, arg):
                pass

        pm.add_hookspecs(Api)

        class PluginWithoutImplDefault:
            @hookimpl
            def hello(self, arg, new_arg):
                return arg, new_arg  # pragma: no cover

        class PluginWithImplDefault:
            @hookimpl
            def hello(self, arg, new_arg="impl-default"):
                return arg, new_arg

        with pytest.raises(PluginValidationError):
            pm.register(PluginWithoutImplDefault())
        pm.register(PluginWithImplDefault())

        # Old spec, new impl, old call.
        # The normal case for impl default.
        assert pm.hook.hello(arg=1) == [(1, "impl-default")]
        # Old spec, new impl, new call.
        # Less common, but the call arg is still passed.
        assert pm.hook.hello(arg=1, new_arg="call") == [(1, "call")]

    def test_call_value_overrides_hookimpl_default(self, pm: PluginManager) -> None:
        """A call value takes precedence over an hookimpl default."""

        class Api:
            @hookspec
            def hello(self, arg, new_arg):
                pass

        class Plugin:
            @hookimpl
            def hello(self, arg, new_arg="impl-default"):
                return new_arg

        pm.add_hookspecs(Api)
        pm.register(Plugin())

        assert pm.hook.hello(arg=1, new_arg="call") == ["call"]

    def test_call_value_overrides_hookimpl_default_in_wrappers(
        self, pm: PluginManager
    ) -> None:
        class Api:
            @hookspec
            def hello(self, arg, new_arg):
                pass

        seen = []

        class Plugin:
            @hookimpl
            def hello(self, arg, new_arg="impl-default"):
                seen.append(new_arg)
                return new_arg

        class WrapperPlugin:
            @hookimpl(wrapper=True)
            def hello(self, arg, new_arg="impl-default"):
                seen.append(new_arg)
                result = yield
                return result

        class HookwrapperPlugin:
            @hookimpl(hookwrapper=True)
            def hello(self, arg, new_arg="impl-default"):
                seen.append(new_arg)
                yield

        pm.add_hookspecs(Api)
        pm.register(Plugin())
        pm.register(WrapperPlugin())
        pm.register(HookwrapperPlugin())

        assert pm.hook.hello(arg=1, new_arg="call") == ["call"]
        assert seen == ["call", "call", "call"]

    def test_hookspec_default_and_call_override_hookimpl_default(
        self, pm: PluginManager
    ) -> None:
        """Hookspec defaults take precedence over hookimpl defaults."""

        class Api:
            @hookspec
            def hello(self, arg, new_arg="spec-default"):
                pass

        class Plugin:
            @hookimpl
            def hello(self, arg, new_arg="impl-default"):
                return new_arg

        pm.add_hookspecs(Api)
        pm.register(Plugin())

        assert pm.hook.hello(arg=1) == ["spec-default"]
        assert pm.hook.hello(arg=1, new_arg="call") == ["call"]

    def test_new_call_argument_is_not_delivered_by_old_spec(
        self, pm: PluginManager
    ) -> None:
        """If call uses new spec, but both spec and plugin are old, the new arg
        is just ignored."""

        class Api:
            @hookspec
            def hello(self, arg):
                pass

        class Plugin:
            @hookimpl
            def hello(self, arg):
                return arg

        pm.add_hookspecs(Api)
        pm.register(Plugin())

        assert pm.hook.hello(arg=1, extra=2) == [1]

    @pytest.mark.parametrize("value", [None, False, 0, ""])
    def test_falsy_values_allowed_as_default(
        self, pm: PluginManager, value: object
    ) -> None:
        """Make sure falsy values like None are allowed as default (e.g. not
        used as special sentinels by the implementation)."""

        class Api:
            @hookspec
            def hello(self, arg=value):
                pass

        class Plugin:
            @hookimpl
            def hello(self, arg):
                return (arg,)

        pm.add_hookspecs(Api)
        pm.register(Plugin())

        assert pm.hook.hello() == [(value,)]
        assert pm.hook.hello(arg=value) == [(value,)]

    def test_historic_replay(self, pm: PluginManager) -> None:
        """Test historic calls respect defaults."""

        class Api:
            @hookspec(historic=True)
            def hello(self, arg, new_arg="spec"):
                pass

        pm.add_hookspecs(Api)

        pm.hook.hello.call_historic(kwargs={"arg": 1})
        pm.hook.hello.call_historic(kwargs={"arg": 2, "new_arg": "call"})

        seen = []

        class Plugin:
            @hookimpl
            def hello(self, arg, new_arg):
                seen.append((arg, new_arg))

        pm.register(Plugin())

        assert seen == [(1, "spec"), (2, "call")]

    def test_call_extra(self, pm: PluginManager) -> None:
        """Test calls with extras respect defaults."""

        class Api:
            @hookspec
            def hello(self, arg, new_arg="spec"):
                pass

        pm.add_hookspecs(Api)

        def hello(arg, new_arg):
            return arg, new_arg

        assert pm.hook.hello.call_extra([hello], {"arg": 1}) == [(1, "spec")]
        assert pm.hook.hello.call_extra([hello], {"arg": 2, "new_arg": "call"}) == [
            (2, "call")
        ]

    def test_call_extra_partial(self, pm: PluginManager) -> None:
        """Test that call_extra forwards arguments to partial callbacks."""

        class Api:
            @hookspec
            def event(self, value, extra="spec"):
                pass

        pm.add_hookspecs(Api)

        def on_event(context, value, extra):
            return context, value, extra

        callback = partial(on_event, "demo")
        assert pm.hook.event.call_extra([callback], {"value": 7}) == [
            ("demo", 7, "spec")
        ]
        assert pm.hook.event.call_extra([callback], {"value": 8, "extra": "x"}) == [
            ("demo", 8, "x")
        ]
