import pathlib
from typing import Annotated

import typer
from rich import print

from rendercv.exception import RenderCVUserError, RenderCVUserValidationError
from rendercv.schema.rendercv_model_builder import build_rendercv_dictionary_and_model

from ..app import app
from ..error_handler import handle_user_errors
from ..render_command.progress_panel import validation_error_panel
from ..render_command.run_rendercv import collect_input_file_paths
from ..validation_warnings import display_validation_warnings


@app.command(
    name="validate", help="Validate a CV input file without generating output."
)
@handle_user_errors
def cli_command_validate(
    input_file_name: Annotated[
        pathlib.Path, typer.Argument(help="The YAML input file.")
    ],
    design: Annotated[pathlib.Path | None, typer.Option("--design", "-d")] = None,
    locale: Annotated[
        pathlib.Path | None, typer.Option("--locale-catalog", "-lc")
    ] = None,
    settings: Annotated[pathlib.Path | None, typer.Option("--settings", "-s")] = None,
) -> None:
    input_path = input_file_name.absolute()
    try:
        with display_validation_warnings():
            files = collect_input_file_paths(input_path, design, locale, settings)
            _validate(input_path, files)
    except RenderCVUserValidationError as error:
        print(validation_error_panel(error.validation_errors))
        raise typer.Exit(code=1) from error
    except OSError as error:
        message = f"OS Error: {error}"
        raise RenderCVUserError(message) from error
    print("Input is valid.")


def _validate(input_path, files):
    build_rendercv_dictionary_and_model(
        input_path.read_text(encoding="utf-8"),
        input_file_path=input_path,
        design_yaml_file=(
            files["design"].read_text(encoding="utf-8") if "design" in files else None
        ),
        locale_yaml_file=(
            files["locale"].read_text(encoding="utf-8") if "locale" in files else None
        ),
        settings_yaml_file=(
            files["settings"].read_text(encoding="utf-8")
            if "settings" in files
            else None
        ),
    )
