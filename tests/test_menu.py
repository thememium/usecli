"""Tests for usecli.menu — Menu component."""

from __future__ import annotations

import asyncio
import inspect
from unittest.mock import AsyncMock, patch

import pytest

from usecli.cli.core.runtime import NonInteractiveError
from usecli.menu import Menu


class TestMenuSelect:
    @patch("usecli.menu.terminal_menu", return_value=["option_a"])
    def test_select_returns_first_item(self, mock_menu):
        result = Menu.select(["option_a", "option_b"], title="Pick one")
        assert result == "option_a"
        mock_menu.assert_called_once_with(
            ["option_a", "option_b"],
            title="Pick one",
            multi_select=False,
            show_title=True,
            show_selection=True,
            selection_prefix="",
            highlight_style=None,
            selector_style=None,
            selector="> ",
        )

    @patch("usecli.menu.terminal_menu", return_value=[])
    def test_select_returns_none_when_cancelled(self, mock_menu):
        result = Menu.select(["option_a", "option_b"])
        assert result is None

    @patch("usecli.menu.terminal_menu", return_value=["option_a"])
    def test_select_forwards_display_options(self, mock_menu):
        Menu.select(
            ["option_a"],
            title="Pick one",
            show_title=False,
            show_selection=False,
            selection_prefix="Selected item: ",
            highlight_style="bold black on accent",
            selector_style="bold accent",
            selector="→ ",
        )
        mock_menu.assert_called_once_with(
            ["option_a"],
            title="Pick one",
            multi_select=False,
            show_title=False,
            show_selection=False,
            selection_prefix="Selected item: ",
            highlight_style="bold black on accent",
            selector_style="bold accent",
            selector="→ ",
        )

    @patch("usecli.menu.is_json_mode", return_value=True)
    def test_select_raises_in_json_mode(self, mock_json):
        with pytest.raises(NonInteractiveError, match="menu"):
            Menu.select(["option_a"])


class TestMenuMultiSelect:
    @patch("usecli.menu.terminal_menu", return_value=["a", "c"])
    def test_multi_select_returns_selected_items(self, mock_menu):
        result = Menu.multi_select(["a", "b", "c"], title="Pick many")
        assert result == ["a", "c"]
        mock_menu.assert_called_once_with(
            ["a", "b", "c"],
            title="Pick many",
            multi_select=True,
            show_title=True,
            show_selection=True,
            selection_prefix="",
            highlight_style=None,
            selector_style=None,
            selector="> ",
        )

    @patch("usecli.menu.terminal_menu", return_value=[])
    def test_multi_select_returns_empty_when_cancelled(self, mock_menu):
        result = Menu.multi_select(["a", "b"])
        assert result == []

    @patch("usecli.menu.terminal_menu", return_value=["a"])
    def test_multi_select_forwards_display_options(self, mock_menu):
        Menu.multi_select(
            ["a", "b"],
            title="Pick many",
            show_title=False,
            show_selection=False,
            selection_prefix="Selected: ",
            highlight_style="bold black on accent",
            selector_style="bold accent",
            selector="› ",
        )
        mock_menu.assert_called_once_with(
            ["a", "b"],
            title="Pick many",
            multi_select=True,
            show_title=False,
            show_selection=False,
            selection_prefix="Selected: ",
            highlight_style="bold black on accent",
            selector_style="bold accent",
            selector="› ",
        )

    @patch("usecli.menu.is_json_mode", return_value=True)
    def test_multi_select_raises_in_json_mode(self, mock_json):
        with pytest.raises(NonInteractiveError, match="menu"):
            Menu.multi_select(["a"])


