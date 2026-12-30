"""A manual DEV run must publish nothing and write no cache that dev uses, whatever its ref."""

import re
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
PUSH = ("refs/heads/dev", "push")
MANUAL = [(ref, "workflow_dispatch") for ref in ("refs/heads/ci/some-change", "refs/heads/dev", "refs/heads/Dev", "refs/heads/master", "refs/tags/v1.6.0")]
REUSABLE = ["container-build.yml", "linux-build.yml", "integration-tests.yml"]


class Text(str):
    """GitHub compares strings without regard to case."""

    __hash__ = str.__hash__

    def __eq__(self, other):
        return self.casefold() == other.casefold() if isinstance(other, str) else False

    def __ne__(self, other):
        return not self == other


def load(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text())


def evaluate(expression, context):
    """Enough of the GitHub expression language for these workflows: Python's and/or return operands the same way."""
    python = expression.replace("&&", " and ").replace("||", " or ")
    python = re.sub(r"!(?!=)", " not ", python).strip()
    functions = {
        "format": lambda template, *args: template.format(*args),
        "startsWith": lambda value, prefix: str(value).startswith(prefix),
        "always": lambda: True,
        "failure": lambda: False,
        "cancelled": lambda: False,
        "true": True,
        "false": False,
    }
    return eval(python, {"__builtins__": {}}, functions | context)  # noqa: S307 - expressions from this repository


def render(value, context):
    if not isinstance(value, str):
        return value
    whole = re.fullmatch(r"\$\{\{((?:(?!\}\}).)*)\}\}", value)
    if whole:
        return evaluate(whole[1], context)
    return re.sub(r"\$\{\{(.*?)\}\}", lambda m: str(evaluate(m[1], context)), value)


def github(ref, event):
    return NS(ref=Text(ref), run_id=7, event_name=Text(event), actor="someone", sha="abc")


def caller_jobs(workflow):
    return [job for job in load(workflow)["jobs"].values() if job.get("uses", "").rsplit("/", 1)[-1] in REUSABLE]


def called_inputs(job, ref, event):
    matrix = NS(image="bunkerweb", dockerfile="src/bw/Dockerfile", linux="ubuntu", package="deb", test="Docker;x")
    context = {"github": github(ref, event), "matrix": matrix, "needs": NS()}
    declared = {"TAG": "", "CANDIDATE": "", "CACHE_SUFFIX": "", "CACHE": True}
    return declared | {key: render(value, context) for key, value in job["with"].items()}


def writes(name, inputs, ref, event):
    """Image tags and cache writes a called workflow would use with these inputs."""
    context = {
        "github": github(ref, event),
        "inputs": NS(**{key: Text(value) if isinstance(value, str) else value for key, value in inputs.items()}),
        "env": NS(ARCH="amd64", LARCH="amd64"),
        "needs": NS(setup=NS(outputs=NS(integration="Kubernetes", linux_name="ubuntu"))),
        "steps": NS(meta=NS(outputs=NS(labels="")), trivy=NS(outputs=NS(date="today"))),
    }
    tags, caches = [], []
    for job in load(name)["jobs"].values():
        for step in job.get("steps", []):
            uses, options = step.get("uses", ""), step.get("with", {})
            for text in [options.get("tags"), options.get("images"), step.get("run")]:
                if not text or "-tests:" not in text or "inputs.CANDIDATE }}" in text:
                    continue
                for key, value in step.get("env", {}).items():
                    text = text.replace(f"${key}", str(render(value, context))) if key == "TAG" else text
                tags += re.findall(r"-tests:(\$\{\{.*?\}\}|[^\s\"']+)", text)
            if options.get("cache-to") and (cache := render(options["cache-to"], context)):
                caches.append(cache)
            if uses.startswith("actions/cache@") or uses.startswith("actions/cache/save@"):
                if evaluate(step.get("if", "${{ true }}").strip()[3:-2], context):
                    caches.append(uses)
            if uses.startswith("medyagh/setup-minikube@") and render(options.get("cache", True), context):
                caches.append(uses)
    return [render(tag, context) for tag in tags], caches


