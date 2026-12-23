import copy
import pathlib
import warnings
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, TypedDict, Unpack, cast, get_args

import pydantic
import pydantic_core
import ruamel.yaml
from ruamel.yaml.comments import CommentedMap

from rendercv.exception import (
    OVERLAY_SOURCE_TO_YAML_SOURCE,
    OverlaySourceKey,
    RenderCVUserValidationError,
    RenderCVValidationError,
    YamlLocation,
    YamlSource,
)

from .models.custom_error_types import CustomPydanticErrorTypes
from .models.cv.cv import Cv
from .models.rendercv_model import RenderCVModel
from .models.settings.settings import (
    DEFAULT_VALIDATION_MODE,
    ValidationMode,
    ValidationSettings,
)
from .models.validation_context import ValidationContext
from .override_dictionary import apply_overrides_to_dictionary
from .pydantic_error_handling import (
    get_coordinates_of_a_key_in_a_yaml_object,
    parse_validation_errors,
)
from .yaml_reader import read_yaml


class BuildRendercvModelArguments(TypedDict, total=False):
    design_yaml_file: str | None
    locale_yaml_file: str | None
    settings_yaml_file: str | None
    output_folder: pathlib.Path | str | None
    typst_path: pathlib.Path | str | None
    pdf_path: pathlib.Path | str | None
    markdown_path: pathlib.Path | str | None
    html_path: pathlib.Path | str | None
    png_path: pathlib.Path | str | None
    dont_generate_typst: bool | None
    dont_generate_html: bool | None
    dont_generate_markdown: bool | None
    dont_generate_pdf: bool | None
    dont_generate_png: bool | None
    overrides: dict[str, str] | None


def get_yaml_error_location(error: ruamel.yaml.YAMLError) -> YamlLocation | None:
    """Extract 1-indexed line/column coordinates from ruamel parser errors.

    Args:
        error: YAML parsing exception raised by ruamel.

    Returns:
        Start/end coordinates when available, otherwise None.
    """
    context_mark = getattr(error, "context_mark", None)
    problem_mark = getattr(error, "problem_mark", None)
    start_mark = context_mark or problem_mark
    end_mark = problem_mark or context_mark

    if start_mark is None or end_mark is None:
        return None

    return (
        (start_mark.line + 1, start_mark.column + 1),
        (end_mark.line + 1, end_mark.column + 1),
    )


def read_yaml_with_validation_errors(
    yaml_content: str, yaml_source: YamlSource
) -> CommentedMap:
    """Parse YAML content and convert parser failures into validation errors.

    Why:
        YAML syntax errors should use the same error pipeline as schema validation,
        so the CLI can display all input issues through one consistent path.

    Args:
        yaml_content: YAML string content.
        yaml_source: Which input file this YAML content came from.

    Returns:
        Parsed YAML map preserving source coordinates.

    Raises:
        RenderCVUserValidationError: If YAML cannot be parsed.
    """
    try:
        return read_yaml(yaml_content)
    except ruamel.yaml.YAMLError as e:
        parser_message = str(e).splitlines()[0].strip()
        if not parser_message.endswith("."):
            parser_message += "."

        raise RenderCVUserValidationError(
            validation_errors=[
                RenderCVValidationError(
                    schema_location=None,
                    yaml_location=get_yaml_error_location(e),
                    yaml_source=yaml_source,
                    message=f"This is not a valid YAML file. {parser_message}",
                    input="...",
                    type=CustomPydanticErrorTypes.invalid_yaml.value,
                    context={"parser_message": parser_message},
                )
            ]
        ) from e


