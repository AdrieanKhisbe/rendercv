import pathlib
import time
import warnings
from collections.abc import Callable
from typing import Literal, Unpack

import jinja2
from ruamel.yaml.comments import CommentedMap

from rendercv.exception import RenderCVUserError, RenderCVUserValidationError
from rendercv.renderer.html import generate_html
from rendercv.renderer.markdown import generate_markdown
from rendercv.renderer.pdf_png import generate_pdf, generate_png
from rendercv.renderer.typst import generate_typst
from rendercv.schema.override_dictionary import apply_overrides_to_dictionary
from rendercv.schema.rendercv_model_builder import (
    BuildRendercvModelArguments,
    build_rendercv_dictionary_and_model,
    get_validation_settings,
    read_yaml_with_validation_errors,
)

from ..validation_warnings import display_validation_warnings
from .progress_panel import ProgressPanel


def timed_step[T, **P](
    message: str,
    progress_panel: ProgressPanel,
    func: Callable[P, T],
    *args: P.args,
    **kwargs: P.kwargs,
) -> T:
    """Execute function, measure timing, and update progress panel with result.

    Why:
        Each generation step (Typst, PDF, PNG) returns file paths. This wrapper
        times execution and automatically displays results in progress panel.

    Example:
        ```py
        pdf_path = timed_step(
            "Generated PDF", progress, generate_pdf, rendercv_model, typst_path
        )
        # Progress shows: ✓ 150 ms  Generated PDF: ./cv.pdf
        ```

    Args:
        message: Step description for progress display.
        progress_panel: Progress panel to update.
        func: Function to execute and time.
        args: Positional arguments for func.
        kwargs: Keyword arguments for func.

    Returns:
        Function result.
    """
    start = time.perf_counter()
    result = func(*args, **kwargs)
    end = time.perf_counter()
    timing_ms = f"{(end - start) * 1000:.0f}"

    paths: list[pathlib.Path] = []
    if isinstance(result, pathlib.Path):
        paths = [result]
    elif isinstance(result, list) and result:
        if len(result) > 1:
            message = f"{message}s"
        paths = [p for p in result if isinstance(p, pathlib.Path)]

    if paths:
        progress_panel.update_progress(
            time_took=timing_ms, message=message, paths=paths
        )

    return result


