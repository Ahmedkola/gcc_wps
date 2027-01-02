frappe.ui.form.on("Payroll Entry", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1 || !frappe.user.has_role("WPS Payroll Maker")) return;

		frm.add_custom_button(__("Prepare WPS Batch"), () => {
			let request = 0;
			const refreshFormats = async () => {
				const current = ++request;
				const field = dialog.get_field("export_format");
				field.df.options = [{ value: "", label: __("Select employer and date") }];
				field.refresh();
				await field.set_value("");
				const employer = dialog.get_value("employer_profile");
				if (!employer || current !== request) return;

				field.df.options = [{ value: "", label: __("Loading compatible formats…") }];
				field.refresh();
				try {
					const { message } = await frappe.call({
						method: "gcc_wps.batches.api.format_options",
						args: {
							payroll_entry: frm.doc.name,
							employer_profile: employer,
							payment_date: dialog.get_value("payment_date"),
						},
					});
					if (current !== request) return;
					field.df.options = [
						{ value: "", label: message.length ? __("Select a format") : __("No compatible formats") },
						...message.map(({ id, code, version, status }) => ({
							value: id, label: frappe.utils.escape_html(`${code} · ${version} · ${status}`),
						})),
					];
					field.refresh();
				} catch {
					if (current !== request) return;
					field.df.options = [{ value: "", label: __("Could not load formats") }];
					field.refresh();
				}
			};

			const dialog = new frappe.ui.Dialog({
				title: __("Prepare WPS Batch"),
				fields: [
					{
						fieldname: "employer_profile", fieldtype: "Link", options: "WPS Employer Profile",
						label: __("WPS Employer Profile"), reqd: 1, onchange: refreshFormats,
						get_query: () => ({ filters: { company: frm.doc.company } }),
					},
					{ fieldname: "payment_date", fieldtype: "Date", label: __("Payment Date"), onchange: refreshFormats },
					{
						fieldname: "export_format", fieldtype: "Select", label: __("WPS Export Format"), reqd: 1,
						options: [{ value: "", label: __("Select employer and date") }],
					},
					{
						fieldname: "supersedes", fieldtype: "Link", options: "WPS Batch",
						label: __("Latest Batch to Supersede"),
						get_query: () => ({ filters: { payroll_entry: frm.doc.name } }),
					},
				],
				primary_action_label: __("Prepare"),
				async primary_action(values) {
					const result = await frappe.call({
						method: "gcc_wps.batches.api.prepare",
						args: { payroll_entry: frm.doc.name, ...values },
						freeze: true,
					});
					dialog.hide();
					frappe.set_route("Form", "WPS Batch", result.message);
				},
			});
			dialog.show();
		});
	},
});
