from pluggy import HookimplMarker


hookimpl = HookimplMarker("myproject")


@hookimpl
def transform_text(text):
    return f"Hello, {text}!"
