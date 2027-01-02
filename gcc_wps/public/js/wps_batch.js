frappe.ui.form.on("WPS Batch", {
	refresh(frm) {
		if (!frappe.user.has_role("WPS Payroll Approver") || frm.doc.prepared_by === frappe.session.user) return;
		if (!frm.doc.payable_basis || !frm.doc.payable_total) return;

		const approved = Boolean(frm.doc.approved_by);
		if (frm.doc.artifact) return;
		const isAdcb = frm.doc.payable_basis.startsWith("uae-adcb-procash-");
		const generateLabel = isAdcb ? __("Generate Synthetic ADCB SIF") : __("Generate Synthetic Fixture");
		frm.add_custom_button(approved ? generateLabel : __("Approve WPS Batch"), async () => {
			await frappe.call({
				method: approved ? "gcc_wps.batches.api.generate" : "gcc_wps.batches.api.approve",
				args: { name: frm.doc.name },
				freeze: true,
			});
			await frm.reload_doc();
		});
	},
});
