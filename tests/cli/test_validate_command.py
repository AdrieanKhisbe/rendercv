import pathlib
import textwrap

from typer.testing import CliRunner

from rendercv.cli.app import app


def with_config(text: str) -> str:
    validation = textwrap.indent(textwrap.dedent(text).strip(), "    ")
    return f"settings:\n  validation:\n{validation}\n"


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


def test_validate_warns_and_succeeds(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text(
        """\
cv:
  name: Jane Doe
  typo: value
"""
        + with_config("extra_fields: warn"),
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 0
    assert "cv.typo" in result.output


def test_validate_reports_contact_warning_once_when_extra_field_is_removed(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text(
        "cv:\n  name: Jane Doe\n  phone: invalid\n  typo: value\n"
        + with_config("extra_fields: warn\ncontact_formats: warn"),
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["validate", str(source)], env={"COLUMNS": "128"})
    assert result.exit_code == 0
    assert result.output.count("Invalid phone") == 1
    assert "cv.typo" in result.output


def test_validate_reports_contact_warning_when_other_field_is_invalid(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text(
        "cv:\n  name: Jane Doe\n  phone: invalid\n  typo: value\n"
        + with_config("contact_formats: warn"),
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["validate", str(source)], env={"COLUMNS": "128"})
    assert result.exit_code == 1
    assert result.output.count("Invalid phone") == 1
    assert "typo" in result.output


def test_render_preserves_custom_entry_field_when_extra_fields_are_off(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text(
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
"""
        + with_config("extra_fields: off"),
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["render", str(source), "-nopdf", "-nopng"])
    assert result.exit_code == 0, result.output
    assert "Python" in (tmp_path / "rendercv_output" / "Jane_Doe_CV.typ").read_text()


def test_render_warns_and_generates_output(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text(
        """\
cv:
  name: Jane Doe
  typo: value
"""
        + with_config("extra_fields: warn"),
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["render", str(source), "-nopdf", "-nopng"])
    assert result.exit_code == 0
    assert "cv.typo" in result.output
    assert (tmp_path / "rendercv_output" / "Jane_Doe_CV.typ").exists()


def test_missing_photo_warns_and_is_omitted_from_render(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text(
        """\
cv:
  name: Jane Doe
  photo: missing.png
"""
        + with_config("missing_files: warn"),
        encoding="utf-8",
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
    source.write_text(
        """\
cv:
  name: Jane Doe
"""
        + with_config("missing_files: warn")
        + """\
  render_command:
    design: absent.yaml
""",
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 0
    assert "absent.yaml" in result.output


def test_missing_photo_off_is_silent_and_error_is_default(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text("cv:\n  name: Jane Doe\n  photo: missing.png\n", encoding="utf-8")
    assert CliRunner().invoke(app, ["validate", str(source)]).exit_code != 0
    source.write_text(
        source.read_text() + with_config("missing_files: off"),
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 0
    assert "missing.png" not in result.output


def test_explicit_missing_overlay_warns_and_is_omitted(tmp_path):
    runner = CliRunner()
    with runner.isolated_filesystem(temp_dir=tmp_path):
        source = pathlib.Path("cv.yaml")
        source.write_text(
            """\
cv:
  name: Jane Doe
"""
            + with_config("missing_files: warn"),
            encoding="utf-8",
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
    source.write_text(
        """\
cv:
  name: Jane Doe
  email: [jane@example.com, invalid]
  phone: invalid
"""
        + with_config("contact_formats: warn"),
        encoding="utf-8",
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
    source.write_text(
        source.read_text() + with_config("contact_formats: off"),
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 0
    assert "invalid" not in result.output


def test_invalid_custom_contact_url_is_omitted(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text(
        """\
cv:
  name: Jane Doe
  custom_connections:
    - placeholder: Call me
      fontawesome_icon: phone
      url: invalid
"""
        + with_config("contact_formats: warn"),
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["render", str(source), "-nopdf", "-nopng"])
    assert result.exit_code == 0
    assert "url" in result.output
    typst = (tmp_path / "rendercv_output" / "Jane_Doe_CV.typ").read_text()
    assert "Call me" in typst
    assert "invalid" not in typst