def build_rendercv_dictionary(
    main_yaml_file: str,
    **kwargs: Unpack[BuildRendercvModelArguments],
) -> tuple[CommentedMap, dict[str, CommentedMap]]:
    """Merge main YAML with overlays and CLI overrides into final dictionary.

    Args:
        main_yaml_file: Primary CV YAML content string.
        kwargs: Optional YAML overlay strings, output paths, generation flags, and CLI overrides.

    Returns:
        Tuple of merged dictionary and overlay source CommentedMaps (for error reporting).
    """
    input_dict = read_yaml_with_validation_errors(main_yaml_file, "main_yaml_file")
    # The document and `settings` may be anything; if they aren't mappings, they are
    # left as they are for validation to report:
    if isinstance(input_dict, dict):
        settings = input_dict.setdefault("settings", {})
        if isinstance(settings, dict):
            settings.setdefault("render_command", {})

    yaml_overlays: dict[OverlaySourceKey, str | None] = {
        "settings": kwargs.get("settings_yaml_file"),
        "design": kwargs.get("design_yaml_file"),
        "locale": kwargs.get("locale_yaml_file"),
    }

    overlay_sources: dict[str, CommentedMap] = {}
    for key, yaml_content in yaml_overlays.items():
        if yaml_content:
            overlay_cm = read_yaml_with_validation_errors(
                yaml_content, OVERLAY_SOURCE_TO_YAML_SOURCE[key]
            )
            input_dict[key] = overlay_cm[key]
            overlay_sources[key] = overlay_cm

    render_overrides: dict[str, pathlib.Path | str | bool | None] = {
        "output_folder": kwargs.get("output_folder"),
        "typst_path": kwargs.get("typst_path"),
        "pdf_path": kwargs.get("pdf_path"),
        "markdown_path": kwargs.get("markdown_path"),
        "html_path": kwargs.get("html_path"),
        "png_path": kwargs.get("png_path"),
        "dont_generate_typst": kwargs.get("dont_generate_typst"),
        "dont_generate_html": kwargs.get("dont_generate_html"),
        "dont_generate_markdown": kwargs.get("dont_generate_markdown"),
        "dont_generate_pdf": kwargs.get("dont_generate_pdf"),
        "dont_generate_png": kwargs.get("dont_generate_png"),
    }

    for key, value in render_overrides.items():
        if value:
            input_dict["settings"]["render_command"][key] = value

    overrides = kwargs.get("overrides")
    if overrides:
        input_dict = apply_overrides_to_dictionary(input_dict, overrides)

    return input_dict, overlay_sources


def normalize_extra_fields_policy(policy: Any) -> tuple[list[str], str] | None:
    """Normalize the accepted policy forms; leave invalid values for Pydantic."""
    modes = get_args(ValidationMode.__value__)
    if policy is None:
        return [], DEFAULT_VALIDATION_MODE
    if isinstance(policy, dict):
        paths = policy.get("allow", [])
        mode = policy.get("otherwise", DEFAULT_VALIDATION_MODE)
    elif isinstance(policy, str) and policy in modes:
        return [], policy
    else:
        paths = policy
        mode = DEFAULT_VALIDATION_MODE
    paths = [paths] if isinstance(paths, str) else paths
    if mode not in modes or not isinstance(paths, list):
        return None
    if not all(isinstance(path, str) for path in paths):
        return None
    return paths, mode


class ValidationSettingsContainer(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="ignore")
    validation: ValidationSettings = pydantic.Field(default_factory=ValidationSettings)


@dataclass(frozen=True)
class NormalizedValidationSettings:
    extra_fields: tuple[list[str], str]
    date_order: ValidationMode
    missing_files: ValidationMode
    contact_formats: ValidationMode


def get_validation_settings(
    data: Any, overlay_sources: dict[str, CommentedMap] | None = None
) -> NormalizedValidationSettings:
    """Validate the effective policy before any input-dependent operations."""
    settings = data.get("settings", {}) if isinstance(data, dict) else {}
    try:
        validation = ValidationSettingsContainer.model_validate(settings).validation
    except pydantic.ValidationError as error:
        errors = [
            {**item, "loc": ("settings", *item["loc"])} for item in error.errors()
        ]
        prefixed = pydantic.ValidationError.from_exception_data(
            "ValidationSettings", cast(list[pydantic_core.InitErrorDetails], errors)
        )
        raise RenderCVUserValidationError(
            parse_validation_errors(prefixed, data, overlay_sources)
        ) from error
    extra_fields = normalize_extra_fields_policy(
        validation.model_dump()["extra_fields"]
    )
    assert extra_fields is not None
    return NormalizedValidationSettings(
        extra_fields=extra_fields,
        date_order=validation.date_order,
        missing_files=validation.missing_files,
        contact_formats=validation.contact_formats,
    )


def remove_permitted_extra_fields(
    data: CommentedMap | dict[str, Any],
    locations: list[tuple[str, ...]],
    policy: tuple[list[str], str] | None,
) -> CommentedMap | dict[str, Any] | None:
    """Remove permitted unknown fields from a copy, keeping strict errors intact."""
    if policy is None or not locations:
        return None
    paths, mode = policy
    cleaned = copy.deepcopy(data)
    removed = False
    for location in locations:
        path = ".".join(location)
        allowed = path in paths
        if not allowed and mode == "error":
            continue
        parent = cleaned
        for part in location[:-1]:
            parent = parent[int(part)] if isinstance(parent, list) else parent[part]
        if isinstance(parent, dict) and location[-1] in parent:
            if not allowed and mode == "warn":
                warnings.warn(f"Unknown field: {path}", UserWarning, stacklevel=2)
            del parent[location[-1]]
            removed = True
    return cleaned if removed else None


