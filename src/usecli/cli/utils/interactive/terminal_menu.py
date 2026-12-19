"""Terminal menu utility for interactive CLI menus."""

from __future__ import annotations

import asyncio
import builtins
import os
import re
import select
import shutil
import signal as _signal
import sys
import threading
from collections.abc import Callable, MutableMapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

import simple_term_menu
from simple_term_menu import TerminalMenu

from usecli.cli.core.runtime import NonInteractiveError, is_json_mode

if TYPE_CHECKING:
    from rich.console import RenderableType

T = TypeVar("T")


class MenuSelection(list[T]):
    """Selected menu items plus the key that accepted the menu.

    ``accept_key`` mirrors ``simple_term_menu.TerminalMenu.chosen_accept_key``
    so callers can distinguish Enter from an extra accept key such as Tab.
    ``cancelled`` distinguishes an aborted menu from an explicit empty
    multi-select (pressing Enter with no checked entries). Subclassing ``list``
    keeps the existing list-return contract for callers that only care about
    the selection.
    """

    accept_key: str | None = None
    cancelled: bool = False


def _normalize_default_values(
    default: object,
    *,
    multi_select: bool,
) -> list[Any] | None:
    """Normalize a menu default to a list of selected values."""
    if default is None:
        return None
    if multi_select and isinstance(default, (list, tuple)):
        return list(default)
    return [default]


def _default_indices(
    options: list[T],
    default: T | list[T] | None,
    *,
    multi_select: bool,
) -> list[int]:
    """Resolve default values to indices in ``options``."""
    values = _normalize_default_values(default, multi_select=multi_select)
    if values is None:
        return []
    indices: list[int] = []
    for value in values:
        for index, option in enumerate(options):
            if option == value:
                if index not in indices:
                    indices.append(index)
                break
    return indices


_PATCHED_SEARCH_LEN = False
_PATCHED_CANCELLABLE_READ = False
_PATCHED_THREAD_SIGNALS = False
_PATCHED_VIM_PAGE_KEYS = False
_PATCHED_VIM_SEARCH = False
_PATCHED_THEME_STYLES = False
_PATCHED_ANSI_WIDTH = False
_PATCHED_COLORED_ENTRIES = False
_PATCHED_TTY_FALLBACK = False

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

# simple-term-menu styles are terminfo capability names, so theme colors are
# registered as extra style names that emit the theme's truecolor sequences.
_THEME_STYLE_NAMES = (
    "usecli_primary",
    "usecli_secondary",
    "usecli_accent",
    "usecli_muted",
    "usecli_foreground",
    "usecli_dim",
    "usecli_background",
    "usecli_bg_primary",
    "usecli_bg_secondary",
    "usecli_bg_accent",
)


