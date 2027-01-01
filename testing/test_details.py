from importlib.metadata import distribution

import pytest

import pluggy
from pluggy import HookimplMarker
from pluggy import HookspecMarker
from pluggy import PluginManager


hookspec = HookspecMarker("example")
hookimpl = HookimplMarker("example")


def test_parse_hookimpl_override() -> None:
    class MyPluginManager(PluginManager):
        def parse_hookimpl_opts(self, module_or_class, name):
            opts = PluginManager.parse_hookimpl_opts(self, module_or_class, name)
            if opts is None and name.startswith("x1"):
                opts = {}  # type: ignore[assignment]
            return opts

    class Plugin:
        def x1meth(self):
            pass  # pragma: no cover

        @hookimpl(hookwrapper=True, tryfirst=True)
        def x1meth2(self):
            yield  # pragma: no cover

        @hookimpl(wrapper=True, trylast=True)
        def x1meth3(self):
            return (yield)  # pragma: no cover

    class Spec:
        @hookspec
        def x1meth(self):
            pass  # pragma: no cover

        @hookspec
        def x1meth2(self):
            pass  # pragma: no cover

        @hookspec
        def x1meth3(self):
            pass  # pragma: no cover

    pm = MyPluginManager(hookspec.project_name)
    pm.register(Plugin())
    pm.add_hookspecs(Spec)

    hookimpls = pm.hook.x1meth.get_hookimpls()
    assert len(hookimpls) == 1
    assert not hookimpls[0].hookwrapper
    assert not hookimpls[0].wrapper
    assert not hookimpls[0].tryfirst
    assert not hookimpls[0].trylast
    assert not hookimpls[0].optionalhook

    hookimpls = pm.hook.x1meth2.get_hookimpls()
    assert len(hookimpls) == 1
    assert hookimpls[0].hookwrapper
    assert not hookimpls[0].wrapper
    assert hookimpls[0].tryfirst

    hookimpls = pm.hook.x1meth3.get_hookimpls()
    assert len(hookimpls) == 1
    assert not hookimpls[0].hookwrapper
    assert hookimpls[0].wrapper
    assert not hookimpls[0].tryfirst
    assert hookimpls[0].trylast


def test_warn_when_deprecated_specified(recwarn) -> None:
    warning = DeprecationWarning("foo is deprecated")

    class Spec:
        @hookspec(warn_on_impl=warning)
        def foo(self):
            pass  # pragma: no cover

    class Plugin:
        @hookimpl
        def foo(self):
            pass  # pragma: no cover

    pm = PluginManager(hookspec.project_name)
    pm.add_hookspecs(Spec)

    with pytest.warns(DeprecationWarning) as records:
        pm.register(Plugin())
    (record,) = records
    assert record.message is warning
    assert record.filename == Plugin.foo.__code__.co_filename
    assert record.lineno == Plugin.foo.__code__.co_firstlineno


def test_warn_when_deprecated_args_specified(recwarn) -> None:
    warning1 = DeprecationWarning("old1 is deprecated")
    warning2 = DeprecationWarning("old2 is deprecated")

    class Spec:
        @hookspec(
            warn_on_impl_args={
                "old1": warning1,
                "old2": warning2,
            },
        )
        def foo(self, old1, new, old2):
            raise NotImplementedError()

    class Plugin:
        @hookimpl
        def foo(self, old2, old1, new):
            raise NotImplementedError()

    pm = PluginManager(hookspec.project_name)
    pm.add_hookspecs(Spec)

    with pytest.warns(DeprecationWarning) as records:
        pm.register(Plugin())
    (record1, record2) = records
    assert record1.message is warning2
    assert record1.filename == Plugin.foo.__code__.co_filename
    assert record1.lineno == Plugin.foo.__code__.co_firstlineno
    assert record2.message is warning1
    assert record2.filename == Plugin.foo.__code__.co_filename
    assert record2.lineno == Plugin.foo.__code__.co_firstlineno


