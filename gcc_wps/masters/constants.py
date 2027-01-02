SETTINGS = "WPS Settings"
COUNTRY = "WPS Country Configuration"
PROVIDER = "WPS Provider"
FORMAT = "WPS Export Format"
EMPLOYER = "WPS Employer Profile"
EMPLOYEE = "WPS Employee Profile"
MAPPING = "WPS Salary Component Mapping"

GLOBAL_CATALOG = (COUNTRY, PROVIDER, FORMAT)
COMPANY_MASTERS = (EMPLOYER, EMPLOYEE, MAPPING)
MASTERS = (SETTINGS, *GLOBAL_CATALOG, *COMPANY_MASTERS)

CONFIGURATION_MANAGER = "WPS Configuration Manager"
FINANCE = "WPS Finance"
OPERATORS = {"WPS Payroll Maker", "WPS Payroll Approver", "WPS Auditor", FINANCE}
SENSITIVE_FIELDS = {
    EMPLOYER: ("registration_id", "payer_code", "bank_account"),
    EMPLOYEE: ("identity_value", "account_value", "routing_code"),
}

SCOPES = {
    COUNTRY: ("country", "rule_family"),
    PROVIDER: ("country", "provider_code", "channel_code"),
    FORMAT: ("country", "provider", "format_code", "version"),
    EMPLOYER: ("company", "employer_code", "provider", "payer_code"),
    EMPLOYEE: ("company", "employer_profile", "employee", "identity_type"),
    MAPPING: ("company", "employer_profile", "export_format", "salary_component", "direction"),
}

SAFE_LABELS = {
    COUNTRY: ("country_code", "rule_family"),
    PROVIDER: ("provider_name", "provider_code", "channel_code", "channel_name"),
    FORMAT: ("format_code", "version"),
    EMPLOYER: ("legal_name", "employer_code"),
    EMPLOYEE: ("employee",),
    MAPPING: ("salary_component", "provider_category"),
}
