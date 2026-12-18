"""InitCommand - Initialize usecli in the current project."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Annotated

import typer
from jinja2 import Template
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt

from usecli.cli.config.colors import COLOR
from usecli.cli.core.base_command import BaseCommand
from usecli.cli.core.exceptions import UsecliBadParameter
from usecli.cli.core.ui.title import get_figlet, render_figlet_title, render_plain_title
from usecli.cli.core.validators import validate_command_name
from usecli.cli.utils.interactive.terminal_menu import terminal_menu
from usecli.shared.config.globals import TEMPLATES_DIR, THEMES_DIR, USECLI_CONFIG_TOML
from usecli.shared.config.manager import ConfigManager

console = Console()

DEFAULT_PROJECT_VERSION = "0.1.0"


class InitCommand(BaseCommand):
    def visible(self) -> bool:
        command_name = os.path.basename(sys.argv[0]) if sys.argv else ""
        return command_name == "usecli"

    def signature(self) -> str:
        return "init"

    def description(self) -> str:
        return "Initialize usecli in the current project"

    def _ensure_build_system(self, pyproject_path: Path) -> bool:
        if not pyproject_path.exists():
            return False

        content = pyproject_path.read_text()
        if "[build-system]" in content:
            return False

        build_system = (
            "[build-system]\n"
            'requires = ["setuptools>=68", "wheel"]\n'
            'build-backend = "setuptools.build_meta"\n'
        )
        pyproject_path.write_text(content.rstrip() + f"\n\n{build_system}\n")
        return True

    def _add_setuptools_package_discovery(
        self, pyproject_path: Path, commands_dir: str
    ) -> bool:
        if not pyproject_path.exists():
            return False

        content = pyproject_path.read_text()
        if "[tool.setuptools.packages.find]" in content:
            return False

        parts = Path(commands_dir).parts
        if not parts:
            return False

        root_package = parts[0]
        discovery_block = (
            "[tool.setuptools.packages.find]\n"
            'where = ["."]\n'
            f'include = ["{root_package}*"]\n\n'
        )

        content = content.rstrip() + f"\n\n{discovery_block}"

        pyproject_path.write_text(content)
        return True

    def _add_setuptools_package_data(
        self, pyproject_path: Path, commands_dir: str
    ) -> bool:
        if not pyproject_path.exists():
            return False

        content = pyproject_path.read_text()
        if "[tool.setuptools.package-data]" in content:
            return False

        parts = Path(commands_dir).parts
        if not parts:
            return False

        # setuptools only ships .py files by default. init scaffolds
        # usecli.config.toml, a make-command template (.j2), and a default
        # theme (.toml) inside this package - without this declaration a
        # non-editable install of the scaffolded project silently drops all
        # three, and command discovery/theming then fail with no error.
        root_package = parts[0]
        package_data_block = (
            "[tool.setuptools.package-data]\n"
            f'{root_package} = ["**/*.toml", "**/*.j2", "**/*.md"]\n\n'
        )

        content = content.rstrip() + f"\n\n{package_data_block}"

        pyproject_path.write_text(content)
        return True

    def _write_usecli_config(
        self,
        config_path: Path,
        config_content: str,
        force: bool,
    ) -> str:
        existed = config_path.exists()
        if existed and not force:
            should_overwrite = Confirm.ask(
                f"[{COLOR.WARNING}]usecli.config.toml already exists at {config_path}.[/{COLOR.WARNING}]\n"
                "Overwrite it with the new settings from this init run?",
                default=True,
            )
            if not should_overwrite:
                return "skipped"

        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(config_content.rstrip() + "\n")
        return "updated" if existed else "created"

    def _should_skip_config_path(self, path: Path) -> bool:
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        if any(part in ConfigManager._SKIP_DIRS for part in resolved.parts):
            return True
        try:
            resolved.relative_to(Path(sys.prefix).resolve())
        except ValueError:
            return False
        return True

    def _resolve_config_path(self, value: str, project_root: Path) -> Path:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = project_root / path
        if path.exists() and path.is_dir():
            return (path / USECLI_CONFIG_TOML).resolve()
        if not path.exists() and path.suffix == "":
            return (path / USECLI_CONFIG_TOML).resolve()
        return path.resolve()

    def _ensure_project_scripts(
        self, pyproject_path: Path, command_name: str, force: bool
    ) -> str:
        if not pyproject_path.exists():
            return "missing"

        content = pyproject_path.read_text()
        entry_line = f'{command_name} = "usecli:main"'
        section_pattern = r"\[project\.scripts\].*?(?=\n\[|\Z)"
        match = re.search(section_pattern, content, flags=re.DOTALL)

        if not match:
            new_content = content.rstrip() + f"\n\n[project.scripts]\n{entry_line}\n"
            pyproject_path.write_text(new_content)
            return "added"

        block = match.group(0)
        entry_pattern = (
            rf"^\s*{re.escape(command_name)}\s*=\s*[\"\'](?P<target>[^\"\']+)[\"\']\s*$"
        )
        entry_match = re.search(entry_pattern, block, flags=re.MULTILINE)

        if entry_match:
            target = entry_match.group("target")
            if target == "usecli:main":
                return "unchanged"

            if not force:
                should_overwrite = Confirm.ask(
                    f"[{COLOR.WARNING}]Existing [project.scripts] entry for '{command_name}' points to '{target}'.[/{COLOR.WARNING}]\n"
                    "Overwrite it with 'usecli:main'?",
                    default=False,
                )
                if not should_overwrite:
                    return "skipped"

            updated_block = re.sub(
                entry_pattern,
                entry_line,
                block,
                flags=re.MULTILINE,
            )
            new_content = (
                content[: match.start()] + updated_block + content[match.end() :]
            )
            pyproject_path.write_text(new_content)
            return "updated"

        updated_block = block.rstrip() + f"\n{entry_line}\n"
        new_content = content[: match.start()] + updated_block + content[match.end() :]
        pyproject_path.write_text(new_content)
        return "added"

    def _ensure_package_init_files(self, commands_path: Path, cwd: Path) -> bool:
        created = False
        init_paths = [commands_path / "__init__.py"]
        if commands_path.parent != cwd:
            init_paths.append(commands_path.parent / "__init__.py")

        for init_path in init_paths:
            if not init_path.exists():
                init_path.touch()
                created = True

        return created

    def _find_project_root_for_init(self, start_dir: Path) -> Path:
        current = start_dir.resolve()
        git_root: Path | None = None
        while True:
            if (current / "pyproject.toml").exists():
                return current
            if (current / USECLI_CONFIG_TOML).exists():
                return current
            git_dir = current / ".git"
            if git_dir.exists():
                git_root = current
                break
            parent = current.parent
            if parent == current:
                break
            current = parent
        return (git_root or start_dir).resolve()

    def _find_pyproject_path_for_init(self, start_dir: Path) -> Path | None:
        current = start_dir.resolve()
        while True:
            pyproject_path = current / "pyproject.toml"
            if pyproject_path.exists():
                return pyproject_path
            parent = current.parent
            if parent == current:
                break
            current = parent
        return None

    def _derive_templates_dir(self, commands_dir: str) -> str:
        commands_path = Path(commands_dir)
        parent = commands_path.parent
        if commands_path.is_absolute():
            return str(parent / "templates")
        if parent == Path("."):
            return "templates"
        return str(parent / "templates")

    def _derive_themes_dir(self, commands_dir: str) -> str:
        commands_path = Path(commands_dir)
        parent = commands_path.parent
        if commands_path.is_absolute():
            return str(parent / "themes")
        if parent == Path("."):
            return "themes"
        return str(parent / "themes")

    def _derive_skills_dir(self, commands_dir: str) -> str:
        commands_path = Path(commands_dir)
        parent = commands_path.parent
        if commands_path.is_absolute():
            return str(parent / "skills")
        if parent == Path("."):
            return "skills"
        return str(parent / "skills")

    def _infer_commands_dir(self, project_root: Path) -> str:
        src_dir = project_root / "src"
        if src_dir.exists() and src_dir.is_dir():
            packages = [
                d
                for d in src_dir.iterdir()
                if d.is_dir() and not d.name.startswith((".", "_"))
            ]
            if len(packages) == 1:
                package_name = packages[0].name
                return f"src/{package_name}/cli/commands"
        pyproject_path = project_root / "pyproject.toml"
        if pyproject_path.exists():
            try:
                data = tomllib.loads(pyproject_path.read_text())
                project_name = data.get("project", {}).get("name")
                if project_name:
                    package_name = project_name.replace("-", "_").replace(" ", "_")
                    if (project_root / package_name).is_dir():
                        return f"{package_name}/cli/commands"
            except (tomllib.TOMLDecodeError, OSError):
                pass
        return "cli/commands"

    def _get_existing_usecli_script_name(self, pyproject_path: Path) -> str | None:
        if not pyproject_path.exists():
            return None

        try:
            data = tomllib.loads(pyproject_path.read_text())
        except (tomllib.TOMLDecodeError, OSError):
            return None

        scripts = data.get("project", {}).get("scripts", {})
        if not isinstance(scripts, dict):
            return None

        for name, target in scripts.items():
            if target == "usecli:main":
                return name

        return None

    def _sync_environment(self, cwd: Path, command_name: str) -> None:
        uv_path = shutil.which("uv")
        if uv_path:
            venv_path = cwd / ".venv"
            if not venv_path.exists():
                return
            result = subprocess.run(
                [uv_path, "sync"],
                capture_output=True,
                text=True,
                cwd=cwd,
                check=False,
            )
            if result.returncode == 0:
                console.print(
                    f"[{COLOR.SUCCESS}]Synced environment with '{command_name}' entry point[/{COLOR.SUCCESS}]"
                )
            else:
                console.print(
                    f"[{COLOR.WARNING}]Failed to sync environment. Run 'uv sync'[/{COLOR.WARNING}]"
                )
            return

        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", "-e", "."],
            capture_output=True,
            text=True,
            cwd=cwd,
            check=False,
        )
        if result.returncode == 0:
            console.print(
                f"[{COLOR.SUCCESS}]Installed CLI with pip for '{command_name}' entry point[/{COLOR.SUCCESS}]"
            )
        else:
            console.print(
                f"[{COLOR.WARNING}]Failed to install with pip. Run 'pip install -e .'[/{COLOR.WARNING}]"
            )

    def _install_usecli_skill(
        self,
        project_root: Path,
        *,
        force: bool,
        scope: str = "project",
        agents: list[str] | None = None,
        quiet: bool = False,
    ) -> list[dict[str, str]]:
        from usecli.cli.commands.defaults.skill.install_command import (
            install_framework_skill,
        )

        results = install_framework_skill(
            self.app,
            project_root=project_root,
            agents=agents,
            scope=scope,
            force=force,
        )
        data = [
            {
                "skill": result.skill,
                "agent": result.agent,
                "path": str(result.path),
                "status": result.status,
            }
            for result in results
        ]
        if not quiet:
            self._print_skill_install(data)
        return data

    def _print_skill_install(self, results: list[dict[str, str]]) -> None:
        if not results:
            return
        console.print()
        for result in results:
            status = result["status"]
            if status.startswith("error:"):
                color = COLOR.ERROR
            elif status in {"installed", "updated", "adopted", "already_installed"}:
                color = COLOR.SUCCESS
            else:
                color = COLOR.WARNING
            console.print(
                f"  [{color}]{status}[/{color}] "
                f"{result['skill']} -> {result['agent']} {result['path']}"
            )
        console.print()

    def _get_project_name_from_pyproject(self, pyproject_path: Path) -> str | None:
        if not pyproject_path.exists():
            return None

        try:
            data = tomllib.loads(pyproject_path.read_text())
        except (tomllib.TOMLDecodeError, OSError):
            return None

        return data.get("project", {}).get("name")

    def _get_project_version_from_pyproject(self, pyproject_path: Path) -> str | None:
        if not pyproject_path.exists():
            return None

        try:
            data = tomllib.loads(pyproject_path.read_text())
        except (tomllib.TOMLDecodeError, OSError):
            return None

        version = data.get("project", {}).get("version")
        return version if isinstance(version, str) and version.strip() else None

    def _prompt_command_name(self, command_name: str) -> str:
        prompt_text = (
            f"[bold {COLOR.SECONDARY}]CLI command name[/bold {COLOR.SECONDARY}]"
            " (entry point users run, e.g. mycli)"
        )
        first_attempt = True
        while True:
            if not first_attempt:
                console.print()
            first_attempt = False
            value = Prompt.ask(prompt_text, default=command_name)
            try:
                return validate_command_name(value)
            except UsecliBadParameter as error:
                error.show()

    def _get_figlet_fonts(self) -> list[str]:
        """Get a list of available figlet fonts; empty when pyfiglet is absent."""

        figlet = get_figlet()
        if figlet is None:
            return []
        return sorted(figlet.FigletFont.getFonts())

    def _hex_to_rgb(self, value: str) -> tuple[int, int, int] | None:
        if not isinstance(value, str):
            return None
        value = value.strip()
        if not value:
            return None
        value = value.removeprefix("#")
        if len(value) == 3:
            value = "".join(ch * 2 for ch in value)
        if len(value) != 6:
            return None
        try:
            r = int(value[0:2], 16)
            g = int(value[2:4], 16)
            b = int(value[4:6], 16)
        except ValueError:
            return None
        return r, g, b

    def _ansi_from_hex(self, value: str, *, background: bool = False) -> str | None:
        rgb = self._hex_to_rgb(value)
        if rgb is None:
            return None
        r, g, b = rgb
        prefix = "48" if background else "38"
        return f"\033[{prefix};2;{r};{g};{b}m"

    def _load_theme_colors(self, theme_path: Path) -> dict[str, str]:
        try:
            data = tomllib.loads(theme_path.read_text())
        except (tomllib.TOMLDecodeError, OSError):
            return {}
        colors = data.get("colors", {})
        if not isinstance(colors, dict):
            return {}
        return {key: value for key, value in colors.items() if isinstance(value, str)}

    def _format_theme_color_line(
        self, label: str, value: str, *, background: bool = False
    ) -> str:
        ansi = self._ansi_from_hex(value, background=background) if value else None
        reset = "\033[0m" if ansi else ""
        if ansi:
            if background:
                swatch = f"{ansi}##{reset}"
            else:
                swatch = f"{ansi}##{reset}"
        else:
            swatch = "##"
        display_value = value if value else "--"
        return f"{label:<16} {swatch} {display_value}"

    def _render_theme_preview(self, theme_path: Path | None) -> str:
        if theme_path is None:
            return "Theme preview unavailable."
        colors = self._load_theme_colors(theme_path)
        lines = [f"Theme: {theme_path.stem}", ""]
        palette = [
            ("primary", "Primary", False),
            ("secondary", "Secondary", False),
            ("accent", "Accent", False),
            ("success", "Success", False),
            ("warning", "Warning", False),
            ("error", "Error", False),
            ("info", "Info", False),
            ("foreground", "Foreground", False),
            ("foreground_muted", "Muted", False),
            ("background", "Background", True),
            ("border", "Border", False),
            ("panel_primary", "Panel Primary", False),
            ("panel_secondary", "Panel Secondary", False),
            ("panel_accent", "Panel Accent", False),
            ("command", "Command", False),
            ("option", "Option", False),
            ("link", "Link", False),
            ("prompt", "Prompt", False),
        ]
        for key, label, background in palette:
            lines.append(
                self._format_theme_color_line(
                    label, colors.get(key, ""), background=background
                )
            )
        return "\n".join(lines)

    def _get_theme_files(self, themes_path: Path) -> list[Path]:
        theme_dirs = [themes_path, THEMES_DIR]
        theme_map: dict[str, Path] = {}
        for theme_dir in theme_dirs:
            if not theme_dir.exists():
                continue
            for path in theme_dir.glob("*.toml"):
                if not path.is_file():
                    continue
                name = path.stem
                if name not in theme_map:
                    theme_map[name] = path
        return [
            theme_map[name]
            for name in sorted(
                theme_map.keys(),
                key=lambda name: (name.lower() != "default", name.lower()),
            )
        ]

    def _prompt_theme(self, themes_path: Path, default_theme: str = "default") -> str:
        theme_files = self._get_theme_files(themes_path)
        if not theme_files:
            return default_theme
        theme_names = [path.stem for path in theme_files]
        theme_map = {path.stem: path for path in theme_files}
        console.print(
            f"[bold {COLOR.SECONDARY}]Select a theme for your CLI[/bold {COLOR.SECONDARY}]"
        )
        selection = terminal_menu(
            theme_names,
            search=True,
            search_key="/",
            show_search_hint=False,
            status_bar="Enter = select | / = search | J/K = move | D/U = page | Esc = quit",
            preview_command=lambda value: self._render_theme_preview(
                theme_map.get(value)
            ),
            preview_size=0.70,
            show_title=False,
            show_selection=False,
        )
        selected_theme = selection[0] if selection else default_theme
        console.print()
        console.print(
            f"[bold {COLOR.PRIMARY}]Selected theme:[/bold {COLOR.PRIMARY}] {selected_theme}"
        )
        return selected_theme

    def _prompt_title_font(self, title: str, default_font: str = "big") -> str:
        figlet = get_figlet()
        if figlet is None:
            return default_font
        fonts = self._get_figlet_fonts()
        console.print(
            f"[bold {COLOR.SECONDARY}]Select a figlet font for your CLI title[/bold {COLOR.SECONDARY}]"
        )
        selection = terminal_menu(
            fonts,
            search=True,
            search_key="/",
            show_search_hint=False,
            status_bar="Enter = select | / = search | J/K = move | D/U = page | Esc = quit",
            preview_command=lambda value: render_figlet_title(figlet, title, value),
            preview_size=0.70,
            show_title=False,
            show_selection=False,
        )
        selected_font = selection[0] if selection else default_font
        console.print()
        console.print(
            f"[bold {COLOR.PRIMARY}]Selected title font:[/bold {COLOR.PRIMARY}] {selected_font}"
        )
        return selected_font

    def _create_full_pyproject_toml(
        self,
        pyproject_path: Path,
        command_name: str,
        title: str,
        description: str,
        commands_dir: str,
        title_font: str | None = None,
    ) -> None:
        parts = Path(commands_dir).parts
        root_package = parts[0] if parts else "src"
        project_name = pyproject_path.parent.name
        usecli_dependency = "usecli[figlet]" if title_font else "usecli"

        pyproject_content = f'''[project]
name = "{project_name}"
version = "{DEFAULT_PROJECT_VERSION}"
description = "{description}"
readme = "README.md"
requires-python = ">=3.10"
dependencies = [
    "{usecli_dependency}",
]
license = "MIT"

[project.scripts]
{command_name} = "usecli:main"

[build-system]
requires = ["setuptools>=68", "wheel"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["."]
include = ["{root_package}*"]

[tool.setuptools.package-data]
{root_package} = ["**/*.toml", "**/*.j2", "**/*.md"]
'''

        pyproject_path.write_text(pyproject_content)

    def _handle_json_mode(
        self,
        *,
        title: str,
        description: str,
        commands_dir: str | None,
        templates_dir: str | None,
        themes_dir: str | None,
        config_path: str | None,
        command_name: str,
        force: bool,
        theme: str | None,
        title_font: str | None,
        title_extra_top_space: bool = True,
        title_extra_bottom_space: bool = True,
        show_description: bool | None = None,
        show_version: bool | None = None,
        skills_dir: str | None = None,
        install_skill: bool | None = None,
    ) -> dict[str, object]:
        from usecli.cli.core.runtime import NonInteractiveError

        if not isinstance(skills_dir, str):
            skills_dir = None

        missing: list[str] = []
        if not command_name or command_name == "usecli":
            missing.append("--command-name")
        if not title or title == "Use CLI":
            missing.append("--title")
        if not description or description == "A custom CLI tool":
            missing.append("--description")
        if not theme:
            missing.append("--theme")
        if get_figlet() is not None and not title_font:
            missing.append("--title-font")
        if missing:
            raise NonInteractiveError(
                f"JSON mode requires explicit values: {', '.join(missing)}"
            )

        try:
            validate_command_name(command_name)
        except UsecliBadParameter as error:
            raise NonInteractiveError(str(error)) from error

        cwd = Path.cwd()
        project_root = self._find_project_root_for_init(cwd)
        pyproject_path = self._find_pyproject_path_for_init(cwd) or (
            project_root / "pyproject.toml"
        )

        if commands_dir is None:
            commands_dir = self._infer_commands_dir(project_root)

        commands_path = (
            Path(commands_dir)
            if Path(commands_dir).is_absolute()
            else project_root / commands_dir
        )
        if templates_dir is None:
            templates_dir = self._derive_templates_dir(commands_dir)
        if themes_dir is None:
            themes_dir = self._derive_themes_dir(commands_dir)
        if skills_dir is None:
            skills_dir = self._derive_skills_dir(commands_dir)
        templates_path = (
            Path(templates_dir)
            if Path(templates_dir).is_absolute()
            else project_root / templates_dir
        )
        themes_path = (
            Path(themes_dir)
            if Path(themes_dir).is_absolute()
            else project_root / themes_dir
        )
        skills_path = (
            Path(skills_dir)
            if Path(skills_dir).is_absolute()
            else project_root / skills_dir
        )

        commands_path.mkdir(parents=True, exist_ok=True)
        templates_path.mkdir(parents=True, exist_ok=True)
        themes_path.mkdir(parents=True, exist_ok=True)
        skills_path.mkdir(parents=True, exist_ok=True)
        self._ensure_package_init_files(commands_path, cwd)

        make_template_path = templates_path / "command.py.j2"
        if not make_template_path.exists():
            shutil.copy(TEMPLATES_DIR / "command.py.j2", make_template_path)

        theme_template_path = themes_path / "default.toml"
        if not theme_template_path.exists() and (THEMES_DIR / "default.toml").exists():
            shutil.copy(THEMES_DIR / "default.toml", theme_template_path)

        scripts_status: str | None = None
        usecli_config_status: str | None = None

        if pyproject_path.exists():
            scripts_status = self._ensure_project_scripts(
                pyproject_path, command_name, force=True
            )
            self._ensure_build_system(pyproject_path)
            self._add_setuptools_package_discovery(pyproject_path, commands_dir)
            self._add_setuptools_package_data(pyproject_path, commands_dir)
            if scripts_status in {"added", "updated", "unchanged"}:
                self._sync_environment(project_root, command_name)
        else:
            self._create_full_pyproject_toml(
                pyproject_path,
                command_name,
                title,
                description,
                commands_dir,
                title_font=title_font,
            )
            scripts_status = "added"
            self._sync_environment(project_root, command_name)

        if config_path is not None:
            resolved_config_path = self._resolve_config_path(config_path, project_root)
        else:
            config_root = project_root
            if commands_path.parent != project_root:
                config_root = commands_path.parent
            existing_config = ConfigManager._find_usecli_config_in_tree(
                project_root,
                config_root,
                skip_venv=True,
            )
            if existing_config is None or self._should_skip_config_path(
                existing_config
            ):
                existing_config = config_root / USECLI_CONFIG_TOML
            resolved_config_path = (
                existing_config
                if existing_config.exists()
                else config_root / USECLI_CONFIG_TOML
            )
            if self._should_skip_config_path(resolved_config_path):
                resolved_config_path = config_root / USECLI_CONFIG_TOML

        config_dir = resolved_config_path.parent
        config_commands_dir = os.path.relpath(commands_path, start=config_dir)
        config_templates_dir = os.path.relpath(templates_path, start=config_dir)
        config_themes_dir = os.path.relpath(themes_path, start=config_dir)
        config_skills_dir = os.path.relpath(skills_path, start=config_dir)

        template_path = (
            Path(__file__).parent.parent / "templates" / "usecli.config.toml.j2"
        )
        template_content = template_path.read_text()
        template = Template(template_content, trim_blocks=True, lstrip_blocks=True)

        if show_description is None:
            show_description = get_figlet() is None or not title_font
        if show_version is None:
            show_version = get_figlet() is None or not title_font

        config_content = template.render(
            title=title,
            description=description,
            commands_dir=config_commands_dir,
            templates_dir=config_templates_dir,
            themes_dir=config_themes_dir,
            skills_dir=config_skills_dir,
            title_font=title_font,
            theme=theme,
            command_name=command_name,
            title_extra_top_space=title_extra_top_space,
            title_extra_bottom_space=title_extra_bottom_space,
            show_description=show_description,
            show_version=show_version,
        )

        usecli_config_status = self._write_usecli_config(
            resolved_config_path, config_content, force=True
        )
        skill_install: list[dict[str, str]] = []
        if install_skill:
            skill_install = self._install_usecli_skill(
                project_root,
                force=force,
                quiet=True,
            )

        return {
            "command_name": command_name,
            "title": title,
            "description": description,
            "commands_dir": commands_dir,
            "templates_dir": templates_dir,
            "themes_dir": themes_dir,
            "skills_dir": skills_dir,
            "theme": theme,
            "title_font": title_font,
            "title_extra_top_space": title_extra_top_space,
            "title_extra_bottom_space": title_extra_bottom_space,
            "show_description": show_description,
            "show_version": show_version,
            "config_path": str(resolved_config_path),
            "scripts_status": scripts_status,
            "config_status": usecli_config_status,
            "skill_install": skill_install,
        }

    def handle(
        self,
        title: str = typer.Option("Use CLI", help="Title for your CLI"),
        description: str = typer.Option(
            "A custom CLI tool", help="Description for your CLI"
        ),
        commands_dir: str = typer.Option(None, help="Directory for custom commands"),
        templates_dir: str = typer.Option(
            None, "--templates-dir", help="Directory for scaffolding templates"
        ),
        themes_dir: str = typer.Option(
            None, "--themes-dir", help="Directory for theme TOML files"
        ),
        skills_dir: str = typer.Option(
            None, "--skills-dir", help="Directory for bundled Agent Skills"
        ),
        config_path: str = typer.Option(
            None, "--config-path", help="Path for usecli.config.toml"
        ),
        command_name: Annotated[
            str,
            typer.Option(
                "--command-name",
                "-c",
                help="Command name for your CLI entry point",
                callback=validate_command_name,
            ),
        ] = "usecli",
        force: bool = typer.Option(
            False, "--force", "-f", help="Overwrite existing config without prompting"
        ),
        theme: str = typer.Option(
            None, "--theme", help="Theme name (JSON mode only, default: 'default')"
        ),
        title_font: str = typer.Option(
            None,
            "--title-font",
            help="Figlet font for title (requires usecli[figlet]; JSON mode only, default: 'big')",
        ),
        title_extra_top_space: Annotated[
            bool,
            typer.Option(
                "--title-extra-top-space/--no-title-extra-top-space",
                help="Add a blank line above the title banner (default: enabled)",
            ),
        ] = True,
        title_extra_bottom_space: Annotated[
            bool,
            typer.Option(
                "--title-extra-bottom-space/--no-title-extra-bottom-space",
                help="Add a blank line below the title banner (default: enabled)",
            ),
        ] = True,
        show_description: Annotated[
            bool | None,
            typer.Option(
                "--show-description/--no-show-description",
                help=(
                    "Show the description below the title banner "
                    "(default: hidden with figlet, shown without)"
                ),
            ),
        ] = None,
        show_version: Annotated[
            bool | None,
            typer.Option(
                "--show-version/--no-show-version",
                help=(
                    "Show the version in the title banner "
                    "(default: hidden with figlet, shown without)"
                ),
            ),
        ] = None,
        install_skill: Annotated[
            bool | None,
            typer.Option(
                "--install-skill/--no-install-skill",
                help="Install the usecli skill for coding agents",
            ),
        ] = None,
        interactive: Annotated[
            bool,
            typer.Option(
                "--interactive",
                "-i",
                help="Run in interactive mode.",
            ),
        ] = False,
    ) -> dict[str, object] | None:
        from usecli.cli.core.runtime import is_json_mode

        if is_json_mode():
            return self._handle_json_mode(
                title=title,
                description=description,
                commands_dir=commands_dir,
                templates_dir=templates_dir,
                themes_dir=themes_dir,
                skills_dir=skills_dir,
                config_path=config_path,
                command_name=command_name,
                force=force,
                theme=theme,
                title_font=title_font,
                title_extra_top_space=title_extra_top_space,
                title_extra_bottom_space=title_extra_bottom_space,
                show_description=show_description,
                show_version=show_version,
                install_skill=install_skill,
            )

        cwd = Path.cwd()
        project_root = self._find_project_root_for_init(cwd)
        pyproject_path = self._find_pyproject_path_for_init(cwd) or (
            project_root / "pyproject.toml"
        )

        if commands_dir is None:
            commands_dir = self._infer_commands_dir(project_root)

        console.print()
        existing_command_name = self._get_existing_usecli_script_name(pyproject_path)
        if existing_command_name and command_name == "usecli":
            command_name = existing_command_name

        project_name = self._get_project_name_from_pyproject(pyproject_path)
        if project_name and command_name == "usecli":
            command_name = project_name
        if project_name and title == "Use CLI":
            title = project_name

        console.print()
        console.rule(
            title=f"[bold {COLOR.PRIMARY}]── CLI identity[/bold {COLOR.PRIMARY}]",
            align="left",
            style=COLOR.PRIMARY,
        )
        console.print()
        command_name = self._prompt_command_name(command_name)
        console.print()
        title = Prompt.ask(
            f"[bold {COLOR.SECONDARY}]CLI title[/bold {COLOR.SECONDARY}]"
            " (displayed in help and banner)",
            default=title if title != "Use CLI" else command_name,
        )
        console.print()
        description = Prompt.ask(
            f"[bold {COLOR.SECONDARY}]CLI description[/bold {COLOR.SECONDARY}]"
            " (short summary shown in help)",
            default=description,
        )
        console.print()
        console.rule(
            title=f"[bold {COLOR.PRIMARY}]── Project structure[/bold {COLOR.PRIMARY}]",
            align="left",
            style=COLOR.PRIMARY,
        )
        console.print()
        commands_dir = Prompt.ask(
            f"[bold {COLOR.SECONDARY}]Commands directory[/bold {COLOR.SECONDARY}]"
            " (where command modules live)",
            default=commands_dir,
        )
        console.print()
        templates_dir = Prompt.ask(
            f"[bold {COLOR.SECONDARY}]Templates directory[/bold {COLOR.SECONDARY}]"
            " (scaffolding templates for make:command)",
            default=self._derive_templates_dir(commands_dir),
        )
        console.print()
        themes_dir = Prompt.ask(
            f"[bold {COLOR.SECONDARY}]Themes directory[/bold {COLOR.SECONDARY}]"
            " (theme TOML files for styling)",
            default=self._derive_themes_dir(commands_dir),
        )
        console.print()
        if not isinstance(skills_dir, str):
            skills_dir = None
        skills_dir = Prompt.ask(
            f"[bold {COLOR.SECONDARY}]Skills directory[/bold {COLOR.SECONDARY}]"
            " (bundled Agent Skills for coding agents)",
            default=skills_dir or self._derive_skills_dir(commands_dir),
        )
        console.print()
        commands_path = (
            Path(commands_dir)
            if Path(commands_dir).is_absolute()
            else project_root / commands_dir
        )
        templates_path = (
            Path(templates_dir)
            if Path(templates_dir).is_absolute()
            else project_root / templates_dir
        )
        themes_path = (
            Path(themes_dir)
            if Path(themes_dir).is_absolute()
            else project_root / themes_dir
        )
        skills_path = (
            Path(skills_dir)
            if Path(skills_dir).is_absolute()
            else project_root / skills_dir
        )

        console.rule(
            title=f"[bold {COLOR.PRIMARY}]── Branding[/bold {COLOR.PRIMARY}]",
            align="left",
            style=COLOR.PRIMARY,
        )
        console.print()
        console.print()
        theme = self._prompt_theme(themes_path)
        console.print()
        figlet = get_figlet()
        title_font: str | None = None
        if figlet is not None:
            use_ascii_art = Confirm.ask(
                f"[bold {COLOR.SECONDARY}]Use ASCII art for the title logo?[/bold {COLOR.SECONDARY}]",
                default=True,
            )
            console.print(
                f"[bold {COLOR.PRIMARY}]Selected logo style:[/bold {COLOR.PRIMARY}] "
                f"{'ASCII art' if use_ascii_art else 'text only'}"
            )
            console.print()
            if use_ascii_art:
                title_font = self._prompt_title_font(title)
        if show_description is None:
            show_description = Confirm.ask(
                f"[bold {COLOR.SECONDARY}]Show the description below the title?[/bold {COLOR.SECONDARY}]",
                default=not bool(title_font),
            )
            console.print()
        if show_version is None:
            show_version = Confirm.ask(
                f"[bold {COLOR.SECONDARY}]Show the version in the title banner?[/bold {COLOR.SECONDARY}]",
                default=not bool(title_font),
            )
            console.print()
        version = (
            self._get_project_version_from_pyproject(pyproject_path)
            or DEFAULT_PROJECT_VERSION
        )
        if figlet is not None and title_font:
            title_text = render_figlet_title(figlet, title, title_font)
            if title_extra_top_space:
                console.print()
            console.print(f"[{COLOR.PRIMARY}]{title_text}")
            if show_version:
                console.print(
                    f" [{COLOR.SECONDARY}]v{version.removeprefix('v')}"
                    f"[/{COLOR.SECONDARY}]"
                )
            if show_description and description:
                console.print()
                console.print(
                    f" [{COLOR.FOREGROUND_MUTED}]{description}"
                    f"[/{COLOR.FOREGROUND_MUTED}]"
                )
            if title_extra_bottom_space:
                console.print()
        else:
            if figlet is None:
                console.print(
                    f"[{COLOR.FOREGROUND_MUTED}]pyfiglet is not installed; "
                    "the title is rendered as text. Install "
                    "usecli\\[figlet] for ASCII art fonts.[/]"
                )
            if title_extra_top_space:
                console.print()
            console.print(
                render_plain_title(
                    title,
                    description if show_description else None,
                    version if show_version else None,
                )
            )
            if title_extra_bottom_space:
                console.print()

        # Create the commands directory
        if not commands_path.exists():
            commands_path.mkdir(parents=True, exist_ok=True)
            console.print(
                f"[{COLOR.SUCCESS}]Created commands directory:[/{COLOR.SUCCESS}] {commands_path}"
            )
        else:
            console.print(
                f"[{COLOR.WARNING}]Commands directory already exists:[/{COLOR.WARNING}] {commands_path}"
            )

        if not templates_path.exists():
            templates_path.mkdir(parents=True, exist_ok=True)
            console.print(
                f"[{COLOR.SUCCESS}]Created templates directory:[/{COLOR.SUCCESS}] {templates_path}"
            )
        else:
            console.print(
                f"[{COLOR.WARNING}]Templates directory already exists:[/{COLOR.WARNING}] {templates_path}"
            )

        if not themes_path.exists():
            themes_path.mkdir(parents=True, exist_ok=True)
            console.print(
                f"[{COLOR.SUCCESS}]Created themes directory:[/{COLOR.SUCCESS}] {themes_path}"
            )
        else:
            console.print(
                f"[{COLOR.WARNING}]Themes directory already exists:[/{COLOR.WARNING}] {themes_path}"
            )

        if not skills_path.exists():
            skills_path.mkdir(parents=True, exist_ok=True)
            console.print(
                f"[{COLOR.SUCCESS}]Created skills directory:[/{COLOR.SUCCESS}] {skills_path}"
            )
        else:
            console.print(
                f"[{COLOR.WARNING}]Skills directory already exists:[/{COLOR.WARNING}] {skills_path}"
            )
        console.print()

        if self._ensure_package_init_files(commands_path, cwd):
            console.print(
                f"[{COLOR.SUCCESS}]Added __init__.py files for package discovery[/{COLOR.SUCCESS}]"
            )

        make_template_path = templates_path / "command.py.j2"
        if not make_template_path.exists():
            shutil.copy(TEMPLATES_DIR / "command.py.j2", make_template_path)
            console.print(
                f"[{COLOR.SUCCESS}]Added make command template:[/{COLOR.SUCCESS}] {make_template_path}"
            )
        else:
            console.print(
                f"[{COLOR.WARNING}]Make command template already exists:[/{COLOR.WARNING}] {make_template_path}"
            )

        theme_template_path = themes_path / "default.toml"
        if not theme_template_path.exists() and (THEMES_DIR / "default.toml").exists():
            shutil.copy(THEMES_DIR / "default.toml", theme_template_path)
            console.print(
                f"[{COLOR.SUCCESS}]Added default theme:[/{COLOR.SUCCESS}] {theme_template_path}"
            )
        elif theme_template_path.exists():
            console.print(
                f"[{COLOR.WARNING}]Default theme already exists:[/{COLOR.WARNING}] {theme_template_path}"
            )
        console.print()

        scripts_status: str | None = None
        usecli_config_status: str | None = None

        # Check if pyproject.toml exists
        if pyproject_path.exists():
            scripts_status = self._ensure_project_scripts(
                pyproject_path, command_name, force
            )
            if scripts_status == "added":
                console.print(
                    f"[{COLOR.SUCCESS}]Added [project.scripts] to {pyproject_path}[/{COLOR.SUCCESS}]"
                )
            elif scripts_status == "updated":
                console.print(
                    f"[{COLOR.SUCCESS}]Updated [project.scripts] in {pyproject_path}[/{COLOR.SUCCESS}]"
                )
            elif scripts_status == "skipped":
                console.print(
                    f"[{COLOR.WARNING}]Skipped [project.scripts] update.[/{COLOR.WARNING}]"
                )

            if self._ensure_build_system(pyproject_path):
                console.print(
                    f"[{COLOR.SUCCESS}]Added build-system to pyproject.toml[/{COLOR.SUCCESS}]"
                )
            if self._add_setuptools_package_discovery(pyproject_path, commands_dir):
                console.print(
                    f"[{COLOR.SUCCESS}]Added setuptools package discovery to pyproject.toml[/{COLOR.SUCCESS}]"
                )
            if self._add_setuptools_package_data(pyproject_path, commands_dir):
                console.print(
                    f"[{COLOR.SUCCESS}]Added setuptools package data to pyproject.toml[/{COLOR.SUCCESS}]"
                )

            if scripts_status in {"added", "updated", "unchanged"}:
                self._sync_environment(project_root, command_name)
        else:
            self._create_full_pyproject_toml(
                pyproject_path,
                command_name,
                title,
                description,
                commands_dir,
                title_font=title_font,
            )
            console.print(
                f"[{COLOR.SUCCESS}]Created {pyproject_path}[/{COLOR.SUCCESS}]"
            )
            scripts_status = "added"

            self._sync_environment(project_root, command_name)

        console.print()
        config_root = project_root
        if commands_path.parent != project_root:
            config_root = commands_path.parent
        existing_config = ConfigManager._find_usecli_config_in_tree(
            project_root,
            config_root,
            skip_venv=True,
        )
        if existing_config is None or self._should_skip_config_path(existing_config):
            existing_config = config_root / USECLI_CONFIG_TOML
        default_config_path = (
            existing_config
            if existing_config.exists()
            else config_root / USECLI_CONFIG_TOML
        )
        if self._should_skip_config_path(default_config_path):
            default_config_path = config_root / USECLI_CONFIG_TOML
        config_location = Prompt.ask(
            f"[bold {COLOR.SECONDARY}]Config file location[/bold {COLOR.SECONDARY}]"
            " (path or directory; empty = default)",
            default=str(default_config_path),
        )
        resolved_config_path = self._resolve_config_path(config_location, project_root)
        if (
            existing_config.exists()
            and resolved_config_path.resolve() != existing_config.resolve()
            and not force
        ):
            replace_existing = Confirm.ask(
                f"[{COLOR.WARNING}]Existing {USECLI_CONFIG_TOML} found at {existing_config}.[/{COLOR.WARNING}]\n"
                "Replace it instead of writing to the new location?",
                default=False,
            )
            if replace_existing:
                resolved_config_path = existing_config

        config_dir = resolved_config_path.parent
        config_commands_dir = os.path.relpath(commands_path, start=config_dir)
        config_templates_dir = os.path.relpath(templates_path, start=config_dir)
        config_themes_dir = os.path.relpath(themes_path, start=config_dir)
        config_skills_dir = os.path.relpath(skills_path, start=config_dir)

        # Load the template
        template_path = (
            Path(__file__).parent.parent / "templates" / "usecli.config.toml.j2"
        )
        template_content = template_path.read_text()
        template = Template(template_content, trim_blocks=True, lstrip_blocks=True)

        # Render the config
        config_content = template.render(
            title=title,
            description=description,
            commands_dir=config_commands_dir,
            templates_dir=config_templates_dir,
            themes_dir=config_themes_dir,
            skills_dir=config_skills_dir,
            title_font=title_font,
            theme=theme,
            command_name=command_name,
            title_extra_top_space=title_extra_top_space,
            title_extra_bottom_space=title_extra_bottom_space,
            show_description=show_description,
            show_version=show_version,
        )

        console.print()
        usecli_config_status = self._write_usecli_config(
            resolved_config_path, config_content, force
        )
        if usecli_config_status == "created":
            console.print(
                f"[{COLOR.SUCCESS}]Created {USECLI_CONFIG_TOML} for runtime config fallback[/{COLOR.SUCCESS}]"
            )
        elif usecli_config_status == "updated":
            console.print(
                f"[{COLOR.SUCCESS}]Updated {USECLI_CONFIG_TOML} for runtime config fallback[/{COLOR.SUCCESS}]"
            )
        elif usecli_config_status == "skipped":
            console.print(
                f"[{COLOR.WARNING}]Skipped updating {USECLI_CONFIG_TOML}.[/{COLOR.WARNING}]"
            )
        console.print()

        skill_install: list[dict[str, str]] = []
        if install_skill is None:
            install_skill = Confirm.ask(
                f"[bold {COLOR.SECONDARY}]Install the usecli skill for coding agents?[/bold {COLOR.SECONDARY}]",
                default=True,
            )
        if install_skill:
            from usecli.cli.commands.defaults.skill.install_command import (
                _prompt_agents,
                _prompt_scope,
            )

            skill_global = _prompt_scope(False)
            console.print()
            skill_agents = _prompt_agents(None)
            skill_install = self._install_usecli_skill(
                project_root,
                force=force,
                scope="global" if skill_global else "project",
                agents=skill_agents,
            )

        # Show summary
        summary_command = (
            command_name
            if scripts_status in {"added", "updated", "unchanged"}
            else None
        )
        command_summary = ""
        if summary_command:
            command_summary = (
                f"Command: {summary_command}\n\n"
                f"Create new commands with: [bold {COLOR.COMMAND}]{summary_command} make:command <name>[/bold {COLOR.COMMAND}]"
            )
        else:
            command_summary = "Create new commands after adding a [project.scripts] entry for usecli:main."
        skill_summary = "\nCoding agent skill: installed" if skill_install else ""
        console.print(
            Panel.fit(
                f"[bold {COLOR.PRIMARY}]usecli initialized![/bold {COLOR.PRIMARY}]\n\n"
                f"Title: {title}\n"
                f"Description: {description}\n"
                f"Commands Directory: {commands_dir}\n"
                f"{command_summary}{skill_summary}",
                title="usecli Init",
                border_style=COLOR.PANEL_PRIMARY,
            )
        )
