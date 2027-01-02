from frappe.model.document import Document

from gcc_wps.batches.permissions import deny, require_internal


class WPSBatch(Document):
    before_insert = require_internal
    before_validate = require_internal
    before_update_after_submit = require_internal
    before_cancel = require_internal

    def on_trash(self):
        deny()