class TestMenuAsync:
    @patch("usecli.menu.terminal_menu_async", new_callable=AsyncMock)
    def test_select_async_returns_first_item(self, mock_menu):
        mock_menu.return_value = ["option_a"]
        result = asyncio.run(
            Menu.select_async(["option_a", "option_b"], title="Pick one")
        )
        assert result == "option_a"
        mock_menu.assert_awaited_once_with(
            ["option_a", "option_b"],
            title="Pick one",
            multi_select=False,
            show_title=True,
            show_selection=True,
            selection_prefix="",
            highlight_style=None,
            selector_style=None,
            selector="> ",
        )

    @patch("usecli.menu.terminal_menu_async", new_callable=AsyncMock)
    def test_select_async_returns_none_when_cancelled(self, mock_menu):
        mock_menu.return_value = []
        assert asyncio.run(Menu.select_async(["option_a"])) is None

    @patch("usecli.menu.terminal_menu_async", new_callable=AsyncMock)
    def test_select_async_forwards_display_options(self, mock_menu):
        mock_menu.return_value = ["option_a"]
        asyncio.run(
            Menu.select_async(
                ["option_a"],
                title="Pick one",
                show_title=False,
                show_selection=False,
                selection_prefix="Selected item: ",
                highlight_style="bold black on accent",
                selector_style="bold accent",
                selector="→ ",
            )
        )
        mock_menu.assert_awaited_once_with(
            ["option_a"],
            title="Pick one",
            multi_select=False,
            show_title=False,
            show_selection=False,
            selection_prefix="Selected item: ",
            highlight_style="bold black on accent",
            selector_style="bold accent",
            selector="→ ",
        )

    @patch("usecli.menu.is_json_mode", return_value=True)
    def test_select_async_raises_in_json_mode(self, mock_json):
        with pytest.raises(NonInteractiveError, match="menu"):
            asyncio.run(Menu.select_async(["option_a"]))

    @patch("usecli.menu.terminal_menu_async", new_callable=AsyncMock)
    def test_multi_select_async_returns_selected_items(self, mock_menu):
        mock_menu.return_value = ["a", "c"]
        result = asyncio.run(
            Menu.multi_select_async(["a", "b", "c"], title="Pick many")
        )
        assert result == ["a", "c"]
        mock_menu.assert_awaited_once_with(
            ["a", "b", "c"],
            title="Pick many",
            multi_select=True,
            show_title=True,
            show_selection=True,
            selection_prefix="",
            highlight_style=None,
            selector_style=None,
            selector="> ",
        )

    @patch("usecli.menu.terminal_menu_async", new_callable=AsyncMock)
    def test_multi_select_async_forwards_display_options(self, mock_menu):
        mock_menu.return_value = ["a"]
        asyncio.run(
            Menu.multi_select_async(
                ["a", "b"],
                title="Pick many",
                show_title=False,
                show_selection=False,
                selection_prefix="Selected: ",
                highlight_style="bold black on accent",
                selector_style="bold accent",
                selector="› ",
            )
        )
        mock_menu.assert_awaited_once_with(
            ["a", "b"],
            title="Pick many",
            multi_select=True,
            show_title=False,
            show_selection=False,
            selection_prefix="Selected: ",
            highlight_style="bold black on accent",
            selector_style="bold accent",
            selector="› ",
        )

    @patch("usecli.menu.is_json_mode", return_value=True)
    def test_multi_select_async_raises_in_json_mode(self, mock_json):
        with pytest.raises(NonInteractiveError, match="menu"):
            asyncio.run(Menu.multi_select_async(["a"]))


