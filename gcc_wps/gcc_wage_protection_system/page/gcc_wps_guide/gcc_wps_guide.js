frappe.pages["gcc-wps-guide"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("WPS Guide"),
		single_column: true,
	});

	$("<p>")
		.addClass("text-muted")
		.text(__("WPS exports and payment tracking are planned for later phases."))
		.appendTo(page.main);

	$("<p>")
		.text(__("Use the workspace shortcuts to open payroll and accounting records your existing roles allow."))
		.appendTo(page.main);
};
