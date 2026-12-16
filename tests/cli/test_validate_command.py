import pathlib

from typer.testing import CliRunner

from rendercv.cli.app import app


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
        "cv:\n  name: Jane Doe\n  typo: value\nsettings:\n  validation:\n   "
        " extra_fields: warn\n",
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 0
    assert "cv.typo" in result.output


def test_render_warns_and_generates_output(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text(
        "cv:\n  name: Jane Doe\n  typo: value\nsettings:\n  validation:\n   "
        " extra_fields: warn\n",
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["render", str(source), "-nopdf", "-nopng"])
    assert result.exit_code == 0
    assert "cv.typo" in result.output
    assert (tmp_path / "rendercv_output" / "Jane_Doe_CV.typ").exists()


def test_missing_photo_warns_and_is_omitted_from_render(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text(
        "cv:\n  name: Jane Doe\n  photo: missing.png\nsettings:\n  validation:\n    missing_files: warn\n",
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
        "cv:\n  name: Jane Doe\nsettings:\n  validation:\n    missing_files: warn\n  render_command:\n    design: absent.yaml\n",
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
        source.read_text() + "settings:\n  validation:\n    missing_files: off\n",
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
            "cv:\n  name: Jane Doe\nsettings:\n  validation:\n    missing_files: warn\n",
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
        "cv:\n  name: Jane Doe\n  email: [jane@example.com, invalid]\n  phone: invalid\n"
        "settings:\n  validation:\n    contact_formats: warn\n",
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
        source.read_text() + "settings:\n  validation:\n    contact_formats: off\n",
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["validate", str(source)])
    assert result.exit_code == 0
    assert "invalid" not in result.output


def test_invalid_custom_contact_url_is_omitted(tmp_path):
    source = tmp_path / "cv.yaml"
    source.write_text(
        "cv:\n  name: Jane Doe\n  custom_connections:\n    - placeholder: Call me\n"
        "      fontawesome_icon: phone\n      url: invalid\n"
        "settings:\n  validation:\n    contact_formats: warn\n",
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["render", str(source), "-nopdf", "-nopng"])
    assert result.exit_code == 0
    assert "url" in result.output
    typst = (tmp_path / "rendercv_output" / "Jane_Doe_CV.typ").read_text()
    assert "Call me" in typst
    assert "invalid" not in typst