class TestMenuDefaults:
    @patch("usecli.menu.is_json_mode", return_value=True)
    def test_select_returns_default_in_json_mode(self, mock_json):
        assert Menu.select(["a", "b"], default="b") == "b"

    @patch("usecli.menu.is_json_mode", return_value=True)
    def test_select_async_returns_default_in_json_mode(self, mock_json):
        assert asyncio.run(Menu.select_async(["a", "b"], default=2)) == 2

    @patch("usecli.menu.is_json_mode", return_value=True)
    def test_multi_select_returns_single_default_as_list_in_json_mode(self, mock_json):
        assert Menu.multi_select(["a", "b"], default="b") == ["b"]

    @patch("usecli.menu.is_json_mode", return_value=True)
    def test_multi_select_returns_list_default_in_json_mode(self, mock_json):
        assert Menu.multi_select(["a", "b"], default=["a", "b"]) == ["a", "b"]

    @patch("usecli.menu.is_json_mode", return_value=True)
    def test_multi_select_async_returns_list_default_in_json_mode(self, mock_json):
        assert asyncio.run(Menu.multi_select_async(["a", "b"], default=1)) == [1]

    @patch("usecli.menu.terminal_menu", return_value=[])
    def test_select_cancel_returns_default(self, mock_menu):
        assert Menu.select(["a", "b"], default="b") == "b"
        assert mock_menu.call_args.kwargs["default"] == "b"

    @patch("usecli.menu.terminal_menu", return_value=[])
    def test_multi_select_cancel_returns_default_list(self, mock_menu):
        assert Menu.multi_select(["a", "b"], default="a") == ["a"]
        assert mock_menu.call_args.kwargs["default"] == "a"

    @patch("usecli.menu.terminal_menu_async", new_callable=AsyncMock)
    def test_select_async_cancel_returns_default(self, mock_menu):
        mock_menu.return_value = []
        assert asyncio.run(Menu.select_async(["a", "b"], default="b")) == "b"

    @patch("usecli.menu.terminal_menu_async", new_callable=AsyncMock)
    def test_defaults_are_forwarded_async(self, mock_menu):
        mock_menu.return_value = []
        assert asyncio.run(Menu.multi_select_async(["a", "b"], default=["a"])) == ["a"]
        assert mock_menu.await_args.kwargs["default"] == ["a"]

    @patch("usecli.menu.terminal_menu_async", new_callable=AsyncMock)
    def test_explicit_empty_multi_selection_does_not_use_default_async(self, mock_menu):
        from usecli.cli.utils.interactive.terminal_menu import MenuSelection

        mock_menu.return_value = MenuSelection()
        assert asyncio.run(Menu.multi_select_async(["a", "b"], default=["a"])) == []

    @patch("usecli.menu.terminal_menu", return_value=[])
    def test_explicit_empty_multi_selection_does_not_use_default(self, mock_menu):
        from usecli.cli.utils.interactive.terminal_menu import MenuSelection

        mock_menu.return_value = MenuSelection()
        assert Menu.multi_select(["a", "b"], default=["a"]) == []


def test_menu_forwards_styled_text_objects():
    from rich.text import Text

    title = Text.from_markup("[bold]Hello[/]")
    prefix = Text.from_markup("[bold]Selected:[/] ")
    with patch("usecli.menu.terminal_menu", return_value=["a"]) as mock_menu:
        Menu.select(["a"], title=title, selection_prefix=prefix)

    kwargs = mock_menu.call_args.kwargs
    assert kwargs["title"] is title
    assert kwargs["selection_prefix"] is prefix


def test_sync_async_signatures_match():
    assert inspect.signature(Menu.select) == inspect.signature(Menu.select_async)
    assert inspect.signature(Menu.multi_select) == inspect.signature(
        Menu.multi_select_async
    )


@pytest.mark.parametrize("method_name", ["select", "multi_select"])
def test_sync_and_async_forward_identical_options(method_name):
    sync_method = getattr(Menu, method_name)
    async_method = getattr(Menu, f"{method_name}_async")
    with (
        patch("usecli.menu.terminal_menu", return_value=["a"]) as sync_menu,
        patch("usecli.menu.terminal_menu_async", new_callable=AsyncMock) as async_menu,
    ):
        async_menu.return_value = ["a"]
        kwargs = {
            "title": "Pick one",
            "default": "a",
            "show_title": False,
            "show_selection": False,
            "selection_prefix": "Selected: ",
            "highlight_style": "bold black on accent",
            "selector_style": "bold accent",
            "selector": "→ ",
        }
        sync_method(["a", "b"], **kwargs)
        asyncio.run(async_method(["a", "b"], **kwargs))

    await_call = async_menu.await_args
    assert await_call is not None
    assert sync_menu.call_args.args == await_call.args
    assert sync_menu.call_args.kwargs == await_call.kwargs
