"""#3658: the services table shows how many other server names a service has, and its search box finds them.

The table only rendered the service ID, which is the first name in ``SERVER_NAME``, so the other names were absent from
the page and DataTables had nothing to match. The page is rendered here by the real app over a real ``Database``.

DataTables searches a cell by its ``data-search`` attribute when it has one, and decides that for the whole column from
the first row: a row without the attribute would not be searchable by name at all.
"""

from html.parser import HTMLParser

import pytest

from fixtures.seed import add_global_value, add_service, add_service_setting, seed_minimal

SEEDED = "app1.example.com"  # the service seed_minimal() creates, with no SERVER_NAME row of its own


class NameCells(HTMLParser):
    """Collects, for each row of the table, the name cell's ``data-search``, its visible text and the badge's attributes."""

    def __init__(self):
        super().__init__()
        self.cells, self._open = [], False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "td":
            self._open = "data-search" in attrs
            if self._open:
                self.cells.append({"search": attrs["data-search"], "text": "", "badge": None})
        elif self._open and "service-aliases" in (attrs.get("class") or "").split():
            self.cells[-1]["badge"] = attrs

    def handle_endtag(self, tag):
        if tag == "td":
            self._open = False

    def handle_data(self, data):
        if self._open:
            self.cells[-1]["text"] += data


@pytest.fixture
def name_cells(um, db):
    """Render ``/services`` from what ``db`` holds; returns ``{service ID: its name cell}``."""
    seed_minimal(db)
    um.db.get_services.side_effect = db.get_services
    um.db.get_config.side_effect = db.get_config
    um.db.get_custom_configs.return_value = []
    um.db.get_templates.return_value = {}
    um.db.get_ui_user_columns_preferences.return_value = {}

    def render():
        response = um.client().get("/services")
        assert response.status_code == 200
        page = response.get_data(as_text=True)
        parser = NameCells()
        parser.feed(page)
        cells = {cell["text"].strip(): cell for cell in parser.cells}
        assert len(cells) == len(parser.cells) == len(db.get_services(with_drafts=True)), "every row needs data-search"
        return cells, page

    return render


def _service(db, *names, is_draft=False):
    add_service(db, names[0], is_draft=is_draft)
    add_service_setting(db, service_id=names[0], setting_id="SERVER_NAME", value=" ".join(names))


def test_the_other_names_are_counted_listed_and_searchable(db, name_cells):
    add_global_value(db, setting_id="MULTISITE", value="yes")
    _service(db, "shop.example.com", "www.shop.example.com", "store.example.com", "pay.example.com")

    cell = name_cells()[0]["shop.example.com"]

    assert cell["search"] == "shop.example.com www.shop.example.com store.example.com pay.example.com"
    assert cell["badge"]["data-count"] == "3"
    listed = "www.shop.example.com, store.example.com, pay.example.com"
    assert cell["badge"]["data-bs-original-title"] == cell["badge"]["aria-label"] == listed


def test_the_cell_text_stays_the_service_id(db, name_cells):
    """Exports and the bulk actions read the cell text; ``name_cells`` keys the cells by it."""
    add_global_value(db, setting_id="MULTISITE", value="yes")
    _service(db, "shop.example.com", "store.example.com")

    assert set(name_cells()[0]) == {SEEDED, "shop.example.com"}


def test_a_service_with_one_name_has_no_badge_but_stays_searchable(db, name_cells):
    add_global_value(db, setting_id="MULTISITE", value="yes")
    _service(db, "blog.example.com")

    cells = name_cells()[0]

    for service in ("blog.example.com", SEEDED):
        assert cells[service]["badge"] is None and cells[service]["search"] == service


def test_a_draft_service_shows_its_names_too(db, name_cells):
    add_global_value(db, setting_id="MULTISITE", value="yes")
    _service(db, "draft.example.com", "next.example.com", is_draft=True)

    assert name_cells()[0]["draft.example.com"]["search"] == "draft.example.com next.example.com"


def test_repeated_names_are_counted_once(db, name_cells):
    add_global_value(db, setting_id="MULTISITE", value="yes")
    _service(db, "shop.example.com", "store.example.com", "shop.example.com", "store.example.com")

    assert name_cells()[0]["shop.example.com"]["badge"]["data-count"] == "1"


def test_outside_multisite_the_names_come_from_the_global_list(db, name_cells):
    add_global_value(db, setting_id="SERVER_NAME", value=f"{SEEDED} www.example.com")

    cell = name_cells()[0][SEEDED]

    assert cell["search"] == f"{SEEDED} www.example.com" and cell["badge"]["data-count"] == "1"


def test_outside_multisite_other_services_are_not_mistaken_for_names(db, name_cells):
    add_service(db, "leftover.example.com")

    cells = name_cells()[0]

    assert all(cell["badge"] is None and cell["search"] == service for service, cell in cells.items())


def test_a_name_with_markup_is_escaped(db, name_cells):
    """The ``SERVER_NAME`` regex accepts ``<`` and ``>``."""
    add_global_value(db, setting_id="MULTISITE", value="yes")
    _service(db, "shop.example.com", 'x"><img/src=x>')

    cells, page = name_cells()

    assert cells["shop.example.com"]["badge"]["data-bs-original-title"] == 'x"><img/src=x>'
    assert "<img/src=x>" not in page
