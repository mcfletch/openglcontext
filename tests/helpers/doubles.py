"""Stand-ins more than one test module takes."""


class FakeClock:
    """A time source the test moves by hand: call it for the time, ``advance`` it to pass some."""

    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        """Pass ``seconds`` and return the time it is then."""
        self.now += seconds
        return self.now