def test_warn_when_deprecated_args_with_defaults_specified() -> None:
    warning = DeprecationWarning("old is deprecated")

    class Spec:
        @hookspec(warn_on_impl_args={"old": warning})
        def foo(self, old=None, new=None):
            raise NotImplementedError()

    class Plugin:
        @hookimpl
        def foo(self, old=None, new=None):
            raise NotImplementedError()

    pm = PluginManager(hookspec.project_name)
    pm.add_hookspecs(Spec)

    with pytest.warns(DeprecationWarning) as records:
        pm.register(Plugin())
    (record,) = records
    assert record.message is warning
    assert record.filename == Plugin.foo.__code__.co_filename
    assert record.lineno == Plugin.foo.__code__.co_firstlineno


def test_plugin_getattr_raises_errors() -> None:
    """Pluggy must be able to handle plugins which raise weird exceptions
    when getattr() gets called (#11).
    """

    class DontTouchMe:
        def __getattr__(self, x):
            raise Exception("can't touch me")

    class Module:
        x: DontTouchMe

    module = Module()
    module.x = DontTouchMe()
    with pytest.raises(Exception, match="touch me"):
        _ = module.x.broken

    pm = PluginManager(hookspec.project_name)
    # register() would raise an error
    pm.register(module, "donttouch")
    assert pm.get_plugin("donttouch") is module


def test_not_all_arguments_are_provided_issues_a_warning(pm: PluginManager) -> None:
    """Calling a hook without providing all arguments specified in
    the hook spec issues a warning."""

    class Spec:
        @hookspec
        def hello(self, arg1, arg2):
            pass  # pragma: no cover

        @hookspec(historic=True)
        def herstory(self, arg1, arg2):
            pass  # pragma: no cover

    pm.add_hookspecs(Spec)

    with pytest.warns(UserWarning, match=r"'arg1', 'arg2'.*cannot be found.*$"):
        pm.hook.hello()
    with pytest.warns(UserWarning, match=r"'arg2'.*cannot be found.*$"):
        pm.hook.hello(arg1=1)
    with pytest.warns(UserWarning, match=r"'arg1'.*cannot be found.*$"):
        pm.hook.hello(arg2=2)

    with pytest.warns(UserWarning, match=r"'arg1', 'arg2'.*cannot be found.*$"):
        pm.hook.hello.call_extra([], kwargs={})

    with pytest.warns(UserWarning, match=r"'arg1', 'arg2'.*cannot be found.*$"):
        pm.hook.herstory.call_historic(kwargs={})


def test_not_all_arguments_warning_points_at_the_caller(pm: PluginManager) -> None:
    """The warning must be attributed to the code making the hook call.

    It is raised inside a helper two frames below the caller, so a stacklevel
    that is off by one blames pluggy's own frame instead.
    """

    class Spec:
        @hookspec
        def hello(self, arg1, arg2):
            pass  # pragma: no cover

        @hookspec(historic=True)
        def herstory(self, arg1, arg2):
            pass  # pragma: no cover

    pm.add_hookspecs(Spec)

    with pytest.warns(UserWarning) as record:
        pm.hook.hello(arg1=1)
    assert record[0].filename == __file__

    with pytest.warns(UserWarning) as record:
        pm.hook.hello.call_extra([], kwargs={})
    assert record[0].filename == __file__

    with pytest.warns(UserWarning) as record:
        pm.hook.herstory.call_historic(kwargs={})
    assert record[0].filename == __file__


def test_repr() -> None:
    class Plugin:
        @hookimpl
        def myhook(self):
            raise NotImplementedError()

    pm = PluginManager(hookspec.project_name)

    plugin = Plugin()
    pname = pm.register(plugin)
    assert repr(pm.hook.myhook.get_hookimpls()[0]) == (
        f"<HookImpl plugin_name={pname!r}, plugin={plugin!r}>"
    )


def test_dist_facade_list_attributes() -> None:
    from pluggy._compat import DistFacade

    fc = DistFacade(distribution("pluggy"))
    res = dir(fc)
    assert res == sorted(res)
    assert set(res) - set(dir(fc._dist)) == {"_dist", "project_name"}


def test_dist_facade_project_name_and_delegation() -> None:
    from pluggy._compat import DistFacade

    dist = distribution("pluggy")
    fc = DistFacade(dist)
    assert fc.project_name == dist.metadata["name"]
    assert fc.version == dist.version
    assert fc._dist is dist
    with pytest.raises(AttributeError):
        _ = fc.definitely_missing_attribute


