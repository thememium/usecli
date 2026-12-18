"""Menu component for usecli - wrapper around terminal menu."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

from usecli.cli.core.runtime import NonInteractiveError, is_json_mode
from usecli.cli.utils.interactive.terminal_menu import (
    terminal_menu,
    terminal_menu_async,
)

if TYPE_CHECKING:
    from rich.console import RenderableType

T = TypeVar("T")


class Menu:
    """Interactive terminal menu for selecting options.

    This is a wrapper around the terminal_menu utility that provides
    a clean interface for displaying interactive menus in the CLI.
    """

    @staticmethod
    def select(
        options: list[T],
        title: RenderableType | None = None,
        *,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> T | None:
        """Display a single-select menu.

        Args:
            options: List of items to display in the menu.
            title: Optional title displayed above the menu.
            show_title: If True, print the title after the menu closes.
            show_selection: If True, print the selected item after the menu
                closes.
            selection_prefix: Prefix printed before the selected item line.
                Accepts Rich markup, Rich ``Text``/renderables, or inline ANSI.
            highlight_style: Optional style for the highlighted row using
                theme color words or Rich style syntax, e.g.
                ``"bold black on accent"``.
            selector_style: Optional style for the selector icon using theme
                color words or Rich style syntax.
            selector: Active-row selector icon string. Defaults to ``"> "``.

        Returns:
            The selected item, or None if the user cancelled.

        Example:
            >>> choice = Menu.select(
            ...     ["option1", "option2", "option3"],
            ...     title="Pick one:"
            ... )
            >>> if choice:
            ...     print(f"You chose: {choice}")
        """
        if is_json_mode():
            raise NonInteractiveError("Interactive menu is unavailable in JSON mode")
        result = terminal_menu(
            options,
            title=title,
            multi_select=False,
            show_title=show_title,
            show_selection=show_selection,
            selection_prefix=selection_prefix,
            highlight_style=highlight_style,
            selector_style=selector_style,
            selector=selector,
        )
        return result[0] if result else None

    @staticmethod
    async def select_async(
        options: list[T],
        title: RenderableType | None = None,
        *,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> T | None:
        """Async counterpart of :meth:`select`.

        The event loop remains responsive while the menu waits for input.
        Accepts the same display and styling options as :meth:`select`.

        Example:
            >>> choice = await Menu.select_async(
            ...     ["option1", "option2", "option3"],
            ...     title="Pick one:"
            ... )
        """
        if is_json_mode():
            raise NonInteractiveError("Interactive menu is unavailable in JSON mode")
        result = await terminal_menu_async(
            options,
            title=title,
            multi_select=False,
            show_title=show_title,
            show_selection=show_selection,
            selection_prefix=selection_prefix,
            highlight_style=highlight_style,
            selector_style=selector_style,
            selector=selector,
        )
        return result[0] if result else None

    @staticmethod
    def multi_select(
        options: list[T],
        title: RenderableType | None = None,
        *,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> list[T]:
        """Display a multi-select menu.

        Args:
            options: List of items to display in the menu.
            title: Optional title displayed above the menu.
            show_title: If True, print the title after the menu closes.
            show_selection: If True, print the selected items after the menu
                closes.
            selection_prefix: Prefix printed before each selected item line.
                Accepts Rich markup, Rich ``Text``/renderables, or inline ANSI.
            highlight_style: Optional style for the highlighted row using
                theme color words or Rich style syntax, e.g.
                ``"bold black on accent"``.
            selector_style: Optional style for the selector icon using theme
                color words or Rich style syntax.
            selector: Active-row selector icon string. Defaults to ``"> "``.

        Returns:
            List of selected items (empty if cancelled or nothing selected).

        Example:
            >>> choices = Menu.multi_select(
            ...     ["a", "b", "c"],
            ...     title="Pick many:"
            ... )
            >>> print(f"You chose: {choices}")
        """
        if is_json_mode():
            raise NonInteractiveError("Interactive menu is unavailable in JSON mode")
        return terminal_menu(
            options,
            title=title,
            multi_select=True,
            show_title=show_title,
            show_selection=show_selection,
            selection_prefix=selection_prefix,
            highlight_style=highlight_style,
            selector_style=selector_style,
            selector=selector,
        )

    @staticmethod
    async def multi_select_async(
        options: list[T],
        title: RenderableType | None = None,
        *,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> list[T]:
        """Async counterpart of :meth:`multi_select`.

        The event loop remains responsive while the menu waits for input.
        Accepts the same display and styling options as :meth:`multi_select`.

        Example:
            >>> choices = await Menu.multi_select_async(
            ...     ["a", "b", "c"],
            ...     title="Pick many:"
            ... )
        """
        if is_json_mode():
            raise NonInteractiveError("Interactive menu is unavailable in JSON mode")
        return await terminal_menu_async(
            options,
            title=title,
            multi_select=True,
            show_title=show_title,
            show_selection=show_selection,
            selection_prefix=selection_prefix,
            highlight_style=highlight_style,
            selector_style=selector_style,
            selector=selector,
        )


__all__ = ["Menu"]
