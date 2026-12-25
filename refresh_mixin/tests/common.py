def a_consumer(env):
    """The name of an installed model that inherits the mixin, or the mixin
    itself: its methods work on an empty record set."""
    mixin = type(env["refresh.mixin"])
    return next(
        (
            name
            for name in env.registry
            if name != "refresh.mixin"
            and issubclass(env.registry[name], mixin)
            and not env[name]._abstract
        ),
        "refresh.mixin",
    )