class _NonClosingStream:
    """Proxy a standard stream so simple-term-menu cannot close it."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)

    def __enter__(self) -> _NonClosingStream:  # noqa: PYI034
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self._stream.flush()


def _apply_safe_search_len_patch() -> None:
    global _PATCHED_SEARCH_LEN
    if _PATCHED_SEARCH_LEN:
        return

    def _safe_search_len(self, /) -> int:
        search_text = self._search_text
        if search_text is None:
            return 0
        width = simple_term_menu.wcswidth(search_text)
        return max(width, 0)

    search_class = cast(Any, TerminalMenu.Search)
    search_class.__len__ = _safe_search_len
    _PATCHED_SEARCH_LEN = True


class _ThreadSafeSignal:
    """Proxy ``signal`` so simple-term-menu can run in a worker thread.

    ``TerminalMenu.show`` installs a ``SIGWINCH`` handler, which Python only
    allows on the main thread. Async menus run in a worker while the event loop
    owns the main thread; resize events are handled by the async runner instead.
    """

    def __getattr__(self, name: str) -> Any:
        return getattr(_signal, name)

    def signal(self, signum: int, handler: Any) -> Any:
        if threading.current_thread() is not threading.main_thread():
            return None
        return _signal.signal(signum, handler)


def _apply_thread_signal_patch() -> None:
    global _PATCHED_THREAD_SIGNALS
    if _PATCHED_THREAD_SIGNALS:
        return

    setattr(simple_term_menu, "signal", _ThreadSafeSignal())  # noqa: B010
    _PATCHED_THREAD_SIGNALS = True


def _apply_cancellable_read_patch() -> None:
    """Make simple-term-menu's key read poll a cancellation event.

    Async menus run ``show()`` in a worker thread. When the awaiting task is
    cancelled, a blocking ``os.read`` could never exit; polling lets the menu
    unwind through its own cleanup path and restore the terminal.
    """
    global _PATCHED_CANCELLABLE_READ
    if _PATCHED_CANCELLABLE_READ:
        return

    original_read_next_key = cast(
        Callable[[TerminalMenu, bool], str], TerminalMenu._read_next_key
    )

    def _read_next_key_with_cancel(self: TerminalMenu, ignore_case: bool = True) -> str:
        cancel_event = getattr(self, "_usecli_cancel_event", None)
        if not isinstance(cancel_event, threading.Event):
            return original_read_next_key(self, ignore_case)

        codename = self._terminal_code_to_codename
        tty_in = self._tty_in
        assert codename is not None
        assert tty_in is not None
        self._reading_next_key = True
        if self._paint_before_next_read:
            self._paint_menu()
            self._paint_before_next_read = False
        fd = tty_in.fileno()
        while not cancel_event.is_set():
            ready, _, _ = select.select([fd], [], [], 0.05)
            if ready:
                break
        if cancel_event.is_set():
            self._reading_next_key = False
            raise KeyboardInterrupt
        code = os.read(fd, 80).decode("utf-8", errors="ignore")
        self._reading_next_key = False
        if code in codename:
            return codename[code]
        if ignore_case:
            return code.lower()
        return code

    TerminalMenu._read_next_key = _read_next_key_with_cancel  # type: ignore[method-assign]
    _PATCHED_CANCELLABLE_READ = True


def _apply_vim_page_keys_patch() -> None:
    global _PATCHED_VIM_PAGE_KEYS
    if _PATCHED_VIM_PAGE_KEYS:
        return

    original_read_next_key = cast(
        Callable[[TerminalMenu, bool], str], TerminalMenu._read_next_key
    )

    def _read_next_key_with_vim_page(
        self: TerminalMenu, ignore_case: bool = True
    ) -> str:
        key = original_read_next_key(self, ignore_case)
        if getattr(self, "_search", False):
            return key
        if getattr(self, "_search_key", None) is None:
            return key
        if key in ("d", "D"):
            return "page_down"
        if key in ("u", "U"):
            return "page_up"
        if key == "J":
            return "down"
        if key == "K":
            return "up"
        return key

    TerminalMenu._read_next_key = _read_next_key_with_vim_page
    _PATCHED_VIM_PAGE_KEYS = True


def _update_vim_search_hint(menu: Any) -> None:
    """Show the retained filter in normal mode.

    simple-term-menu only renders the search line while search input is active.
    This keeps the query visible after ``esc`` so the filter is not silent.
    """
    search_text = menu._search.search_text
    if search_text:
        safe_text = search_text.replace("{", "{{").replace("}", "}}")
        menu._show_search_hint_text = f"filter: {safe_text}   (/ edit · ctrl-u clear)"
    else:
        menu._show_search_hint_text = '(Press "/" to search)'


def _vim_search_key(menu: Any, key: str) -> str:
    """Apply vim search-mode transitions and return the key for the menu loop.

    Returns an empty string (a no-op for the library) when the key only changes
    modes. ``escape`` and ``enter`` leave search input but keep the filter
    applied, mirroring vim's ``/pattern<CR>``; ``/`` re-enters input on the same
    query; ``ctrl-u`` clears the filter.
    """
    search = menu._search
    if getattr(search, "_vim_input_active", False) and search.search_text is None:
        search._vim_input_active = False

    input_active = bool(getattr(search, "_vim_input_active", False))

    if key in ("escape", "enter"):
        if input_active:
            search._vim_input_active = False
            _update_vim_search_hint(menu)
            return ""
        return key

    # simple-term-menu does not map ctrl-u to a codename, so the raw control
    # character is what comes back from the terminal in that case.
    if key in ("ctrl-u", "\x15"):
        if search.search_text is not None:
            search.search_text = None
            search._vim_input_active = False
            _update_vim_search_hint(menu)
        return ""

    if key == "/" and not input_active:
        search._vim_input_active = True
        if search.search_text is None:
            search.search_text = ""
        _update_vim_search_hint(menu)
        return ""

    _update_vim_search_hint(menu)
    return key


def _apply_vim_search_patch() -> None:
    """Let ``escape`` exit search input while keeping the active filter."""
    global _PATCHED_VIM_SEARCH
    if _PATCHED_VIM_SEARCH:
        return

    original_read_next_key = cast(
        Callable[[TerminalMenu, bool], str], TerminalMenu._read_next_key
    )
    search_class = cast(Any, TerminalMenu.Search)
    view_class = cast(Any, TerminalMenu.View)
    original_search_bool = search_class.__bool__
    original_update_view = view_class.update_view

    def _search_bool(self: Any) -> bool:
        input_active = getattr(self, "_vim_input_active", None)
        if input_active is None:
            return original_search_bool(self)
        return bool(input_active and self._search_text is not None)

    def _update_view(self: Any) -> None:
        # The menu loop treats a falsy Search as "normal mode"; the view must
        # still filter on the retained query, so make it truthy just for the
        # duration of the library's own update logic.
        search = self._search
        if getattr(search, "_vim_input_active", None) is False and (
            search.search_text is not None
        ):
            search._vim_input_active = True
            try:
                original_update_view(self)
            finally:
                search._vim_input_active = False
        else:
            original_update_view(self)

    def _read_next_key_with_vim_search(
        self: TerminalMenu, ignore_case: bool = True
    ) -> str:
        key = original_read_next_key(self, ignore_case)
        if getattr(self, "_vim_search_mode", False) is not True:
            return key
        return _vim_search_key(self, key)

    search_class.__bool__ = _search_bool
    view_class.update_view = _update_view
    TerminalMenu._read_next_key = _read_next_key_with_vim_search
    _PATCHED_VIM_SEARCH = True


_CUSTOM_STYLE_CODES: dict[str, str] = {}
_CUSTOM_STYLE_NAMES: dict[str, str] = {}


def _style_to_ansi(style: str) -> str:
    """Convert a Rich/theme style string to an ANSI SGR sequence."""
    from io import StringIO

    from rich.console import Console
    from rich.text import Text

    from usecli.cli.config.colors import resolve_style

    buffer = StringIO()
    Console(
        file=buffer,
        force_terminal=True,
        color_system="truecolor",
        highlight=False,
        no_color=False,
    ).print(Text("X", style=resolve_style(style)), end="")
    return buffer.getvalue().rsplit("X", 1)[0]


def _custom_style_name(style: str) -> str:
    """Register a custom style string for simple-term-menu and return its name."""
    existing = _CUSTOM_STYLE_NAMES.get(style)
    if existing is not None:
        return existing

    name = f"usecli_custom_{len(_CUSTOM_STYLE_NAMES)}"
    ansi = _style_to_ansi(style)
    _CUSTOM_STYLE_NAMES[style] = name
    _CUSTOM_STYLE_CODES[name] = ansi
    codename_to_capname = getattr(TerminalMenu, "_codename_to_capname", None)
    if isinstance(codename_to_capname, MutableMapping):
        codename_to_capname.setdefault(name, "")
    codename_to_terminal_code = getattr(
        TerminalMenu,
        "_codename_to_terminal_code",
        None,
    )
    if isinstance(codename_to_terminal_code, MutableMapping):
        codename_to_terminal_code[name] = ansi
    return name


def _theme_style_codes() -> dict[str, str]:
    """Map custom style names to the active theme's ANSI sequences."""
    from usecli.cli.config.colors import COLOR

    codes = {
        "usecli_primary": COLOR.ANSI.PRIMARY,
        "usecli_secondary": COLOR.ANSI.SECONDARY,
        "usecli_accent": COLOR.ANSI.ACCENT,
        "usecli_muted": COLOR.ANSI.FOREGROUND_MUTED,
        "usecli_foreground": COLOR.ANSI.FOREGROUND,
        "usecli_dim": "\033[2m",
        "usecli_background": COLOR.ANSI.BACKGROUND,
        "usecli_bg_primary": COLOR.ANSI.BG_PRIMARY,
        "usecli_bg_secondary": COLOR.ANSI.BG_SECONDARY,
        "usecli_bg_accent": COLOR.ANSI.BG_ACCENT,
    }
    codes.update(_CUSTOM_STYLE_CODES)
    return codes


