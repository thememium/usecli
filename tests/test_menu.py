"""Tests for usecli.menu — Menu component."""

from __future__ import annotations

import asyncio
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
        )
        mock_menu.assert_called_once_with(
            ["option_a"],
            title="Pick one",
            multi_select=False,
            show_title=False,
            show_selection=False,
            selection_prefix="Selected item: ",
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
        )

    @patch("usecli.menu.terminal_menu", return_value=[])
    def test_multi_select_returns_empty_when_cancelled(self, mock_menu):
        result = Menu.multi_select(["a", "b"])
        assert result == []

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
            )
        )
        mock_menu.assert_awaited_once_with(
            ["option_a"],
            title="Pick one",
            multi_select=False,
            show_title=False,
            show_selection=False,
            selection_prefix="Selected item: ",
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
        )

    @patch("usecli.menu.is_json_mode", return_value=True)
    def test_multi_select_async_raises_in_json_mode(self, mock_json):
        with pytest.raises(NonInteractiveError, match="menu"):
            asyncio.run(Menu.multi_select_async(["a"]))
