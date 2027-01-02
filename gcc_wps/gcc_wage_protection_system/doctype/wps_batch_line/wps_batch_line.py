from frappe.model.document import Document

from gcc_wps.batches.permissions import deny


class WPSBatchLine(Document):
    def before_insert(self):
        deny()

    def before_validate(self):
        deny()

    def on_trash(self):
        deny()
