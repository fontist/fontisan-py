import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github" / "scripts" / "pypi_release.py"


def load_script():
    spec = importlib.util.spec_from_file_location("pypi_release", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_expected_wheels_matches_the_wheel_matrix():
    module = load_script()
    wheels = module.expected_wheels(
        ROOT / ".github" / "workflows" / "wheels.yml", "fontisan", "0.1.0"
    )
    assert len(wheels) == 14
    assert wheels == sorted(wheels)
    assert "fontisan-0.1.0-py3-none-manylinux2014_x86_64.whl" in wheels
    assert "fontisan-0.1.0-py3-none-musllinux_1_2_armv7l.whl" in wheels
    assert "fontisan-0.1.0-py3-none-macosx_11_0_universal2.whl" in wheels
    assert "fontisan-0.1.0-py3-none-win_amd64.whl" in wheels


def test_expected_wheels_reads_block_and_quoted_platform_tags(tmp_path):
    module = load_script()
    workflow = tmp_path / "wheels.yml"
    workflow.write_text(
        "# platform_tag: ignored-comment\n"
        "jobs:\n"
        "  build:\n"
        "    strategy:\n"
        "      matrix:\n"
        "        include:\n"
        "          - { name: linux, platform_tag: manylinux2014_x86_64 }\n"
        "          - name: win\n"
        '            platform_tag: "win_amd64"\n'
    )
    assert module.expected_wheels(workflow, "fontisan", "1.2.3") == [
        "fontisan-1.2.3-py3-none-manylinux2014_x86_64.whl",
        "fontisan-1.2.3-py3-none-win_amd64.whl",
    ]


def test_release_notes_lists_the_published_pypi_files():
    module = load_script()
    urls = [
        {
            "filename": "fontisan-1.2.3.tar.gz",
            "packagetype": "sdist",
            "size": 2048,
            "digests": {"sha256": "a" * 64},
        },
        {
            "filename": "fontisan-1.2.3-py3-none-manylinux2014_x86_64.whl",
            "packagetype": "bdist_wheel",
            "size": 3500000,
            "digests": {"sha256": "b" * 64},
        },
    ]
    body = module.release_notes("fontisan", "1.2.3", urls)
    lines = body.splitlines()
    assert lines[0] == "Published on PyPI: https://pypi.org/project/fontisan/1.2.3/"
    assert "Distributions on PyPI: 2" in lines
    assert (
        "| `fontisan-1.2.3-py3-none-manylinux2014_x86_64.whl` | wheel | 3.3 MiB | `"
        + "b" * 64
        + "` |"
    ) in lines
    assert "| `fontisan-1.2.3.tar.gz` | sdist | 2.0 KiB | `" + "a" * 64 + "` |" in lines
    assert lines.index(next(line for line in lines if "manylinux" in line)) < lines.index(
        next(line for line in lines if "tar.gz" in line)
    )


def test_format_size_units():
    module = load_script()
    assert module.format_size(0) == "0 B"
    assert module.format_size(1023) == "1023 B"
    assert module.format_size(1024) == "1.0 KiB"
    assert module.format_size(3500000) == "3.3 MiB"
    assert module.format_size(1024**3) == "1.0 GiB"