def _apply_theme_style_patch() -> None:
    """Register theme colors as simple-term-menu style names."""
    global _PATCHED_THEME_STYLES
    if _PATCHED_THEME_STYLES:
        return

    for name in _THEME_STYLE_NAMES:
        TerminalMenu._codename_to_capname.setdefault(name, "")

    original_init_terminal_codes = TerminalMenu.__dict__[
        "_init_terminal_codes"
    ].__func__

    def _init_terminal_codes_with_theme(cls: Any) -> None:
        original_init_terminal_codes(cls)
        if cls._codename_to_terminal_code is not None:
            cls._codename_to_terminal_code.update(_theme_style_codes())

    init_codes_attr = "_init_terminal_codes"
    setattr(
        TerminalMenu,
        init_codes_attr,
        classmethod(_init_terminal_codes_with_theme),
    )
    if TerminalMenu._codename_to_terminal_code is not None:
        TerminalMenu._codename_to_terminal_code.update(_theme_style_codes())
    _PATCHED_THEME_STYLES = True


def _apply_ansi_width_patch() -> None:
    """Measure styled text by its visible width, not its escape sequences."""
    global _PATCHED_ANSI_WIDTH
    if _PATCHED_ANSI_WIDTH:
        return

    original_wcswidth = simple_term_menu.wcswidth

    def _wcswidth_without_ansi(text: str) -> int:
        return original_wcswidth(_ANSI_ESCAPE_RE.sub("", text))

    width_attr = "wcswidth"
    setattr(simple_term_menu, width_attr, _wcswidth_without_ansi)
    _PATCHED_ANSI_WIDTH = True


