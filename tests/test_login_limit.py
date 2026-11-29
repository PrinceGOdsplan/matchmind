from matchmind.security.login_limit import LoginLimiter


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def test_five_failures_block_that_visitor():
    clock = Clock()
    lim = LoginLimiter(clock=clock)
    for _ in range(5):
        assert not lim.limited("a")
        lim.record_failure("a")
    assert lim.limited("a")
    assert not lim.limited("b")


def test_twenty_failures_block_everyone():
    clock = Clock()
    lim = LoginLimiter(clock=clock)
    for i in range(20):
        lim.record_failure(f"u{i}")
    assert lim.limited("fresh")


def test_window_expires():
    clock = Clock()
    lim = LoginLimiter(clock=clock)
    for _ in range(5):
        lim.record_failure("a")
    assert lim.limited("a")
    clock.t += 15 * 60 + 1
    assert not lim.limited("a")