def find_non_string_keys(
    value: Any, path: tuple[Any, ...] = ()
) -> Iterator[tuple[Any, ...]]:
    """Find invalid mapping keys before permissive validation can discard them."""
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = (*path, key)
            if not isinstance(key, str):
                yield child_path
            yield from find_non_string_keys(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from find_non_string_keys(child, (*path, index))


def build_rendercv_model_from_commented_map(
    commented_map: CommentedMap | dict[str, Any],
    input_file_path: pathlib.Path | None = None,
    overlay_sources: dict[str, CommentedMap] | None = None,
) -> RenderCVModel:
    """Validate merged dictionary and build Pydantic model with error mapping.

    Args:
        commented_map: Merged dictionary with line/column metadata.
        input_file_path: Source file path for context and photo resolution.
        overlay_sources: Per-section CommentedMaps from overlays (for correct error coordinates).

    Returns:
        Validated RenderCVModel instance.
    """
    key_errors = []
    for path in find_non_string_keys(commented_map):
        source: YamlSource = "main_yaml_file"
        source_data = commented_map
        if overlay_sources and path[0] in overlay_sources:
            overlay_key = cast(OverlaySourceKey, path[0])
            source = OVERLAY_SOURCE_TO_YAML_SOURCE[overlay_key]
            source_data = overlay_sources[overlay_key]
        key_errors.append(
            RenderCVValidationError(
                schema_location=tuple(str(part) for part in path),
                yaml_location=(
                    get_coordinates_of_a_key_in_a_yaml_object(source_data, path)
                    if isinstance(source_data, CommentedMap)
                    else None
                ),
                yaml_source=source,
                message="Keys should be strings.",
                input=str(path[-1]),
                type="invalid_key",
            )
        )
    if key_errors:
        raise RenderCVUserValidationError(key_errors)

    settings = (
        commented_map.get("settings") if isinstance(commented_map, dict) else None
    )
    validation = get_validation_settings(commented_map, overlay_sources)
    extra_policy = validation.extra_fields
    extra = "ignore" if extra_policy[1] == "off" else None
    # Root and CV schemas are fixed. Entry fields and custom themes have dynamic
    # schemas, so leave those to their own validators.
    extra_paths: list[tuple[str, ...]] = []
    if isinstance(commented_map, dict):
        extra_paths.extend(
            (key,) for key in commented_map if key not in RenderCVModel.model_fields
        )
        cv = commented_map.get("cv")
        if isinstance(cv, dict):
            extra_paths.extend(("cv", key) for key in cv if key not in Cv.model_fields)
    cleaned = remove_permitted_extra_fields(commented_map, extra_paths, extra_policy)
    if cleaned is not None:
        commented_map = cleaned
    validation_context = {
        "extra_fields_override": extra,
        **{
            field: getattr(validation, field)
            for field in ("contact_formats", "missing_files", "date_order")
        },
        "context": ValidationContext(
            input_file_path=input_file_path,
            current_date=settings.get("current_date", "today")
            if isinstance(settings, dict)
            else "today",
        ),
    }
    first_warnings: list[warnings.WarningMessage] = []

    def replay_first_warnings() -> None:
        for warning in first_warnings:
            warnings.warn_explicit(
                warning.message, warning.category, warning.filename, warning.lineno
            )

    try:
        with warnings.catch_warnings(record=True) as first_warnings:
            warnings.simplefilter("always")
            model = RenderCVModel.model_validate(
                commented_map, context=validation_context, extra=extra
            )
    except pydantic.ValidationError as error:
        errors = parse_validation_errors(error, commented_map, overlay_sources)
        extra_locations = [
            item.schema_location
            for item in errors
            if item.type == "extra_forbidden" and item.schema_location
        ]
        cleaned = remove_permitted_extra_fields(
            commented_map, extra_locations, extra_policy
        )
        if cleaned is not None:
            try:
                return RenderCVModel.model_validate(
                    cleaned, context=validation_context, extra=extra
                )
            except pydantic.ValidationError as retry_error:
                errors = parse_validation_errors(
                    retry_error, commented_map, overlay_sources
                )
        else:
            replay_first_warnings()
        raise RenderCVUserValidationError(errors) from error
    else:
        replay_first_warnings()
        return model


def build_rendercv_dictionary_and_model(
    main_yaml_file: str,
    *,
    input_file_path: pathlib.Path | None = None,
    **kwargs: Unpack[BuildRendercvModelArguments],
) -> tuple[CommentedMap, RenderCVModel]:
    """Complete pipeline from raw YAML string to validated model.

    Args:
        main_yaml_file: Primary CV YAML content string.
        input_file_path: Source file path for validation context (path resolution).
        kwargs: Optional YAML overlay strings, output paths, generation flags, and CLI overrides.

    Returns:
        Tuple of merged dictionary and validated model.
    """
    d, overlay_sources = build_rendercv_dictionary(main_yaml_file, **kwargs)
    m = build_rendercv_model_from_commented_map(d, input_file_path, overlay_sources)
    return d, m