def collect_input_file_paths(
    input_file_path: pathlib.Path,
    design: pathlib.Path | None = None,
    locale: pathlib.Path | None = None,
    settings: pathlib.Path | None = None,
    overrides: dict[str, str] | None = None,
) -> dict[Literal["input", "design", "locale", "settings"], pathlib.Path]:
    """Collect all input file paths involved in a render.

    Why:
        A render may involve multiple files: the main YAML, plus overlay
        files for design/locale/settings provided via CLI flags or referenced
        in settings.render_command. Watch mode needs this complete list to
        monitor all of them for changes, and the render pipeline needs the
        resolved paths to read overlay file contents.

    Args:
        input_file_path: Path to the main YAML input file.
        design: CLI-provided design file path.
        locale: CLI-provided locale file path.
        settings: CLI-provided settings file path.

    Returns:
        Mapping from role ("input", "design", "locale", "settings") to path.
    """
    files: dict[Literal["input", "design", "locale", "settings"], pathlib.Path] = {
        "input": input_file_path
    }

    if design:
        files["design"] = design
    if locale:
        files["locale"] = locale
    if settings:
        files["settings"] = settings

    # Invalid YAML is handled by the normal validation pipeline; watch mode
    # still needs the main file and any explicit paths.
    try:
        main_dict = read_yaml_with_validation_errors(
            input_file_path.read_text(encoding="utf-8"), "main_yaml_file"
        )
    except RenderCVUserValidationError:
        return files

    settings_data = None
    if settings and settings.is_file():
        try:
            settings_data = read_yaml_with_validation_errors(
                settings.read_text(encoding="utf-8"), "settings_yaml_file"
            )
        except (RenderCVUserError, RenderCVUserValidationError):
            return files

    effective_data = settings_data if settings_data is not None else main_dict
    discovery_overrides = {
        key: value
        for key, value in (overrides or {}).items()
        if key.startswith("settings.validation.")
        or key in ("settings.render_command.design", "settings.render_command.locale")
    }
    sources = (
        {"settings": settings_data} if isinstance(settings_data, CommentedMap) else None
    )
    if discovery_overrides and isinstance(effective_data, dict):
        # Override-created keys have no YAML coordinates.
        plain_settings = effective_data.get("settings", {})
        plain_settings = (
            dict(plain_settings) if isinstance(plain_settings, dict) else plain_settings
        )
        if isinstance(plain_settings, dict) and isinstance(
            plain_settings.get("validation"), dict
        ):
            plain_settings["validation"] = dict(plain_settings["validation"])
        effective_data = apply_overrides_to_dictionary(
            {"settings": plain_settings}, discovery_overrides
        )
        sources = None
    missing_mode = get_validation_settings(effective_data, sources).missing_files

    raw_settings = (
        effective_data.get("settings", {}) if isinstance(effective_data, dict) else {}
    )
    render_command = (
        raw_settings.get("render_command", {}) if isinstance(raw_settings, dict) else {}
    )
    if isinstance(render_command, dict):
        for key in ("design", "locale"):
            if key not in files and render_command.get(key):
                files[key] = (input_file_path.parent / render_command[key]).resolve()

    if missing_mode in ("warn", "off"):
        for key, cli_path_override in (
            ("design", design),
            ("locale", locale),
            ("settings", settings),
        ):
            path = files.get(key)
            if path is not None and not path.exists():
                del files[key]
                if cli_path_override is not None and missing_mode == "warn":
                    warnings.warn(
                        f"Missing file: {path}; omitted", UserWarning, stacklevel=2
                    )

    return files


def run_rendercv(
    input_file_path: pathlib.Path,
    progress: ProgressPanel,
    **kwargs: Unpack[BuildRendercvModelArguments],
) -> None:
    """Execute complete CV generation pipeline with progress tracking and error handling.

    Args:
        input_file_path: Path to the main YAML input file.
        progress: Progress panel for output display.
        kwargs: Optional YAML overlay strings, output paths, and generation flags.
    """
    try:
        main_yaml = input_file_path.read_text(encoding="utf-8")

        with display_validation_warnings():
            _, rendercv_model = timed_step(
                "Validated the input file",
                progress,
                build_rendercv_dictionary_and_model,
                main_yaml,
                input_file_path=input_file_path,
                **kwargs,
            )
        typst_path = timed_step(
            "Generated Typst",
            progress,
            generate_typst,
            rendercv_model,
        )
        timed_step(
            "Generated PDF",
            progress,
            generate_pdf,
            rendercv_model,
            typst_path,
        )
        timed_step(
            "Generated PNG",
            progress,
            generate_png,
            rendercv_model,
            typst_path,
        )
        md_path = timed_step(
            "Generated Markdown",
            progress,
            generate_markdown,
            rendercv_model,
        )
        timed_step(
            "Generated HTML",
            progress,
            generate_html,
            rendercv_model,
            md_path,
        )
        progress.finish_progress()
    except RenderCVUserError as e:
        progress.print_user_error(e)
    except jinja2.exceptions.TemplateSyntaxError as e:
        progress.print_user_error(
            RenderCVUserError(
                message=(
                    f"There is a problem with the template ({e.filename}) at line"
                    f" {e.lineno}!\n\n{e}"
                )
            )
        )
    except OSError as e:
        progress.print_user_error(RenderCVUserError(message=f"OS Error: {e}"))
    except RenderCVUserValidationError as e:
        progress.print_validation_errors(e.validation_errors)
