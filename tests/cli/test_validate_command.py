import pathlib

import pytest
import ruamel.yaml
from typer.testing import CliRunner

from rendercv.cli.app import app


def with_config(path: pathlib.Path, text: str, validation: str) -> pathlib.Path:
    yaml = ruamel.yaml.YAML()
    document = yaml.load(text)
    document.setdefault("settings", {}).setdefault("validation", {}).update(
        yaml.load(validation)
    )
    with path.open("w", encoding="utf-8") as file:
        yaml.dump(document, file)
    return path


def test_validation_policy_example_succeeds_with_warnings():
    example = (
        pathlib.Path(__file__).parents[2] / "examples" / "validation-policies.yaml"
    )
    result = CliRunner().invoke(app, ["validate", str(example)], env={"COLUMNS": "128"})
    assert result.exit_code == 0
    assert "start_date" in result.output
    assert "missing-photo.png" in result.output


def test_validate_succeeds_without_generating_files(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text("cv:\n  name: Jane Doe\n", encoding="utf-8")
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 0
    assert list(tmp_path.iterdir()) == [source]


def test_validate_fails_for_invalid_input(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text("cv:\n  name: Jane Doe\n  typo: value\n", encoding="utf-8")
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code != 0
    assert "typo" in result.output
    assert list(tmp_path.iterdir()) == [source]


def test_validate_reports_non_mapping_document(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text("- invalid\n", encoding="utf-8")
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 1
    assert "validation errors" in result.output


def test_validate_rejects_numeric_keys_with_extra_fields_off(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
  123: invalid
""",
        "extra_fields: off",
    )
    result = CliRunner().invoke(app, ["validate", str(source)], env={"COLUMNS": "128"})
    assert result.exit_code == 1
    assert "Keys should be strings" in result.output
    assert "123" in result.output


def test_validate_warns_and_succeeds(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
  typo: value
""",
        "extra_fields: warn",
    )
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 0
    assert "cv.typo" in result.output


def test_validate_reports_contact_warning_once_when_extra_field_is_removed(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
  phone: invalid
  typo: value
""",
        "extra_fields: warn\ncontact_formats: warn",
    )
    result = CliRunner().invoke(app, ["validate", str(source)], env={"COLUMNS": "128"})
    assert result.exit_code == 0
    assert result.output.count("Invalid phone") == 1
    assert "cv.typo" in result.output


def test_validate_reports_contact_warning_once_with_nested_extra_field(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
  phone: invalid
design:
  theme: classic
  typography:
    font_family:
      typo: value
""",
        "extra_fields: warn\ncontact_formats: warn",
    )
    result = CliRunner().invoke(app, ["validate", str(source)], env={"COLUMNS": "128"})
    assert result.exit_code == 0, result.output
    assert result.output.count("Invalid phone") == 1
    assert "design.typography.font_family.typo" in result.output


def test_invalid_policy_is_rejected_before_other_validation_warnings(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
  phone: invalid
  typo: value
""",
        "extra_fields: warn\ncontact_formats: typo",
    )
    result = CliRunner().invoke(app, ["validate", str(source)], env={"COLUMNS": "128"})
    assert result.exit_code == 1
    assert "contact_formats" in result.output
    assert "Unknown field" not in result.output
    assert "Invalid phone" not in result.output


@pytest.mark.parametrize("validation", ["null", "[]", "false"])
def test_invalid_validation_settings_do_not_fall_back_to_defaults(tmp_path, validation):
    source = tmp_path / "cv.yaml"
    source.write_text(
        f"cv:\n  name: Jane Doe\nsettings:\n  validation: {validation}\n",
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["validate", str(source)], env={"COLUMNS": "128"})
    assert result.exit_code == 1
    assert "settings.validation" in result.output


def test_invalid_policy_is_rejected_before_missing_overlay_warning(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
""",
        "missing_files: warn\ncontact_formats: typo",
    )
    result = CliRunner().invoke(
        app,
        ["validate", str(source), "--design", "missing.yaml"],
        env={"COLUMNS": "128"},
    )
    assert result.exit_code == 1
    assert "contact_formats" in result.output
    assert "Missing file" not in result.output


def test_render_reports_invalid_policy_before_missing_overlay_warning(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
""",
        "missing_files: warn\ncontact_formats: typo",
    )
    result = CliRunner().invoke(
        app, ["render", str(source), "--design", "missing.yaml"], env={"COLUMNS": "128"}
    )
    assert result.exit_code == 1
    assert "contact_formats" in result.output
    assert "Missing file" not in result.output


def test_render_applies_cli_policy_override_before_missing_overlay_handling(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text("cv:\n  name: Jane Doe\n", encoding="utf-8")
    result = CliRunner().invoke(
        app,
        [
            "render",
            str(source),
            "--design",
            "missing.yaml",
            "--settings.validation.missing_files",
            "warn",
            "-nopdf",
            "-nopng",
        ],
        env={"COLUMNS": "128"},
    )
    assert result.exit_code == 0, result.output
    assert "Missing file" in result.output


def test_render_reports_invalid_cli_policy_override(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text("cv:\n  name: Jane Doe\n", encoding="utf-8")
    result = CliRunner().invoke(
        app,
        ["render", str(source), "--settings.validation.contact_formats", "typo"],
        env={"COLUMNS": "128"},
    )
    assert result.exit_code == 1
    assert "contact_formats" in result.output


def test_render_resolves_cli_override_of_design_path(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text("cv:\n  name: Jane Doe\n", encoding="utf-8")
    (tmp_path / "design.yaml").write_text(
        "design:\n  theme: invalid!\n", encoding="utf-8"
    )
    result = CliRunner().invoke(
        app,
        [
            "render",
            str(source),
            "--settings.render_command.design",
            "design.yaml",
            "-nopdf",
            "-nopng",
        ],
        env={"COLUMNS": "128"},
    )
    assert result.exit_code == 1
    assert "theme" in result.output


def test_validate_reports_contact_warning_when_other_field_is_invalid(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
  phone: invalid
  typo: value
""",
        "contact_formats: warn",
    )
    result = CliRunner().invoke(app, ["validate", str(source)], env={"COLUMNS": "128"})
    assert result.exit_code == 1
    assert result.output.count("Invalid phone") == 1
    assert "typo" in result.output


def test_render_preserves_custom_entry_field_when_extra_fields_are_off(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
  sections:
    experience:
      - company: Example
        position: Developer
        tech_stack: Python
design:
  theme: classic
  templates:
    experience_entry:
      main_column: TECH_STACK
""",
        "extra_fields: off",
    )
    result = CliRunner().invoke(app, ["render", str(source), "-nopdf", "-nopng"])
    assert result.exit_code == 0, result.output
    assert "Python" in (tmp_path / "rendercv_output" / "Jane_Doe_CV.typ").read_text()


def test_render_warns_and_generates_output(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
  typo: value
""",
        "extra_fields: warn",
    )
    result = CliRunner().invoke(app, ["render", str(source), "-nopdf", "-nopng"])
    assert result.exit_code == 0
    assert "cv.typo" in result.output
    assert (tmp_path / "rendercv_output" / "Jane_Doe_CV.typ").exists()


def test_missing_photo_warns_and_is_omitted_from_render(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
  photo: missing.png
""",
        "missing_files: warn",
    )
    result = CliRunner().invoke(app, ["render", str(source), "-nopdf", "-nopng"])
    assert result.exit_code == 0
    assert "missing.png" in result.output
    assert (
        "missing.png"
        not in (tmp_path / "rendercv_output" / "Jane_Doe_CV.typ").read_text()
    )


def test_missing_design_overlay_warns_and_validate_succeeds(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
settings:
  render_command:
    design: absent.yaml
""",
        "missing_files: warn",
    )
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 0
    assert "absent.yaml" in result.output


def test_settings_overlay_replaces_main_render_command_paths(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text(
        "cv:\n  name: Jane Doe\nsettings:\n  render_command:\n    design: missing.yaml\n",
        encoding="utf-8",
    )
    settings = tmp_path / "settings.yaml"
    settings.write_text(
        "settings:\n  render_command:\n    design: design.yaml\n", encoding="utf-8"
    )
    (tmp_path / "design.yaml").write_text(
        "design:\n  theme: classic\n", encoding="utf-8"
    )
    result = CliRunner().invoke(
        app, ["validate", str(source), "--settings", str(settings)]
    )
    assert result.exit_code == 0, result.output


def test_missing_photo_off_is_silent_and_error_is_default(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text("cv:\n  name: Jane Doe\n  photo: missing.png\n", encoding="utf-8")
    assert CliRunner().invoke(app, ["validate", str(source)]).exit_code != 0
    with_config(source, source.read_text(), "missing_files: off")
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 0
    assert "missing.png" not in result.output


def test_explicit_missing_overlay_warns_and_is_omitted(tmp_path):
    runner = CliRunner()
    with runner.isolated_filesystem(temp_dir=tmp_path):
        source = pathlib.Path("cv.yaml")
        with_config(
            source,
            """\
cv:
  name: Jane Doe
""",
            "missing_files: warn",
        )
        result = runner.invoke(
            app,
            ["validate", str(source), "--design", "missing.yaml"],
            env={"COLUMNS": "128"},
        )
    assert result.exit_code == 0
    assert "missing.yaml" in result.output


def test_invalid_contacts_warn_and_only_valid_values_render(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
  email: [jane@example.com, invalid]
  phone: invalid
""",
        "contact_formats: warn",
    )
    result = CliRunner().invoke(app, ["render", str(source), "-nopdf", "-nopng"])
    assert result.exit_code == 0
    assert "email" in result.output
    assert "phone" in result.output
    typst = (tmp_path / "rendercv_output" / "Jane_Doe_CV.typ").read_text()
    assert "jane@example.com" in typst
    assert "invalid" not in typst


def test_invalid_contact_off_is_silent_and_error_is_default(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text("cv:\n  name: Jane Doe\n  website: invalid\n", encoding="utf-8")
    assert CliRunner().invoke(app, ["validate", str(source)]).exit_code != 0
    with_config(source, source.read_text(), "contact_formats: off")
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 0
    assert "invalid" not in result.output


def test_invalid_custom_contact_url_is_omitted(tmp_path):
    source = tmp_path / "cv.yaml"
    with_config(
        source,
        """\
cv:
  name: Jane Doe
  custom_connections:
    - placeholder: Call me
      fontawesome_icon: phone
      url: invalid
""",
        "contact_formats: warn",
    )
    result = CliRunner().invoke(app, ["render", str(source), "-nopdf", "-nopng"])
    assert result.exit_code == 0
    assert "url" in result.output
    typst = (tmp_path / "rendercv_output" / "Jane_Doe_CV.typ").read_text()
    assert "Call me" in typst
    assert "invalid" not in typst
