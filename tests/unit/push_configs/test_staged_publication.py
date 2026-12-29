"""The renderer must not modify live NGINX output before the coordinated upload."""

import ast
import __future__
from pathlib import Path
from unittest.mock import Mock

from env_file import ENV_FORMAT_MARKER, format_env_line

ROOT = Path(__file__).resolve().parents[3]
JOB = ROOT / "src/common/core/jobs/jobs/push-configs.py"


def functions():
    tree = ast.parse(JOB.read_text())
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    namespace = dict(
        Path=Path,
        getenv=lambda name, default=None: default,
        BUNKERWEB_PATH=Path("/usr/share/bunkerweb"),
        CONFIG_PATH=Path("/etc/nginx"),
        LOGGER=Mock(),
        sys_executable="/usr/bin/python3.12",
        DEVNULL=-3,
        STDOUT=-2,
        ENV_FORMAT_MARKER=ENV_FORMAT_MARKER,
        format_env_line=format_env_line,
        _OUTGOING=None,  # no completed copy: the folder is sent as copied
    )
    exec(compile(tree, str(JOB), "exec", flags=__future__.annotations.compiler_flag), namespace)
    return namespace


def test_renderer_uses_private_output(tmp_path):
    namespace = functions()
    command = []
    namespace["subprocess_run"] = lambda args, **kwargs: command.extend(args) or Mock(returncode=0)
    assert namespace["_render_nginx_configs"](tmp_path)
    assert command[:2] == ["/usr/bin/python3.12", "/usr/share/bunkerweb/gen/main.py"]
    assert command[command.index("--output") + 1] == str(tmp_path)
    assert namespace["CONFIG_PATH"] == Path("/etc/nginx")


def test_push_captured_uploads_the_candidate_from_a_capture_of_it(tmp_path):
    import shutil

    namespace = functions()
    live = tmp_path / "live"
    live.mkdir()
    (live / "a.txt").write_text("candidate")
    rendered = tmp_path / "render"
    rendered.mkdir()
    (rendered / "variables.env").write_text("X=1\n")
    capture = tmp_path / "capture"
    (capture / "nginx").mkdir(parents=True)
    (capture / "shared").mkdir()
    import instance_state

    namespace.update(
        instance_state=instance_state,
        copytree=shutil.copytree,
        getenv=lambda name, default=None: default,
        CACHE_PATH=live,
        CUSTOM_CONFIGS_PATH=live,
        EXTERNAL_PLUGINS_PATH=tmp_path / "none",
        PRO_PLUGINS_PATH=tmp_path / "none",
        _write_atomic=lambda path, data: path.write_bytes(data),
        _build_api_caller=lambda instances: object(),
        _UNREACHED=set(),
        _UPLOADED=set(),
    )
    sent = []
    namespace["_push_one_kind"] = lambda caller, src, endpoint, capture_to=None: sent.append((Path(src), endpoint, capture_to)) or True
    assert namespace["_push_captured"](object(), [{"hostname": "bw-1", "credential": "tok"}], rendered, capture)
    tree = capture / "nginx" / "bw-1"
    assert "API_TOKEN=tok" in (tree / "variables.env").read_text(), "the tree sent to an instance carries its own credential"
    assert (live, "/cache", capture / "shared" / "cache") in sent, "the cache is captured while it is sent"
    assert (tree, "/confs", None) in sent, "the configuration is sent FROM its capture"
    assert (capture / "shared" / "custom_configs", "/custom_configs", None) in sent
    assert (capture / "shared" / "custom_configs" / "a.txt").read_text() == "candidate"


def test_failed_apply_never_replaces_accepted_output(tmp_path):
    tree = ast.parse(JOB.read_text())
    main = next(
        node
        for node in tree.body
        if isinstance(node, ast.Try) and any(isinstance(stmt, ast.If) and ast.unparse(stmt.test) == "reload_ok" for stmt in node.body)
    )
    begin = next(i for i, stmt in enumerate(main.body) if isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "(reload_ok, reload_responses)")
    remember = Mock()
    namespace = dict(
        _trigger_reload=lambda caller: (False, {}),
        _record_failover=Mock(),
        _reload_left_applied=lambda responses, caller: False,
        _reload_not_attempted=lambda responses, caller: False,
        _note_failed_reload=Mock(),
        client=None,
        change_fingerprint=None,
        _restore_from_snapshots=Mock(return_value=[]),
        _remember_confirmed_set=remember,
        _restore_deferred_hosts=Mock(),
        LOGGER=Mock(),
        api_caller=object(),
        db=object(),
        instances=[],
        target_hostnames=[],
        states={},
        capture_dir=Path("."),
        status=0,
        unreached_instances=[],
        unusable_instances=[],
        _UNWRITTEN=[],
        _tolerated_push_failures=lambda instances: [],
        sys_exit=lambda code: (_ for _ in ()).throw(SystemExit(code)),
    )
    import pytest

    with pytest.raises(SystemExit) as failure:
        exec(compile(ast.Module(body=main.body[begin:], type_ignores=[]), str(JOB), "exec"), namespace)
    assert failure.value.code == 2
    remember.assert_not_called()


def test_temporary_cleanup_failure_still_releases_push_lease():
    from contextlib import suppress

    tree = ast.parse(JOB.read_text())
    main = next(node for node in tree.body if isinstance(node, ast.Try) and node.finalbody)
    client = Mock()
    publication = Mock()  # the `ExitStack` that holds the publication lock
    namespace = dict(
        render_dir=Mock(cleanup=Mock(side_effect=OSError("cleanup failed"))),
        capture_dir=None,
        LOGGER=Mock(),
        lock_acquired=True,
        client=client,
        LOCK_KEY="push-lease",
        suppress=suppress,
        publication=publication,
        _PUBLICATION_OWNER=None,  # the finally block reads it to say the hosts nothing settled
        _OUTGOING=None,
    )
    exec(compile(ast.Module(body=main.finalbody, type_ignores=[]), str(JOB), "exec"), namespace)
    client.delete.assert_called_once_with("push-lease")
    publication.close.assert_called_once_with()


def test_failed_artifact_install_never_reloads_partial_tree():
    import pytest

    tree = ast.parse(JOB.read_text())
    main = next(node for node in tree.body if isinstance(node, ast.Try) and node.finalbody)
    begin = next(i for i, stmt in enumerate(main.body) if isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "push_ok")
    end = next(
        i
        for i, stmt in enumerate(main.body)
        if isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Call)
        and isinstance(stmt.value.func, ast.Name)
        and stmt.value.func.id == "_record_failover"
    )
    reload = Mock(return_value=(True, {}))
    namespace = dict(
        _publish=Mock(return_value=False),
        capture_dir=Path("/private/capture"),
        _trigger_reload=reload,
        _undo_partial_push=lambda *args: [],
        _mark_failover=Mock(),
        db=None,
        states={},
        LOGGER=Mock(),
        api_caller=object(),
        instances=[],
        rendered_path=Path("/private/render"),
        unreached_instances=[],
        unusable_instances=[],
        _UNWRITTEN=[],
        _tolerated_push_failures=lambda instances: [],
        sys_exit=lambda code: (_ for _ in ()).throw(SystemExit(code)),
    )
    with pytest.raises(SystemExit) as failure:
        exec(compile(ast.Module(body=main.body[begin:end], type_ignores=[]), str(JOB), "exec"), namespace)
    assert failure.value.code == 2
    reload.assert_not_called()