def test_every_dev_job_that_builds_or_pulls_is_covered():
    assert {job["uses"].rsplit("/", 1)[-1] for job in caller_jobs("dev.yml")} == set(REUSABLE)
    assert len(caller_jobs("dev.yml")) == 8


@pytest.mark.parametrize("ref,event,tag", [(*PUSH, "dev")] + [(*run, "proof-7") for run in MANUAL])
def test_run_uses_one_tag_and_writes_caches_only_on_push(ref, event, tag):
    seen_caches = []
    for job in caller_jobs("dev.yml"):
        name = job["uses"].rsplit("/", 1)[-1]
        inputs = called_inputs(job, ref, event)
        assert inputs["RELEASE"] == "dev"
        assert inputs["TAG"] == tag
        tags, caches = writes(name, inputs, ref, event)
        assert tags and set(tags) == {tag}, (name, tags)
        seen_caches += caches
    if event != "push":
        assert seen_caches == []
        return
    joined = "\n".join(seen_caches)
    assert "bw-images-cache:bunkerweb-dev,mode=max" in joined
    assert "type=gha,scope=ubuntu-dev,mode=min" in joined
    assert "type=gha,scope=ubuntu-dev-tests,mode=min" in joined
    assert "actions/cache@" in joined and "medyagh/setup-minikube@" in joined


@pytest.mark.parametrize("name", REUSABLE)
def test_caller_without_tag_keeps_release_tag_and_caches(name):
    inputs = {"RELEASE": "testing", "TAG": "", "CANDIDATE": "", "CACHE_SUFFIX": "", "CACHE": True}
    inputs |= {"IMAGE": "ui", "LINUX": "ubuntu", "TYPE": "core"}
    tags, caches = writes(name, inputs, "refs/heads/staging", "push")
    assert set(tags) == {"testing"}
    assert caches
    declared = load(name)[True]["workflow_call"]["inputs"]["TAG"]  # YAML reads `on:` as True
    assert declared["required"] is False and declared["default"] == ""


@pytest.mark.parametrize("workflow", ["staging.yml", "ui.yml", "release.yml"])
def test_other_callers_pass_no_tag(workflow):
    assert caller_jobs(workflow)
    assert all("TAG" not in job["with"] for job in caller_jobs(workflow))


@pytest.mark.parametrize("ref,event,published", [(*PUSH, True)] + [(*run, False) for run in MANUAL])
def test_images_are_published_only_on_push(ref, event, published):
    condition = load("dev.yml")["jobs"]["push-dev"]["if"]
    assert bool(render(condition, {"github": github(ref, event)})) is published


def test_proof_runs_do_not_share_the_dev_concurrency_group():
    group = load("dev.yml")["concurrency"]
    assert render(group, {"github": github(*PUSH)}) == "dev-tests"
    for ref, event in MANUAL:
        assert render(group, {"github": github(ref, event)}) == f"dev-proof-{ref}"


PUBLISHING = [PUSH, ("refs/tags/v1.6.0", "push"), ("refs/heads/master", "schedule")]


@pytest.mark.parametrize("ref,event,manual", [(*run, False) for run in PUBLISHING] + [(*run, True) for run in MANUAL])
def test_manual_runs_submit_no_score_and_save_no_codeql_cache(ref, event, manual):
    context = {"github": github(ref, event)}
    plumber = next(step for step in load("plumber.yml")["jobs"]["plumber"]["steps"] if step["name"] == "Run Plumber")
    assert bool(render(plumber["with"]["score-push"], context)) is not manual
    codeql = next(step for step in load("codeql.yml")["jobs"]["code-security"]["steps"] if step["name"] == "Initialize CodeQL")
    assert render(codeql["with"]["trap-caching"], context) == ("false" if manual else "")
    assert render(codeql["env"]["CODEQL_OVERLAY_DATABASE_MODE"], context) == ("none" if manual else "")
