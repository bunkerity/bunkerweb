"""Check the Docker upgrade backup command through both shipped argument parsers."""

import sys
from argparse import ArgumentParser
from os import getenv
from textwrap import dedent

from _t7_helpers import bash, function, installer_text, source


def _parse(monkeypatch, path, argv, **dependencies):
    # Run only parser setup and parsing, without loading the CLI or taking a database lock.
    code = source(path).split("# Global parser\n", 1)[1]
    code = code[: code.index("\n", code.index("= parser.parse"))]
    namespace = {"ArgumentParser": ArgumentParser, **dependencies}
    monkeypatch.setattr(sys, "argv", argv)
    exec(dedent(code), namespace)
    return namespace


def test_docker_upgrade_backup_directory_reaches_save(monkeypatch, tmp_path):
    result = bash(
        function(installer_text(), "_docker_upgrade_backup") + r"""
        UPGRADE_SCENARIO=yes AUTO_BACKUP=yes INTERACTIVE_MODE=no BACKUP_DIRECTORY=$1
        _skip_backup_for_type() { return 1; }
        _docker_prepare_backup_dir() { :; }
        print_step() { :; }
        print_status() { :; }
        print_error() { echo "$*" >&2; }
        chown() { :; }
        _docker_compose() {
            case "$*" in
                "ps --services"*) echo bw-scheduler ;;
                "ps -q"*) echo cid ;;
                "exec -T bw-scheduler "*) shift 3; printf '%s\0' "$@" ;;
                *) return 1 ;;
            esac
        }
        docker() { [ "$1" = cp ] && echo zip > "$3/backup.zip"; }
        _docker_upgrade_backup
        """,
        str(tmp_path),
    )
    assert result.returncode == 0, result.stderr
    argv = result.stdout.removesuffix("\0").split("\0")
    assert argv[0] == "bwcli"
    cli = _parse(monkeypatch, "src/common/cli/main.py", argv, getenv=getenv, parse_duration_int=lambda *_: 86400)
    args = cli["args"]
    assert (args.command, args.plugin_id, args.plugin_command) == ("plugin", "backup", "save")
    save = _parse(monkeypatch, "src/common/core/backup/bwcli/save.py", ["save.py", *cli["unknown_args"]], BACKUP_DIR="/default")
    assert save["args"].directory == "/var/tmp/bunkerweb-upgrade-backup"
