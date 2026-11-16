from climakitaegui.explore.thresholds import (
    ThresholdParameters,
    thresholds_visualize,
)


class Thresholds(ThresholdParameters):
    """Display Thresholds panel."""

    option = 1

    def __init__(self, option):
        super().__init__()
        self.option = option

    def show(self):
        return thresholds_visualize(
            self,
            option=self.option,
        )


def thresholds(option=1):
    return Thresholds(option=option)


def __getattr__(name: str):
    """Load legacy warming exports only when a caller requests them."""
    if name == "WarmingLevels":
        from climakitaegui.explore.warming import WarmingLevels

        return WarmingLevels
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def warming_levels():
    """Create the warming-level explorer."""
    from climakitaegui.explore.warming import WarmingLevels

    return WarmingLevels()
