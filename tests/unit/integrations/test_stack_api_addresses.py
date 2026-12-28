"""Every published stack must tell each component where the API and the job broker really are.

A component that names a host no service of its stack carries loops on "API is not yet available"
for ever: nothing is applied and nothing ever says which line of the file is wrong.
"""

import re
import textwrap
from ipaddress import ip_network
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
# Where each API client reads API_URL, hence the address it dials when a stack leaves it out.
CLIENTS = {"scheduler": "src/scheduler/main.py", "autoconf": "src/autoconf/main.py", "ui": "src/ui/app/dependencies.py"}
DEFAULTS = {role: re.search(r'"API_URL",[^\n]*?"(http://[^"]+)"', (ROOT / path).read_text(encoding="utf-8")).group(1) for role, path in CLIENTS.items()}
API_PORT = re.search(r'getenv\("LISTEN_PORT", "(\d+)"\)', (ROOT / "src/api/utils/gunicorn.conf.py").read_text(encoding="utf-8")).group(1)
IMAGE = re.compile(r"bunkerity/bunkerweb(?:-(api|scheduler|worker|ui|autoconf))?:")
# The documentation pages that carry whole stacks; the other blocks of these pages are excerpts.
PAGES = ("integrations.md", "quickstart-guide.md", "web-ui.md", "api.md", "features.md", "advanced.md")


def _fences(path):
    """Every YAML block of a page as (line, text), excerpts included."""
    text = path.read_text(encoding="utf-8")
    for match in re.finditer(r"^([ \t]*)```ya?ml[^\n]*\n(.*?)^\1```", text, re.DOTALL | re.MULTILINE):
        yield text[: match.start()].count("\n") + 1, textwrap.dedent(match.group(2))


def _blocks(path):
    for line, block in _fences(path):
        # An excerpt says so with "..."; a whole stack declares its services and its networks.
        if (
            re.search(r"^services:", block, re.MULTILINE)
            and re.search(r"^networks:", block, re.MULTILINE)
            and not re.search(r"^\s*\.\.\.", block, re.MULTILINE)
        ):
            yield line, block