def _apply_colored_entries_patch() -> None:
    """Render per-entry colors except on the active row and during search."""
    global _PATCHED_COLORED_ENTRIES
    if _PATCHED_COLORED_ENTRIES:
        return

    original_iter = TerminalMenu.View.__dict__["__iter__"]

    def _iter_with_colored_entries(self: Any) -> Any:
        renderer = getattr(self, "_usecli_entry_renderer", None)
        if renderer is None:
            yield from original_iter(self)
            return

        searching = bool(self._search and self._search.search_text)
        active_index = self.active_menu_index
        for displayed_index, menu_index, menu_entry in original_iter(self):
            if searching or menu_index == active_index:
                yield displayed_index, menu_index, menu_entry
            else:
                yield displayed_index, menu_index, renderer(menu_entry)

    iter_attr = "__iter__"
    setattr(TerminalMenu.View, iter_attr, _iter_with_colored_entries)
    _PATCHED_COLORED_ENTRIES = True


def _open_tty_with_fallback(
    file: Any, mode: str = "r", *args: Any, **kwargs: Any
) -> Any:
    """Open ``file``, falling back to stdio when ``/dev/tty`` is unreachable."""
    if str(file) != "/dev/tty":
        return builtins.open(file, mode, *args, **kwargs)
    try:
        return builtins.open(file, mode, *args, **kwargs)
    except OSError:
        stream = sys.stdin if "r" in mode else sys.stdout
        if stream is None or not stream.isatty():
            raise
        return _NonClosingStream(stream)


def _apply_tty_fallback_patch() -> None:
    """Fall back to stdio when ``/dev/tty`` is unavailable.

    Process runners such as poethepoet start tasks in a new session
    (``start_new_session=True``). That drops the controlling terminal while
    stdin/stdout still point at the pty, so ``isatty()`` is true but opening
    ``/dev/tty`` fails with ``ENXIO``. simple-term-menu opens ``/dev/tty``
    unconditionally, so reroute that open to the standard streams. The
    returned proxy is never closed, because the streams outlive the menu.
    """
    global _PATCHED_TTY_FALLBACK
    if _PATCHED_TTY_FALLBACK:
        return

    setattr(simple_term_menu, "open", _open_tty_with_fallback)  # noqa: B010
    _PATCHED_TTY_FALLBACK = True


_apply_safe_search_len_patch()
_apply_cancellable_read_patch()
_apply_vim_page_keys_patch()
_apply_vim_search_patch()
_apply_theme_style_patch()
_apply_ansi_width_patch()
_apply_colored_entries_patch()
_apply_tty_fallback_patch()
_apply_thread_signal_patch()


