from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


def original_url_lines(folder):
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            for number, line in enumerate(path.read_bytes().lower().splitlines(), 1):
                if b"x-original-url" in line:
                    yield f"{path}:{number}", line


def test_original_url_avoids_raw_host_header():
    violations = [where for where, line in original_url_lines(EXAMPLES) if b"http_host" in line]
    assert not violations, "\n".join(violations)


def test_authentik_forwards_the_selected_host():
    # The authentik outpost picks the application from X-Forwarded-Host, which defaults to the raw Host header.
    lines = list(original_url_lines(EXAMPLES / "authentik"))
    assert lines
    violations = [where for where, line in lines if b"x-forwarded-host $host;" not in line.replace(b"$$", b"$")]
    assert not violations, "\n".join(violations)
