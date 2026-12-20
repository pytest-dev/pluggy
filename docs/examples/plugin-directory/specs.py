from pluggy import HookspecMarker


hookspec = HookspecMarker("myproject")


class MyProjectHooks:
    """Hook specifications for the directory-plugin host."""

    @hookspec
    def transform_text(self, text):
        """Return a transformed version of ``text``, or None to abstain."""