def _build_menu(
    options: list[T],
    title: str | None = None,
    *,
    multi_select: bool = False,
    search: bool = False,
    search_key: str | None = "/",
    vim_search: bool = False,
    show_search_hint: bool = True,
    status_bar: str | None = None,
    preview_command: Callable[[str], str] | str | None = None,
    preview_size: float | None = 0.70,
    title_style: str | None = None,
    highlight_style: str | None = None,
    selector_style: str | None = None,
    selector: str = "> ",
    default: T | list[T] | None = None,
    entry_renderer: Callable[[str], str] | None = None,
    clear_screen: bool | None = None,
    clear_menu_on_exit: bool | None = None,
    accept_keys: tuple[str, ...] = ("enter",),
) -> Any:
    display_options = [str(opt) for opt in options]
    default_indices = _default_indices(
        options,
        default,
        multi_select=multi_select,
    )

    preview_command_value = preview_command
    preview_size_value = 0.25
    if preview_command is not None:
        terminal_lines = shutil.get_terminal_size((80, 24)).lines
        title_lines_count = 0
        if isinstance(title, str):
            title_lines_count = len(title.split("\n"))
        elif title is not None:
            title_lines_count = len(tuple(title))

        status_bar_lines_count = 0
        if isinstance(status_bar, str):
            status_bar_lines_count = len(status_bar.split("\n"))
        elif callable(status_bar):
            status_bar_lines_count = 1
        elif status_bar is not None:
            status_bar_lines_count = len(tuple(status_bar))

        search_lines_count = 1 if search else 0
        min_menu_lines = 5
        available_preview_lines = max(
            0,
            terminal_lines
            - (
                title_lines_count
                + status_bar_lines_count
                + search_lines_count
                + min_menu_lines
            ),
        )

        if available_preview_lines < 3 or terminal_lines <= 0:
            preview_command_value = None
            preview_size_value = 0.25
        else:
            max_preview_size = available_preview_lines / terminal_lines
            preview_size_value = min(
                preview_size if preview_size is not None else 0.25,
                max_preview_size,
            )
    search_key_value = search_key if search else "/"
    show_search_hint_value = show_search_hint if search else False
    clear_screen_value = clear_screen if clear_screen is not None else False
    clear_menu_on_exit_value = (
        clear_menu_on_exit if clear_menu_on_exit is not None else True
    )
    menu_highlight_style = (
        (_custom_style_name(highlight_style),)
        if highlight_style is not None
        else ("usecli_bg_primary", "usecli_background", "bold")
    )
    cursor_style = (
        (_custom_style_name(selector_style),)
        if selector_style is not None
        else ("usecli_primary", "bold")
    )

    terminal_menu_class = cast(Any, TerminalMenu)
    default_kwargs: dict[str, Any] = {}
    if default is not None:
        default_kwargs["cursor_index"] = default_indices[0] if default_indices else None
        if multi_select:
            default_kwargs["preselected_entries"] = default_indices
    menu = terminal_menu_class(
        display_options,
        title=title,
        multi_select=multi_select,
        show_multi_select_hint=multi_select,
        menu_cursor=selector,
        menu_cursor_style=cursor_style,
        menu_highlight_style=menu_highlight_style,
        search_highlight_style=("usecli_bg_accent", "usecli_background", "bold"),
        status_bar_style=("usecli_dim", "usecli_foreground"),
        multi_select_cursor_style=cursor_style,
        multi_select_cursor_brackets_style=("usecli_muted",),
        multi_select_select_on_accept=False,
        multi_select_empty_ok=True,
        status_bar=status_bar,
        search_key=search_key_value,
        show_search_hint=show_search_hint_value,
        preview_command=preview_command_value,
        preview_size=preview_size_value,
        clear_screen=clear_screen_value,
        clear_menu_on_exit=clear_menu_on_exit_value,
        accept_keys=accept_keys,
        **default_kwargs,
    )

    if vim_search:
        menu._vim_search_mode = True
        search_obj = getattr(menu, "_search", None)
        if search_obj is not None:
            search_obj._vim_input_active = False
            menu._show_search_hint_text = '(Press "/" to search)'

    if title_style:
        title_lines = getattr(menu, "_title_lines", None)
        if isinstance(title_lines, (list, tuple)):
            menu._title_lines = [f"{title_style}{line}\033[0m" for line in title_lines]

    if entry_renderer is not None:
        view_obj = getattr(menu, "_view", None)
        if view_obj is not None:
            view_obj._usecli_entry_renderer = entry_renderer

    return menu


