"""A global reverse proxy host with a service-only URL must not slip a second ``location`` past the guard.

``location_claims._trigger_occupancy`` reads a rule's path next to the trigger that makes it render,
under the same prefix. A service that inherits ``REVERSE_PROXY_HOST`` and sets only its own
``REVERSE_PROXY_URL`` has its path in the ``<service>_`` pass, where the trigger is absent, so the
registry could claim the global path (``/``) while ``Templator`` merges the service URL and renders
the location at ``/api``. A redirect of the same service on ``/api`` would then pass the save and
reach NGINX as ``duplicate location "/api"``.

The configuration goes through the real ``save_config`` and the real ``Templator`` (``render_db_tree``).
"""

from re import findall

SERVICE = "app1.example.com"
PROXY = {"USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST": "http://backend:8080"}
REDIRECT = {"REDIRECT_TO": "https://elsewhere.example.com"}


def _locations(tree, path):
    """Every ``location`` line for ``path`` that the service's block ends up with."""
    lines = []
    for name, text in tree.items():
        if name.startswith(f"{SERVICE}/"):
            lines += findall(rf"^\s*location\s+(?:\S+\s+)?\"?{path}\"?\s*\{{", text, flags=8)
    return lines


def test_an_inherited_proxy_host_with_a_service_url_cannot_share_a_path_with_a_redirect(render_db_tree):
    try:
        tree = render_db_tree(PROXY, {SERVICE: {"REVERSE_PROXY_URL": "/api", "REDIRECT_FROM": "/api"} | REDIRECT})
    except AssertionError as refused:
        # The guard saw the collision: the save was refused with a sentence naming both families.
        assert "/api" in str(refused) and "reverse proxy" in str(refused) and "redirect" in str(refused), str(refused)
        return
    assert len(_locations(tree, "/api")) <= 1, "the save passed the guard and the templates rendered two location blocks for /api"
