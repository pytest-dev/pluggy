import traceback

import pytest

from pluggy import Result


def test_exceptions_traceback_doesnt_get_longer_and_longer() -> None:
    def bad() -> None:
        raise ZeroDivisionError

    result = Result.from_call(bad)

    lengths = []
    for _ in range(3):
        with pytest.raises(ZeroDivisionError) as exc_info:
            result.get_result()
        lengths.append(len(traceback.extract_tb(exc_info.tb)))

    assert len(set(lengths)) == 1
