"""Tests for async support across re-exported Rich APIs."""

from __future__ import annotations

import asyncio
import io

import pytest
from rich.console import Console

import usecli
import usecli.rich as rich_api


def test_live_supports_async_context_manager() -> None:
    console = Console(file=io.StringIO())

    async def run() -> None:
        async with rich_api.Live(rich_api.Text("working"), console=console) as live:
            live.update(rich_api.Text("done"))

    asyncio.run(run())


def test_status_supports_async_context_manager() -> None:
    console = Console(file=io.StringIO())

    async def run() -> None:
        async with rich_api.Status("working", console=console):
            await asyncio.sleep(0)

    asyncio.run(run())


def test_progress_supports_async_context_manager() -> None:
    console = Console(file=io.StringIO())

    async def run() -> None:
        async with rich_api.Progress(console=console, auto_refresh=False) as progress:
            task_id = progress.add_task("working", total=2)
            progress.advance(task_id)

    asyncio.run(run())


def test_rich_prompt_ask_async_retries_invalid_choice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = iter(["green", "red"])

    async def fake_input(console: object, prompt: object, **kwargs: object) -> str:
        return next(responses)

    monkeypatch.setattr(
        "usecli.cli.utils.interactive.prompt_input.prompt_input_async",
        fake_input,
    )
    console = Console(file=io.StringIO())
    result = asyncio.run(
        rich_api.Prompt.ask_async(
            "Color",
            choices=["red", "blue"],
            console=console,
        )
    )
    assert result == "red"


def test_rich_prompt_ask_async_returns_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_input(console: object, prompt: object, **kwargs: object) -> str:
        return ""

    monkeypatch.setattr(
        "usecli.cli.utils.interactive.prompt_input.prompt_input_async",
        fake_input,
    )
    console = Console(file=io.StringIO())
    result = asyncio.run(
        rich_api.Prompt.ask_async(
            "Name",
            default="fallback",
            console=console,
        )
    )
    assert result == "fallback"


def test_rich_confirm_ask_async(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_input(console: object, prompt: object, **kwargs: object) -> str:
        return "y"

    monkeypatch.setattr(
        "usecli.cli.utils.interactive.prompt_input.prompt_input_async",
        fake_input,
    )
    console = Console(file=io.StringIO())
    assert asyncio.run(rich_api.Confirm.ask_async("Continue?", console=console)) is True


def test_track_async_accepts_sync_and_async_iterables() -> None:
    async def collect(
        iterable: list[int],
    ) -> list[int]:
        return [value async for value in usecli.track_async(iterable, disable=True)]

    assert asyncio.run(collect([1, 2])) == [1, 2]

    async def run_async() -> list[int]:
        async def agen():
            for value in (3, 4):
                yield value

        return [value async for value in usecli.track_async(agen(), disable=True)]

    assert asyncio.run(run_async()) == [3, 4]


def test_track_async_without_total_and_auto_refresh() -> None:
    async def run() -> list[int]:
        async def agen():
            for value in (1, 2):
                yield value

        return [
            value
            async for value in usecli.track_async(
                agen(),
                disable=True,
                auto_refresh=False,
            )
        ]

    assert asyncio.run(run()) == [1, 2]

    async def run_sync() -> list[int]:
        return [
            value
            async for value in usecli.track_async(
                [1, 2],
                disable=True,
                auto_refresh=False,
            )
        ]

    assert asyncio.run(run_sync()) == [1, 2]


def test_progress_track_async_method() -> None:
    progress = rich_api.Progress(console=Console(file=io.StringIO()), disable=True)

    async def run() -> list[int]:
        async with progress:
            task_id = progress.add_task("existing", total=2)
            return [
                value
                async for value in progress.track_async(
                    (value for value in (1, 2)),
                    task_id=task_id,
                )
            ]

    assert asyncio.run(run()) == [1, 2]


def test_renderables_print_inside_async_context() -> None:
    stream = io.StringIO()
    console = Console(file=stream, width=80)

    async def run() -> None:
        table = rich_api.Table("A", "B")
        table.add_row("1", "2")
        console.print(rich_api.Markdown("# Title"))
        console.print(rich_api.Syntax("x = 1", "python"))
        console.print(table)
        console.print(rich_api.Tree("root"))
        console.print(rich_api.JSON('{"a": 1}'))
        console.print(rich_api.Rule("Rule"))

    asyncio.run(run())
    output = stream.getvalue()
    assert "Title" in output
    assert "root" in output
    assert "Rule" in output
