# ruff: noqa: F401
# This module exists to re-export Rich's public API.
"""Rich components re-exported under the ``usecli`` namespace.

Use this when a project should not import ``rich`` directly::

    from usecli.rich import Markdown, Syntax, Table, Tree

Every name here is also available from the package root, lazily::

    from usecli import Markdown, Syntax, Table, Tree

The imports below are static on purpose: PyInstaller's ``collect_all("usecli")``
then discovers the Rich submodules for frozen CLI bundles.
"""

from __future__ import annotations

import operator
from collections.abc import AsyncIterable, AsyncIterator, Iterable
from types import TracebackType
from typing import Any, Self, cast

from rich import box, get_console, inspect, print, print_json, reconfigure
from rich.align import Align
from rich.bar import Bar
from rich.columns import Columns
from rich.console import (
    Console,
    ConsoleOptions,
    ConsoleRenderable,
    Group,
    RenderableType,
    RenderHook,
    RichCast,
)
from rich.control import Control
from rich.json import JSON
from rich.layout import Layout, LayoutRender
from rich.live import Live as _RichLive
from rich.markdown import Markdown
from rich.padding import Padding
from rich.panel import Panel
from rich.pretty import Pretty, pprint
from rich.progress import (
    BarColumn,
    DownloadColumn,
    MofNCompleteColumn,
    ProgressColumn,
    SpinnerColumn,
    TaskID,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
    TotalFileSizeColumn,
    TransferSpeedColumn,
    track,
)
from rich.progress import Progress as _RichProgress
from rich.prompt import Confirm as _RichConfirm
from rich.prompt import InvalidResponse
from rich.prompt import Prompt as _RichPrompt
from rich.rule import Rule
from rich.screen import Screen
from rich.segment import Segment
from rich.status import Status as _RichStatus
from rich.style import Style, StyleType
from rich.syntax import Syntax
from rich.table import Column, Table
from rich.text import Span, Text, TextType
from rich.theme import Theme
from rich.traceback import Traceback
from rich.tree import Tree

from usecli._rich_exports import RICH_EXPORT_NAMES


async def _ask_rich_prompt_async(
    cls: type[Any],
    prompt: Any = "",
    *,
    console: Console | None = None,
    password: bool = False,
    choices: list[str] | None = None,
    case_sensitive: bool = True,
    show_default: bool = True,
    show_choices: bool = True,
    default: Any = ...,
    stream: Any = None,
) -> Any:
    from usecli.cli.utils.interactive.prompt_input import prompt_input_async

    prompt_obj = cls(
        prompt,
        console=console,
        password=password,
        choices=choices,
        case_sensitive=case_sensitive,
        show_default=show_default,
        show_choices=show_choices,
    )
    while True:
        prompt_obj.pre_prompt()
        value = await prompt_input_async(
            prompt_obj.console,
            prompt_obj.make_prompt(default),
            password=prompt_obj.password,
            stream=stream,
        )
        if value == "" and default is not ...:
            return default
        try:
            return prompt_obj.process_response(value)
        except InvalidResponse as error:
            prompt_obj.on_validate_error(value, error)


class _AsyncPromptMixin:
    @classmethod
    async def ask_async(
        cls,
        prompt: Any = "",
        *,
        console: Console | None = None,
        password: bool = False,
        choices: list[str] | None = None,
        case_sensitive: bool = True,
        show_default: bool = True,
        show_choices: bool = True,
        default: Any = ...,
        stream: Any = None,
    ) -> Any:
        return await _ask_rich_prompt_async(
            cls,
            prompt,
            console=console,
            password=password,
            choices=choices,
            case_sensitive=case_sensitive,
            show_default=show_default,
            show_choices=show_choices,
            default=default,
            stream=stream,
        )


class Prompt(_AsyncPromptMixin, _RichPrompt):
    """Rich text prompt with an async :meth:`ask_async`."""


class Confirm(_AsyncPromptMixin, _RichConfirm):
    """Rich yes/no prompt with an async :meth:`ask_async`."""


async def _track_progress_async(
    progress: _RichProgress,
    sequence: Iterable[Any] | AsyncIterable[Any],
    *,
    total: float | None = None,
    completed: int = 0,
    task_id: TaskID | None = None,
    description: str = "Working...",
    update_period: float = 0.1,
) -> AsyncIterator[Any]:
    if total is None:
        total = float(operator.length_hint(sequence, 0)) or None
    if task_id is None:
        task_id = progress.add_task(description, total=total, completed=completed)
    else:
        progress.update(task_id, total=total, completed=completed)

    if isinstance(sequence, AsyncIterable):
        async for value in sequence:
            yield value
            progress.advance(task_id, 1)
            if not progress.live.auto_refresh:
                progress.refresh()
    else:
        for value in sequence:
            yield value
            progress.advance(task_id, 1)
            if not progress.live.auto_refresh:
                progress.refresh()


class Live(_RichLive):
    """Rich live display usable with both ``with`` and ``async with``."""

    async def __aenter__(self) -> Self:
        return self.__enter__()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.__exit__(exc_type, exc_value, traceback)


class Status(_RichStatus):
    """Rich status spinner usable with both ``with`` and ``async with``."""

    async def __aenter__(self) -> Self:
        return cast("Self", self.__enter__())

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.__exit__(exc_type, exc_value, traceback)


class Progress(_RichProgress):
    """Rich progress manager with async context and iteration helpers."""

    async def __aenter__(self) -> Self:
        return self.__enter__()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.__exit__(exc_type, exc_value, traceback)

    async def track_async(
        self,
        sequence: Iterable[Any] | AsyncIterable[Any],
        total: float | None = None,
        completed: int = 0,
        task_id: TaskID | None = None,
        description: str = "Working...",
        update_period: float = 0.1,
    ) -> AsyncIterator[Any]:
        async for value in _track_progress_async(
            self,
            sequence,
            total=total,
            completed=completed,
            task_id=task_id,
            description=description,
            update_period=update_period,
        ):
            yield value


async def track_async(
    sequence: Iterable[Any] | AsyncIterable[Any],
    description: str = "Working...",
    total: float | None = None,
    completed: int = 0,
    auto_refresh: bool = True,
    console: Console | None = None,
    transient: bool = False,
    get_time: Any = None,
    refresh_per_second: float = 10,
    style: StyleType = "bar.back",
    complete_style: StyleType = "bar.complete",
    finished_style: StyleType = "bar.finished",
    pulse_style: StyleType = "bar.pulse",
    update_period: float = 0.1,
    disable: bool = False,
    show_speed: bool = True,
) -> AsyncIterator[Any]:
    """Async counterpart of :func:`rich.progress.track`.

    Accepts sync or async iterables and yields each item while updating a
    Rich progress bar; awaits between items keep the event loop responsive.
    """
    columns: list[ProgressColumn] = []
    if description:
        columns.append(TextColumn("[progress.description]{task.description}"))
    columns.extend(
        (
            BarColumn(
                style=style,
                complete_style=complete_style,
                finished_style=finished_style,
                pulse_style=pulse_style,
            ),
            TaskProgressColumn(show_speed=show_speed),
            TimeRemainingColumn(elapsed_when_finished=True),
        )
    )
    progress = Progress(
        *columns,
        auto_refresh=auto_refresh,
        console=console,
        transient=transient,
        get_time=get_time,
        refresh_per_second=refresh_per_second or 10,
        disable=disable,
    )
    with progress:
        async for value in _track_progress_async(
            progress,
            sequence,
            total=total,
            completed=completed,
            description=description,
            update_period=update_period,
        ):
            yield value


__all__ = list(RICH_EXPORT_NAMES)
