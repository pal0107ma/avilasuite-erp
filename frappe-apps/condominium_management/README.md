# Condominium Management (`condominium_management`)

App personalizada de Frappe/ERPNext para la vertical de gestión de condominios en Venezuela de **ÁvilaSuite**.

## Alcance actual (Fase 1 — Núcleo Operativo y Motor Financiero)

- **Configuración y datos base:** `Condominium Settings`, `Condominium Unit`, `Ownership History` (deuda ligada a la unidad conforme LPH Venezuela), `Condominium Fund` y `Exchange Rate Snapshot` (moneda base `USD` + soporte dual `VES`).
- **Gastos y cierre mensual determinista (`Decimal`):** `Condominium Expense`, `Monthly Settlement` (snapshot inmutable único por `YYYY-MM`, método del mayor resto de Hamilton al centavo exacto) y `Condominium Notice` (aviso inmutable por unidad).
- **Almacenamiento S3 / MinIO:** servicio `boto3` listo para comprobantes, adjuntos y PDFs contra `minio:9000`.
- **API v1 interna:** fachada `@frappe.whitelist()` en `condominium_management.api.v1`.

*(Nota: `auth_hooks` de APISIX, capa de `owners`, roles RF-09 y HRMS/nómina se incorporarán en iteraciones siguientes.)*

## Pruebas unitarias locales (sin requerir Frappe/Docker)

```bash
cd frappe-apps/condominium_management
python3 -m unittest discover -s tests -v
```
