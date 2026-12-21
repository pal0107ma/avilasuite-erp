app_name = "condominium_management"
app_title = "Condominium Management"
app_publisher = "ÁvilaSuite"
app_description = "Gestión operativa y financiera de condominios en Venezuela sobre Frappe/ERPNext"
app_email = "dev@avilasuite.com"
app_license = "mit"

required_apps = ["erpnext"]

before_install = "condominium_management.install.before_install"
auth_hooks = ["condominium_management.auth.authenticate_gateway_request"]

# Tareas programadas por sitio (horario Venezuela VET: 08:00 y reintento 13:00)
scheduler_events = {
    "cron": {
        "0 8,13 * * *": [
            "condominium_management.services.exchange_rate_sync.sync_daily_bcv_rate_for_site",
        ],
    },
}

# Exportar solo personalizaciones propias del módulo (nunca datos de cliente ni secretos)
fixtures = [
    {"dt": "Custom Field", "filters": [["module", "=", "Condominium Management"]]},
    {"dt": "Property Setter", "filters": [["module", "=", "Condominium Management"]]},
]