def test_dist_facade_identity_equality_and_hash() -> None:
    from pluggy._compat import DistFacade

    dist = distribution("pluggy")
    fc1 = DistFacade(dist)
    fc2 = DistFacade(dist)
    # Comparing fc1 with itself is the point: DistFacade equality is identity.
    assert fc1 == fc1  # noqa: PLR0124
    assert fc1 is not fc2
    assert fc1 != fc2
    assert hash(fc1) == hash(fc1)
    assert {fc1: "ok"}[fc1] == "ok"


def test_dunder_version() -> None:
    assert pluggy.__version__ == distribution("pluggy").version


def test_dunder_getattr_missing_raises() -> None:
    with pytest.raises(AttributeError, match="module pluggy has no attribute 'nope'"):
        _ = pluggy.nope


def test_hookimpl_disallow_invalid_combination() -> None:
    decorator = hookspec(historic=True, firstresult=True)
    with pytest.raises(ValueError, match="cannot have a historic firstresult hook"):
        decorator(any)


def test_hookimpl_disallow_tryfirst_and_trylast() -> None:
    decorator = hookimpl(tryfirst=True, trylast=True)
    with pytest.raises(
        ValueError, match="tryfirst=True and trylast=True.*mutually exclusive"
    ):
        decorator(any)


def test_register_tryfirst_and_trylast_manual_opts() -> None:
    # Options set manually bypass HookimplMarker, so registration must
    # reject the combination as well instead of silently ignoring tryfirst.
    class Spec:
        @hookspec
        def hook(self, arg: int) -> None:
            pass  # pragma: no cover

    def hook(arg: int) -> None:
        pass  # pragma: no cover

    opts = {"tryfirst": True, "trylast": True}
    hook.example_impl = opts  # type: ignore[attr-defined]

    class Plugin:
        pass

    Plugin.hook = staticmethod(hook)  # type: ignore[attr-defined]

    pm = PluginManager("example")
    pm.add_hookspecs(Spec)
    plugin = Plugin()
    with pytest.raises(
        pluggy.PluginValidationError,
        match="tryfirst=True and trylast=True.*mutually exclusive",
    ) as excinfo:
        pm.register(plugin)
    assert excinfo.value.plugin is plugin
    assert not pm.is_registered(plugin)


def test_register_tryfirst_and_trylast_optional_hook_without_spec() -> None:
    # Without a hookspec, _verify_hook() never runs, so registration itself
    # must reject manually supplied tryfirst+trylast options even when the
    # hook is optional (check_pending() would otherwise pass).
    def hook() -> None:
        pass  # pragma: no cover

    opts = {"tryfirst": True, "trylast": True, "optionalhook": True}
    hook.example_impl = opts  # type: ignore[attr-defined]

    class Plugin:
        pass

    Plugin.hook = staticmethod(hook)  # type: ignore[attr-defined]

    pm = PluginManager("example")
    plugin = Plugin()
    with pytest.raises(
        pluggy.PluginValidationError,
        match="tryfirst=True and trylast=True.*mutually exclusive",
    ) as excinfo:
        pm.register(plugin)
    assert excinfo.value.plugin is plugin
    assert not pm.is_registered(plugin)


def test_hook_nonspec_call(pm: PluginManager) -> None:
    class Plugin:
        @hookimpl
        def a_hook(self, passed: str, missing: int) -> None:
            pass

    pm.register(Plugin())
    with pytest.raises(
        pluggy.HookCallError, match="hook call must provide argument 'missing'"
    ):
        pm.hook.a_hook(passed="a")
    pm.hook.a_hook(passed="a", missing="ok")


def test_wrapper_runtimeerror_passtrough(pm: PluginManager) -> None:
    """
    ensure runtime-error passes through a wrapper in case of exceptions
    """

    class Fail:
        @hookimpl
        def fail_late(self):
            raise RuntimeError("this is personal")

    class Plugin:
        @hookimpl(wrapper=True)
        def fail_late(self):
            yield

    pm.register(Plugin())
    pm.register(Fail())
    with pytest.raises(RuntimeError, match="this is personal"):
        pm.hook.fail_late()


def test_package_metadata_links_to_repository() -> None:
    """The source repository is discoverable from the package metadata (#757)."""
    urls = distribution("pluggy").metadata.get_all("Project-URL") or []
    labels = dict(url.split(", ", 1) for url in urls)
    assert labels["Repository"] == "https://github.com/pytest-dev/pluggy"
