# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""One answer of a follow-up set (#1787): one row per question, one per chosen option for questions with
several choices. Rows rather than JSON, so Report Builder, group-by and exports work on them."""

from frappe.model.document import Document


class ConfiguratorFollowupAnswer(Document):
	pass
