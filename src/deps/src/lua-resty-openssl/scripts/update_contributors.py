"""Update the README from paginated GitHub contributor data read on stdin."""

import json
import sys
from html import escape
from pathlib import Path


START = "<!-- contributors:start -->"
END = "<!-- contributors:end -->"


def render_avatars(pages):
    contributors = []
    for page in pages:
        for account in page:
            if account["type"] == "User" and not account["login"].lower().endswith("[bot]"):
                contributors.append(account)

    contributors.sort(key=lambda account: account["login"].lower())
    avatars = ["<p>"]
    for account in contributors:
        login = escape(account["login"])
        profile = escape(account["html_url"])
        avatar = escape(account["avatar_url"])
        avatars.append(
            f'  <a href="{profile}"><img src="{avatar}" '
            f'width="48" height="48" alt="@{login}" title="@{login}"></a>'
        )
    avatars.append("</p>")
    return "\n".join(avatars)


def main():
    path = Path("README.md")
    readme = path.read_text(encoding="utf-8")
    before, start, rest = readme.partition(START)
    _, end, after = rest.partition(END)
    if not start or not end or readme.count(START) != 1 or readme.count(END) != 1:
        sys.exit("Expected one pair of contributor markers in README.md")

    avatars = render_avatars(json.load(sys.stdin))
    updated_readme = f"{before}{start}\n{avatars}\n{end}{after}"
    if updated_readme != readme:
        path.write_text(updated_readme, encoding="utf-8")


if __name__ == "__main__":
    main()