def _collect_selection(
    options: list[T],
    menu: Any,
    result: Any,
    *,
    multi_select: bool,
) -> MenuSelection[T]:
    selection: MenuSelection[T] = MenuSelection()
    selection.accept_key = getattr(menu, "chosen_accept_key", None)
    selection.cancelled = result is None

    # Handle different return types from TerminalMenu
    if result is None:
        # User cancelled (Ctrl+C or Escape)
        return selection

    if multi_select:
        if isinstance(result, int):
            # Single selection in multi-select mode shouldn't happen,
            # but handle it gracefully
            selection.append(options[result])
        elif isinstance(result, tuple):
            # Multi-select result - empty tuple means nothing selected
            selection.extend(options[idx] for idx in result)
    elif isinstance(result, int):
        selection.append(options[result])

    return selection


def _render_styled_text(text: Any) -> Any:
    """Render Rich markup, Text, or renderables to ANSI."""
    if (
        text is None
        or (isinstance(text, str) and not text)
        or isinstance(text, (list, tuple))
    ):
        return text
    from io import StringIO

    from rich.console import Console

    buffer = StringIO()
    Console(
        file=buffer,
        force_terminal=True,
        color_system="truecolor",
        highlight=False,
        markup=True,
    ).print(text, end="", soft_wrap=True)
    return buffer.getvalue()


def _show_selection_summary(
    title: str | None,
    selection: list[T],
    *,
    show_title: bool,
    show_selection: bool,
    selection_prefix: str = "",
    title_style: str | None = None,
) -> None:
    """Print the retained title and selected items after the menu closes."""
    if not selection:
        return
    lines: list[str] = []
    if show_title and isinstance(title, str) and title:
        if title_style:
            lines.extend(f"{title_style}{line}\033[0m" for line in title.split("\n"))
        else:
            lines.append(title)
    if show_selection:
        lines.extend(f"{selection_prefix}{item}" for item in selection)
    if not lines:
        return
    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()


def _prepare_terminal_menu(
    options: list[T],
    title: RenderableType | None,
    *,
    multi_select: bool,
    search: bool,
    search_key: str | None,
    vim_search: bool,
    show_search_hint: bool,
    status_bar: str | None,
    preview_command: Callable[[str], str] | str | None,
    preview_size: float | None,
    title_style: str | None,
    highlight_style: str | None,
    selector_style: str | None,
    selector: str,
    default: T | list[T] | None,
    entry_renderer: Callable[[str], str] | None,
    clear_screen: bool | None,
    clear_menu_on_exit: bool | None,
    accept_keys: tuple[str, ...],
) -> tuple[Any, Any]:
    """Build the terminal menu and render its display title."""
    display_title = _render_styled_text(title)
    menu = _build_menu(
        options,
        display_title,
        multi_select=multi_select,
        search=search,
        search_key=search_key,
        vim_search=vim_search,
        show_search_hint=show_search_hint,
        status_bar=status_bar,
        preview_command=preview_command,
        preview_size=preview_size,
        title_style=title_style,
        highlight_style=highlight_style,
        selector_style=selector_style,
        selector=selector,
        default=default,
        entry_renderer=entry_renderer,
        clear_screen=clear_screen,
        clear_menu_on_exit=clear_menu_on_exit,
        accept_keys=accept_keys,
    )
    return menu, display_title


def _finalize_terminal_menu(
    options: list[T],
    menu: Any,
    result: Any,
    display_title: Any,
    *,
    multi_select: bool,
    show_title: bool,
    show_selection: bool,
    selection_prefix: RenderableType,
    title_style: str | None,
    default: T | list[T] | None = None,
) -> MenuSelection[T]:
    """Collect the selection and print any requested summary lines."""
    selection = _collect_selection(
        options,
        menu,
        result,
        multi_select=multi_select,
    )
    _show_selection_summary(
        display_title,
        selection,
        show_title=show_title,
        show_selection=show_selection,
        selection_prefix=_render_styled_text(selection_prefix),
        title_style=title_style,
    )
    if not selection and result is None and default is not None:
        default_values = _normalize_default_values(
            default,
            multi_select=multi_select,
        )
        if default_values:
            selection.extend(cast(list[T], default_values))
            selection.cancelled = False
    return selection


