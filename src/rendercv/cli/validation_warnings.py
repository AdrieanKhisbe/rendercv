import warnings
from collections.abc import Iterator
from contextlib import contextmanager

from rich import print


@contextmanager
def display_validation_warnings() -> Iterator[None]:
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always", UserWarning)
        try:
            yield
        finally:
            for warning in captured:
                print(f"[bold yellow]Warning:[/bold yellow] {warning.message}")