def _stacks():
    files = sorted(ROOT.glob("misc/integrations/*.yml")) + sorted(ROOT.glob("examples/*/docker-compose*.yml"))
    for path in files:
        # examples/bigbluebutton is a snippet to merge into another file: drop its "..." placeholders.
        yield str(path.relative_to(ROOT)), re.sub(r"^ +\.\.\.$", "", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    pages = [path for name in PAGES for path in sorted(ROOT.glob(f"docs/**/{name}"))]
    for path in pages + sorted(ROOT.glob("src/common/core/*/README*.md")):
        for line, block in _blocks(path):
            yield f"{path.relative_to(ROOT)}:{line}", block


def _env(service):
    env = service.get("environment") or {}
    return env if isinstance(env, dict) else dict(item.partition("=")[::2] for item in env)


def _parse(text):
    """Return the BunkerWeb components as (role, env) and the addressable services as {name: ports or None}."""
    components, services = [], {}
    for document in filter(None, yaml.safe_load_all(text)):
        containers = []
        if "services" in document:
            for name, service in document["services"].items():
                services[name] = None
                containers.append((service.get("image", ""), _env(service)))
        elif document.get("kind") == "Service":
            services[document["metadata"]["name"]] = [port["port"] for port in document["spec"].get("ports", [])]
        elif document.get("kind") in ("Deployment", "DaemonSet"):
            for container in document["spec"]["template"]["spec"]["containers"]:
                containers.append((container["image"], {item["name"]: item.get("value") for item in container.get("env", [])}))
        for image, env in containers:
            if match := IMAGE.search(image):
                components.append((match.group(1) or "bunkerweb", env))
    return components, services


def _reaches(url, services, default_port):
    """The host is a service of the stack (bare or cluster FQDN) and, on Kubernetes, the Service carries the port."""
    match = re.match(r"\w+://(?:[^@/]*@)?([^:/.]+)[^:/]*(?::(\d+))?", url)
    host, port = match.group(1), match.group(2) or default_port
    return host in services and (services[host] is None or int(port) in services[host])


STACKS = {name: parsed for name, text in _stacks() if IMAGE.search(text) and (parsed := _parse(text))[0]}
CONTROL_PLANE = [name for name, (components, _) in STACKS.items() if {role for role, _ in components} & set(CLIENTS)]


def test_there_are_stacks_to_check():
    """A glob or a filter that silently matches nothing would make every assertion below vacuously true."""
    assert sum(name.startswith("misc/") for name in CONTROL_PLANE) >= 25
    assert sum(name.startswith("examples/") for name in CONTROL_PLANE) >= 40
    assert sum(name.startswith(("docs/", "src/")) for name in CONTROL_PLANE) >= 30
    assert sum("advanced.md:" in name for name in CONTROL_PLANE) >= 30


@pytest.mark.parametrize("role", CLIENTS)
def test_the_default_api_address_is_the_one_the_api_listens_on(role):
    assert DEFAULTS[role] == f"http://bw-api:{API_PORT}"


@pytest.mark.parametrize("name", CONTROL_PLANE)
def test_every_component_reaches_the_api_and_the_broker_of_its_stack(name):
    components, services = STACKS[name]
    envs = dict(components)
    api = envs.get("api")
    problems = []

    if "scheduler" in envs:
        problems += [f"no {role} in the stack" for role in ("api", "worker") if role not in envs]

    listen = str((api or {}).get("API_LISTEN_PORT") or (api or {}).get("LISTEN_PORT") or API_PORT)
    for role in CLIENTS:
        if role not in envs or api is None:
            continue
        url = envs[role].get("API_URL") or DEFAULTS[role]
        port = re.search(r":(\d+)/?$", url)
        if not _reaches(url, services, listen) or not port or port.group(1) != listen:
            problems.append(f"{role}: API_URL {url} names no service of the stack listening on {listen}")

    # One token for the whole stack: the clients present it to the API, the worker to the instances.
    if api is not None and len({env.get("API_TOKEN") for env in envs.values()}) > 1:
        problems.append(f"API_TOKEN differs between {({role: env.get('API_TOKEN') for role, env in envs.items()})}")
    if api is not None and not api.get("API_TOKEN"):
        problems.append("api: API_TOKEN is empty, so no component can authenticate")

    for role in ("api", "worker"):
        broker = envs.get(role, {}).get("CELERY_BROKER_URL")
        if role in envs and not (broker and _reaches(broker, services, "6379")):
            problems.append(f"{role}: CELERY_BROKER_URL {broker} names no service of the stack")

    assert not problems, f"{name}: " + "; ".join(problems)


def test_a_volume_claim_names_only_a_volume_the_stack_creates():
    """A claim bound by name to a volume nobody creates stays Pending, and its database never starts."""
    pinned = []
    for path in sorted(ROOT.glob("misc/integrations/k8s.*.yml")):
        documents = list(filter(None, yaml.safe_load_all(path.read_text(encoding="utf-8"))))
        volumes = {document["metadata"]["name"] for document in documents if document["kind"] == "PersistentVolume"}
        pinned += [
            f"{path.name}: {document['spec']['volumeName']}"
            for document in documents
            if document["kind"] == "PersistentVolumeClaim" and document["spec"].get("volumeName") not in (None, *volumes)
        ]
    assert not pinned, f"claims bound to a volume the file does not create: {pinned}"


def test_the_quickstart_yaml_parses():
    """A block `docker compose` or `kubectl` refuses once pasted, a tab-indented one for instance."""
    broken = []
    for path in sorted(ROOT.glob("docs/**/quickstart-guide.md")):
        for match in re.finditer(r"^([ \t]*)```ya?ml[^\n]*\n(.*?)^\1```", path.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE):
            block = textwrap.dedent(match.group(2))
            if re.search(r"^\s*\.\.\.", block, re.MULTILINE):
                continue
            try:
                list(yaml.safe_load_all(block))
            except yaml.YAMLError as error:
                broken.append(f"{path.relative_to(ROOT)}: {str(error).splitlines()[0]}")
    assert not broken, "; ".join(broken)


def _documented_compose_blocks():
    """Every Compose block of the documentation, excerpts included: a reader copies those lines too."""
    for path in sorted(ROOT.glob("docs/**/*.md")) + sorted(ROOT.glob("src/common/core/*/README*.md")):
        for line, block in _fences(path):
            if not re.search(r"^apiVersion:", block, re.MULTILINE):
                yield f"{path.relative_to(ROOT)}:{line}", block


def test_no_documented_compose_block_prints_an_api_token():
    """The token gives full control of the API: a value printed in the documentation is one everybody knows."""
    token = re.compile(r"""^\s*(?:#\s*)?(?:-\s*)?["']?\w*API_TOKEN["']?\s*[:=]\s*["']?([^"'\s#]+)""", re.MULTILINE)
    printed = [f"{name}: {value}" for name, block in _documented_compose_blocks() for value in token.findall(block) if not value.startswith("$")]
    assert not printed, f"fixed API tokens in the documentation: {printed}"


def test_no_documented_compose_value_is_wrapped_in_escaped_quotes():
    """`KEY: \\"value\\"` is valid YAML, but the backslashes and quotes become part of the value."""
    escaped = [name for name, block in _documented_compose_blocks() if re.search(r'^\s*(?:-|[\w.]+:)\s+\\"', block, re.MULTILINE)]
    assert not escaped, f"escaped quotes in {escaped}"


def test_no_documented_stack_declares_a_network_named_ipam():
    """An `ipam:` indented one level short is no address block but a second network, and Compose refuses the file."""
    misplaced = [name for name, block in _documented_compose_blocks() if re.search(r"^networks:(?:\n(?: .*)?)*?\n  ipam:", block, re.MULTILINE)]
    assert not misplaced, f"ipam outside its network in {misplaced}"


def test_the_api_allowlist_covers_a_network_each_caller_shares_with_it():
    """With API_WHITELIST_IPS set, a caller on a network outside it gets 403 on every request."""
    checked, refused = [], []
    for name, text in _stacks():
        for document in filter(None, yaml.safe_load_all(text)):
            services = document.get("services") or {}
            api = next((service for service in services.values() if "bunkerweb-api:" in service.get("image", "")), {})
            if not (allowed := [ip_network(item) for item in _env(api).get("API_WHITELIST_IPS", "").split()]):
                continue
            for caller, service in services.items():
                role = IMAGE.search(service.get("image", ""))
                # The MCP server is the one caller that is no BunkerWeb component.
                if not (role and role.group(1) in CLIENTS) and "BUNKERWEB_BASE_URL" not in _env(service):
                    continue
                subnets = [
                    ip_network(config["subnet"])
                    for network in set(service.get("networks") or ()) & set(api.get("networks") or ())
                    for config in ((document["networks"][network] or {}).get("ipam") or {}).get("config", [])
                ]
                checked.append(f"{name} {caller}")
                if not any(subnet.version == net.version and subnet.subnet_of(net) for subnet in subnets for net in allowed):
                    refused.append(f"{name} {caller}")
    assert any(item.startswith("examples/mcp-stack/") and item.endswith(" bw-mcp") for item in checked)
    assert not refused, f"callers outside API_WHITELIST_IPS: {refused}"