async def _show_terminal_menu_async(menu: Any) -> Any:
    loop = asyncio.get_running_loop()
    cancel_event = threading.Event()
    menu._usecli_cancel_event = cancel_event
    future: asyncio.Future[Any] = loop.create_future()

    def _set_result(result: Any) -> None:
        if not future.done():
            future.set_result(result)

    def _set_exception(error: BaseException) -> None:
        if not future.done():
            future.set_exception(error)

    def _run() -> None:
        try:
            result = menu.show()
        except BaseException as error:  # noqa: BLE001 - forward cancellations too
            loop.call_soon_threadsafe(_set_exception, error)
        else:
            loop.call_soon_threadsafe(_set_result, result)

    thread = threading.Thread(
        target=_run,
        name="usecli-terminal-menu",
        daemon=True,
    )
    thread.start()

    resize_signal: int | None = getattr(_signal, "SIGWINCH", None)
    resize_installed = False
    if resize_signal is not None:

        def _handle_resize() -> None:
            if getattr(menu, "_reading_next_key", False):
                menu._paint_menu()
            else:
                menu._paint_before_next_read = True

        try:
            loop.add_signal_handler(resize_signal, _handle_resize)
            resize_installed = True
        except (NotImplementedError, RuntimeError, ValueError):
            pass

    try:
        return await future
    finally:
        if resize_installed and resize_signal is not None:
            loop.remove_signal_handler(resize_signal)
        if thread.is_alive():
            cancel_event.set()
            thread.join(timeout=2.0)


def terminal_menu(
    options: list[T],
    title: RenderableType | None = None,
    *,
    multi_select: bool = False,
    search: bool = False,
    search_key: str | None = "/",
    vim_search: bool = False,
    show_search_hint: bool = True,
    status_bar: str | None = None,
    preview_command: Callable[[str], str] | str | None = None,
    preview_size: float | None = 0.70,
    title_style: str | None = None,
    highlight_style: str | None = None,
    selector_style: str | None = None,
    selector: str = "> ",
    default: T | list[T] | None = None,
    entry_renderer: Callable[[str], str] | None = None,
    clear_screen: bool | None = None,
    clear_menu_on_exit: bool | None = None,
    accept_keys: tuple[str, ...] = ("enter",),
    show_title: bool = True,
    show_selection: bool = True,
    selection_prefix: RenderableType = "",
) -> list[T]:
    """Display an interactive terminal menu.

    Args:
        options: List of items to display in the menu.
        title: Optional title displayed above the menu. Accepts Rich markup,
            Rich ``Text``/renderables, or inline ANSI.
        multi_select: If True, allow selecting multiple items with spacebar.
                     If False, only single selection allowed.
        search: If True, enable interactive search.
        search_key: Key to activate search. Use None to search on any letter key.
        vim_search: If True, vim-style search input: escape or enter exits
            search input but keeps the filter, ``/`` edits it again and
            ``ctrl-u`` clears it.
            j/k navigate while search input is inactive.
        show_search_hint: If True, show the search hint text when search is enabled.
        status_bar: Optional status bar text shown below the menu.
        preview_command: Optional preview command or callable to render a preview.
        preview_size: Optional preview size as a fraction of terminal height.
        title_style: Optional ANSI sequence used to color the title.
        highlight_style: Optional style for the highlighted row. Accepts Rich
            style syntax with theme color words or hex colors, for example
            ``"bold black on accent"``. Defaults to the theme highlight.
        selector_style: Optional style for the selector icon. Accepts Rich
            style syntax with theme color words or hex colors. Defaults to the
            theme primary color.
        selector: String shown as the active-row selector icon. Defaults to
            ``"> "``; pass ``""`` to hide it.
        default: Optional default selection. Single-select accepts one value
            (``str``, ``int``, etc.) and starts with it highlighted; multi-select
            accepts one value or a list of values, starts with them checked, and
            returns a single-item default as a one-item list. In JSON mode it is
            returned without opening the menu; when the menu is cancelled it is
            returned as the fallback.
        entry_renderer: Optional callable that styles a menu entry for display.
            It is skipped for the active row and while a search is active.
        accept_keys: Keys that accept the menu. Defaults to ``("enter",)``;
            add ``"tab"`` to let callers tell Tab from Enter via the returned
            selection's ``accept_key`` attribute.
        show_title: If True, print the title after the menu closes. Defaults
            to True.
        show_selection: If True, print the selected item or items after the
            menu closes. Defaults to True.
        selection_prefix: Prefix printed before each selected item line.
            Accepts Rich markup, Rich ``Text``/renderables, or inline ANSI.
            Defaults to ``""``.

    Returns:
        List of selected items (empty if cancelled or nothing selected).
        - Single select: Returns list with one item, or empty list if cancelled.
        - Multi select: Returns list with all selected items, or empty list.

    Example:
        >>> # Single select
        >>> choices = show_menu(["option1", "option2", "option3"], title="Pick one:")
        >>> if choices:
        ...     print(f"You chose: {choices[0]}")
        >>>
        >>> # Multi select
        >>> choices = show_menu(["a", "b", "c"], title="Pick many:", multi_select=True)
        >>> print(f"You chose: {choices}")
    """
    if is_json_mode():
        default_values = _normalize_default_values(
            default,
            multi_select=multi_select,
        )
        if default_values is not None:
            return default_values
        raise NonInteractiveError("Interactive menu is unavailable in JSON mode")
    if not options:
        default_values = _normalize_default_values(
            default,
            multi_select=multi_select,
        )
        return default_values if default_values is not None else []

    menu, display_title = _prepare_terminal_menu(
        options,
        title,
        multi_select=multi_select,
        search=search,
        search_key=search_key,
        vim_search=vim_search,
        show_search_hint=show_search_hint,
        status_bar=status_bar,
        preview_command=preview_command,
        preview_size=preview_size,
        title_style=title_style,
        highlight_style=highlight_style,
        selector_style=selector_style,
        selector=selector,
        default=default,
        entry_renderer=entry_renderer,
        clear_screen=clear_screen,
        clear_menu_on_exit=clear_menu_on_exit,
        accept_keys=accept_keys,
    )
    result = menu.show()
    return _finalize_terminal_menu(
        options,
        menu,
        result,
        display_title,
        multi_select=multi_select,
        show_title=show_title,
        show_selection=show_selection,
        selection_prefix=selection_prefix,
        title_style=title_style,
        default=default,
    )


