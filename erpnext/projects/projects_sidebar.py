"""Project Board in the stock Projects sidebar. See `erpnext.setup.sidebar_links`."""

from erpnext.setup.sidebar_links import add_links

SIDEBAR = "Projects"
INSERT_AFTER = "Task"
LINKS = (
	{
		"label": "Project Board",
		"link_to": "project-board",
		"link_type": "Page",
		"icon": "list-tree",
	},
)


def add_project_links():
	add_links(SIDEBAR, INSERT_AFTER, LINKS)
