import importlib.util
from pathlib import Path

from specs import MyProjectHooks

from pluggy import PluginManager


def load_plugin_module(path: Path):
    """Import one plugin file under a private, collision-free module name."""
    module_name = f"myproject_directory_plugin_{path.stem}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load plugin module from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    plugin_dir = Path(__file__).parent / "plugins"

    pm = PluginManager("myproject")
    pm.add_hookspecs(MyProjectHooks)

    # Sort filenames so registration order (and therefore the LIFO call
    # order) is deterministic across filesystems.
    for plugin_path in sorted(plugin_dir.glob("*.py")):
        plugin = load_plugin_module(plugin_path)
        pm.register(plugin, name=plugin_path.stem)

    print(pm.hook.transform_text(text="world"))


if __name__ == "__main__":
    main()
