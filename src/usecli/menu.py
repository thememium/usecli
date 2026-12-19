"""Menu component for usecli - wrapper around terminal menu."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypeVar, overload

from usecli.cli.core.runtime import NonInteractiveError, is_json_mode
from usecli.cli.utils.interactive.terminal_menu import (
    terminal_menu,
    terminal_menu_async,
)

if TYPE_CHECKING:
    from rich.console import RenderableType

T = TypeVar("T")


def _normalize_multi_default(default: object) -> list[Any] | None:
    """Normalize a multi-select default to a list."""
    if default is None:
        return None
    if isinstance(default, (list, tuple)):
        return list(default)
    return [default]


def _cancelled(result: list[T]) -> bool:
    """Return whether a menu result represents an aborted menu."""
    return bool(getattr(result, "cancelled", True))


def _menu_call_kwargs(
    title: RenderableType | None,
    *,
    default: object,
    show_title: bool,
    show_selection: bool,
    selection_prefix: RenderableType,
    highlight_style: str | None,
    selector_style: str | None,
    selector: str,
) -> dict[str, Any]:
    """Build kwargs for terminal_menu without changing calls without defaults."""
    kwargs: dict[str, Any] = {
        "title": title,
        "show_title": show_title,
        "show_selection": show_selection,
        "selection_prefix": selection_prefix,
        "highlight_style": highlight_style,
        "selector_style": selector_style,
        "selector": selector,
    }
    if default is not None:
        kwargs["default"] = default
    return kwargs


class Menu:
    """Interactive terminal menu for selecting options.

    This is a wrapper around the terminal_menu utility that provides
    a clean interface for displaying interactive menus in the CLI.
    """

    @overload
    @staticmethod
    def select(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> T: ...

    @overload
    @staticmethod
    def select(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T | None = None,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> T | None: ...

    @staticmethod
    def select(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T | None = None,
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
            default: Optional default selection. Starts highlighted in the
                interactive menu. In JSON mode it is returned without opening
                the menu, and it is the fallback when the menu is cancelled.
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
            The selected item, the default when cancelled, or None if the user
            cancelled without a default.

        Example:
            >>> choice = Menu.select(
            ...     ["option1", "option2", "option3"],
            ...     title="Pick one:",
            ...     default="option1",
            ... )
            >>> if choice:
            ...     print(f"You chose: {choice}")
        """
        if is_json_mode():
            if default is not None:
                return default
            raise NonInteractiveError("Interactive menu is unavailable in JSON mode")
        result = terminal_menu(
            options,
            multi_select=False,
            **_menu_call_kwargs(
                title,
                default=default,
                show_title=show_title,
                show_selection=show_selection,
                selection_prefix=selection_prefix,
                highlight_style=highlight_style,
                selector_style=selector_style,
                selector=selector,
            ),
        )
        if result:
            return result[0]
        if default is not None and _cancelled(result):
            return default
        return None

    @overload
    @staticmethod
    async def select_async(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> T: ...

    @overload
    @staticmethod
    async def select_async(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T | None = None,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> T | None: ...

    @staticmethod
    async def select_async(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T | None = None,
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
            ...     title="Pick one:",
            ...     default="option1",
            ... )
        """
        if is_json_mode():
            if default is not None:
                return default
            raise NonInteractiveError("Interactive menu is unavailable in JSON mode")
        result = await terminal_menu_async(
            options,
            multi_select=False,
            **_menu_call_kwargs(
                title,
                default=default,
                show_title=show_title,
                show_selection=show_selection,
                selection_prefix=selection_prefix,
                highlight_style=highlight_style,
                selector_style=selector_style,
                selector=selector,
            ),
        )
        if result:
            return result[0]
        if default is not None and _cancelled(result):
            return default
        return None

    @overload
    @staticmethod
    def multi_select(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> list[T]: ...

    @overload
    @staticmethod
    def multi_select(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T | list[T] | None = None,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> list[T]: ...

    @staticmethod
    def multi_select(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T | list[T] | None = None,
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
            default: Optional default selection. Accepts one value or a list of
                values; matching entries start checked in the interactive menu.
                In JSON mode it is returned without opening the menu, and it
                is the fallback when the menu is cancelled.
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
            A single-value default is returned as a one-item list.

        Example:
            >>> choices = Menu.multi_select(
            ...     ["a", "b", "c"],
            ...     title="Pick many:",
            ...     default=["a", "c"],
            ... )
            >>> print(f"You chose: {choices}")
        """
        defaults = _normalize_multi_default(default)
        if is_json_mode():
            if defaults is not None:
                return list(defaults)
            raise NonInteractiveError("Interactive menu is unavailable in JSON mode")
        result = terminal_menu(
            options,
            multi_select=True,
            **_menu_call_kwargs(
                title,
                default=default,
                show_title=show_title,
                show_selection=show_selection,
                selection_prefix=selection_prefix,
                highlight_style=highlight_style,
                selector_style=selector_style,
                selector=selector,
            ),
        )
        if result:
            return result
        if defaults is not None and _cancelled(result):
            return list(defaults)
        return []

    @overload
    @staticmethod
    async def multi_select_async(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> list[T]: ...

    @overload
    @staticmethod
    async def multi_select_async(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T | list[T] | None = None,
        show_title: bool = True,
        show_selection: bool = True,
        selection_prefix: RenderableType = "",
        highlight_style: str | None = None,
        selector_style: str | None = None,
        selector: str = "> ",
    ) -> list[T]: ...

    @staticmethod
    async def multi_select_async(
        options: list[T],
        title: RenderableType | None = None,
        *,
        default: T | list[T] | None = None,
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
            ...     title="Pick many:",
            ...     default=["a", "c"],
            ... )
        """
        defaults = _normalize_multi_default(default)
        if is_json_mode():
            if defaults is not None:
                return list(defaults)
            raise NonInteractiveError("Interactive menu is unavailable in JSON mode")
        result = await terminal_menu_async(
            options,
            multi_select=True,
            **_menu_call_kwargs(
                title,
                default=default,
                show_title=show_title,
                show_selection=show_selection,
                selection_prefix=selection_prefix,
                highlight_style=highlight_style,
                selector_style=selector_style,
                selector=selector,
            ),
        )
        if result:
            return result
        if defaults is not None and _cancelled(result):
            return list(defaults)
        return []


__all__ = ["Menu"]