async def terminal_menu_async(
    options: list[T],
    title: RenderableType | None = None,
    *,
    multi_select: bool = False,
    search: bool = False,
    search_key: str | None = "/",
    vim_search: bool = False,
    show_search_hint: bool = True,
    status_bar: str | None = None,
    preview_command: Callable[[str], str] | str | None = None,
    preview_size: float | None = 0.70,
    title_style: str | None = None,
    highlight_style: str | None = None,
    selector_style: str | None = None,
    selector: str = "> ",
    default: T | list[T] | None = None,
    entry_renderer: Callable[[str], str] | None = None,
    clear_screen: bool | None = None,
    clear_menu_on_exit: bool | None = None,
    accept_keys: tuple[str, ...] = ("enter",),
    show_title: bool = True,
    show_selection: bool = True,
    selection_prefix: RenderableType = "",
) -> list[T]:
    """Display an interactive terminal menu without blocking the event loop.

    Accepts the same options and returns the same selections as
    :func:`terminal_menu`. Terminal I/O runs in a worker thread while the
    awaiting event loop keeps processing other tasks. Cancelling the awaiting
    task unwinds the menu and restores the terminal.
    """
    if is_json_mode():
        default_values = _normalize_default_values(
            default,
            multi_select=multi_select,
        )
        if default_values is not None:
            return default_values
        raise NonInteractiveError("Interactive menu is unavailable in JSON mode")
    if not options:
        default_values = _normalize_default_values(
            default,
            multi_select=multi_select,
        )
        return default_values if default_values is not None else []

    menu, display_title = _prepare_terminal_menu(
        options,
        title,
        multi_select=multi_select,
        search=search,
        search_key=search_key,
        vim_search=vim_search,
        show_search_hint=show_search_hint,
        status_bar=status_bar,
        preview_command=preview_command,
        preview_size=preview_size,
        title_style=title_style,
        highlight_style=highlight_style,
        selector_style=selector_style,
        selector=selector,
        default=default,
        entry_renderer=entry_renderer,
        clear_screen=clear_screen,
        clear_menu_on_exit=clear_menu_on_exit,
        accept_keys=accept_keys,
    )
    result = await _show_terminal_menu_async(menu)
    return _finalize_terminal_menu(
        options,
        menu,
        result,
        display_title,
        multi_select=multi_select,
        show_title=show_title,
        show_selection=show_selection,
        selection_prefix=selection_prefix,
        title_style=title_style,
        default=default,
    )
