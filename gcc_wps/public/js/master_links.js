function wps_master_filters(frm, fields) {
    return Object.fromEntries(fields.filter((field) => frm.doc[field]).map((field) => [field, frm.doc[field]]));
}

frappe.ui.form.on("WPS Export Format", {
    setup(frm) {
        frm.set_query("provider", () => ({
            filters: wps_master_filters(frm, ["country"]),
        }));
        frm.set_query("supersedes_format", () => ({
            filters: wps_master_filters(frm, ["country", "provider", "format_code"]),
        }));
    },
});

frappe.ui.form.on("WPS Employer Profile", {
    setup(frm) {
        frm.set_query("provider", () => ({
            filters: wps_master_filters(frm, ["company", "country"]),
        }));
        frm.set_query("bank_account", () => ({
            filters: { disabled: 0, company: frm.doc.payer_company || "" },
        }));
    },
});

frappe.ui.form.on("WPS Employee Profile", {
    setup(frm) {
        frm.set_query("employer_profile", () => ({
            filters: wps_master_filters(frm, ["company", "country"]),
        }));
        frm.set_query("employee", () => ({
            filters: { company: frm.doc.company || "" },
        }));
    },
});

frappe.ui.form.on("WPS Salary Component Mapping", {
    setup(frm) {
        frm.set_query("employer_profile", () => ({
            filters: wps_master_filters(frm, ["company", "country"]),
        }));
        frm.set_query("export_format", () => ({
            filters: wps_master_filters(frm, ["company", "country"]),
        }));
        frm.set_query("salary_component", () => ({
            filters: { disabled: 0 },
        }));
    },
});
