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
