# SPDX-FileCopyrightText: Aresys S.r.l. <info@aresys.it>
# SPDX-License-Identifier: MIT

"""Compatibility helpers for groups that mix click and typer commands."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def invoke_with_typer_bridge(invoke: Callable[[], Any]) -> Any:
    """Run a click group invocation, translating typer's vendored click exceptions.

    ``typer`` vendors its own copy of ``click`` internals (``typer._click``), so its
    ``Exit``, ``Abort`` and ``ClickException`` classes are distinct from
    ``click.exceptions.Exit``, ``click.exceptions.Abort`` and
    ``click.exceptions.ClickException``. Groups built on click that contain typer
    commands must translate them so that ``Command.main()`` handles them correctly in
    both CLI and test usage.

    Parameters
    ----------
    invoke : Callable[[], Any]
        callable performing the actual group invocation

    Returns
    -------
    Any
        the value returned by ``invoke``
    """
    import click
    from typer._click.exceptions import (
        ClickException as TyperClickException,
    )
    from typer.exceptions import Abort as TyperAbort
    from typer.exceptions import Exit as TyperExit

    try:
        return invoke()
    except TyperExit as exc:
        raise click.exceptions.Exit(exc.exit_code) from exc
    except TyperAbort as exc:
        raise click.exceptions.Abort() from exc
    except TyperClickException as exc:
        exc.show()
        raise SystemExit(exc.exit_code) from exc
