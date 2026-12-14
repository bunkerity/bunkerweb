"""No page may hand `render_template` a name the shell templates read from the context every page shares (L-USAGE-500, wave 29).

`before_request` gives every authenticated page one context (`plugins`, `current_endpoint`, `theme`, ...) and `base.html`, `menu.html`,
`navbar.html`, the flash, footer and breadcrumb partials read it. A route that passes a variable of the same name replaces it for that
render: Flask lets the route's value win. `/plugin-usage` passed its own list as `plugins`, `menu.html` looped over `plugins.items()`, and the
page answered HTTP 500 on a real stack while every unit test of it, rendered over a stub shell, stayed green.

The sweep reads the sources, so it needs no second harness. A collision is a name in both the shared context (`main.py`) and what the shell
templates read, which comes from Jinja's own analysis of those templates (and whatever they include). The names a route passes from the keyword arguments of its `render_template` calls and from the dict a
`**context` argument is built from. A `**helper()` argument cannot be resolved and is not swept.
"""

import ast
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader, meta

REPO = Path(__file__).resolve().parents[3]
TEMPLATES = REPO / "src" / "ui" / "app" / "templates"
SHELL = ("base.html", "menu.html", "navbar.html", "flash.html", "footer.html", "breadcrumb.html", "dashboard.html")
# What the shell reads that is not a context variable: Jinja globals and the objects Flask and Flask-Login put in every render.
PROVIDED_BY_THE_ENVIRONMENT = {
    "script_nonce",  # every page that passes it passes `g.script_nonce`, the very value `before_request` shares
    "_",
    "csrf_token",
    "current_user",
    "endpoint_exists",
    "get_flashed_messages",
    "plugin_text",
    "request",
    "session",
    "style_nonce",
    "url_for",
}
RENDERERS = {"render_template", "render_template_string"}


def shared_context() -> set:
    """The names `before_request` and `inject_variables` (`main.py`) put in the context of every page."""
    names = set()
    for function in ast.walk(ast.parse((REPO / "src" / "ui" / "main.py").read_text(encoding="utf-8"))):
        if not (isinstance(function, ast.FunctionDef) and function.name in ("before_request", "inject_variables")):
            continue
        for node in ast.walk(function):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "dict" and len(node.keywords) > 5:
                names |= {keyword.arg for keyword in node.keywords if keyword.arg}
            elif isinstance(node, ast.Subscript) and getattr(node.value, "id", "") in ("data", "app_env") and isinstance(node.slice, ast.Constant):
                names.add(node.slice.value)
    return names


def shell_reads() -> set:
    env = Environment(loader=FileSystemLoader(TEMPLATES))
    seen, names = set(), set()

    def walk(name):
        if name in seen:
            return
        seen.add(name)
        tree = env.parse(env.loader.get_source(env, name)[0])
        names.update(meta.find_undeclared_variables(tree))
        for included in meta.find_referenced_templates(tree):
            if included:
                walk(included)

    for name in SHELL:
        walk(name)
    return names - PROVIDED_BY_THE_ENVIRONMENT


def context_keys(function, variable):
    """The string keys a local dict called `variable` is given inside `function`: literal, `dict(...)`, `[...] =` and `.update(...)`."""
    keys = set()
    for node in ast.walk(function):
        if isinstance(node, ast.AnnAssign) and node.value is not None:
            node = ast.Assign(targets=[node.target], value=node.value)
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == variable:
                    if isinstance(node.value, ast.Dict):
                        keys |= {key.value for key in node.value.keys if isinstance(key, ast.Constant)}
                    elif isinstance(node.value, ast.Call) and getattr(node.value.func, "id", "") == "dict":
                        keys |= {keyword.arg for keyword in node.value.keywords if keyword.arg}
                elif isinstance(target, ast.Subscript) and getattr(target.value, "id", "") == variable and isinstance(target.slice, ast.Constant):
                    keys.add(target.slice.value)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and getattr(node.func.value, "id", "") == variable:
            if node.func.attr == "update":
                keys |= {keyword.arg for keyword in node.keywords if keyword.arg}
                for argument in node.args:
                    if isinstance(argument, ast.Dict):
                        keys |= {key.value for key in argument.keys if isinstance(key, ast.Constant)}
    return keys


def passed_names(source: str):
    """Every (line, template, name) a `render_template` call in `source` passes."""
    found = []
    for function in (node for node in ast.walk(ast.parse(source)) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))):
        for call in (node for node in ast.walk(function) if isinstance(node, ast.Call)):
            if getattr(call.func, "id", getattr(call.func, "attr", "")) not in RENDERERS:
                continue
            template = call.args[0].value if call.args and isinstance(call.args[0], ast.Constant) else "?"
            names = {keyword.arg for keyword in call.keywords if keyword.arg}
            for keyword in call.keywords:
                if keyword.arg is None and isinstance(keyword.value, ast.Name):
                    names |= context_keys(function, keyword.value.id)
            found.extend((call.lineno, template, name) for name in sorted(names))
    return found


def route_files():
    ui = REPO / "src" / "ui"
    return sorted([*ui.glob("app/routes/*.py"), ui / "main.py", ui / "app" / "models" / "biscuit.py", *REPO.glob("src/common/core/*/ui/**/*.py")])


def test_the_shell_reads_the_names_this_test_is_about():
    # The analysis is only worth something while it still sees the sidebar's plugin dict and the page identity.
    assert {"plugins", "current_endpoint", "page_title", "theme"} <= shell_reads()
    assert {"plugins", "current_endpoint", "page_title", "theme"} <= shared_context()


def test_a_sweep_that_would_have_caught_the_usage_page():
    broken = 'def page():\n    context = {"plugins": catalog}\n    return render_template("plugin_usage.html", **context)\n'

    assert [name for _line, _template, name in passed_names(broken)] == ["plugins"]


@pytest.mark.parametrize("path", route_files(), ids=lambda path: str(path.relative_to(REPO)))
def test_no_route_replaces_a_name_the_shell_reads(path):
    # A name the shell reads and `before_request` does not set is supplied by the page on purpose (`mode`, `github_stars`).
    shared = shell_reads() & shared_context()

    collisions = [
        f"{path.relative_to(REPO)}:{line} ({template}) passes `{name}`"
        for line, template, name in passed_names(path.read_text(encoding="utf-8"))
        if name in shared
    ]

    assert collisions == [], "the shell templates read these from the shared context, so the page breaks the sidebar or the header:\n" + "\n".join(collisions)
