"""Exportadores puros CSV (UTF-8 BOM) y XLSX multi-hoja (OOXML sin dependencias externas)."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import io
import re
from typing import Any, Sequence
from xml.sax.saxutils import escape as xml_escape
import zipfile


@dataclass(frozen=True)
class WorkbookSheet:
    name: str
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]


def _sanitize_sheet_name(raw: str, index: int) -> str:
    cleaned = re.sub(r"[:\\/?*\[\]]", "_", (raw or "").strip())
    if not cleaned:
        cleaned = f"Hoja{index}"
    return cleaned[:31]


def _col_letter(col_idx_1based: int) -> str:
    letters = []
    n = col_idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))


def _is_numeric_value(val: Any) -> bool:
    if isinstance(val, bool) or val is None:
        return False
    if isinstance(val, (int, float, Decimal)):
        return True
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return False
        # Evitar convertir códigos con ceros iniciales (e.g. "00123") o fechas/RIF
        if len(s) > 1 and s[0] == "0" and s[1] != ".":
            return False
        try:
            Decimal(s)
            return True
        except InvalidOperation:
            return False
    return False


def export_rows_to_csv(
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    include_bom: bool = True,
) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(list(columns))
    for row in rows:
        writer.writerow(["" if v is None else str(v) for v in row])
    text = buf.getvalue()
    encoding = "utf-8-sig" if include_bom else "utf-8"
    return text.encode(encoding)


def _build_worksheet_xml(sheet: WorkbookSheet) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
        "<sheetData>",
    ]

    # Encabezado (fila 1, estilo 1 = negrita)
    header_cells = []
    for c_idx, col_name in enumerate(sheet.columns, start=1):
        ref = f"{_col_letter(c_idx)}1"
        header_cells.append(
            f'<c r="{ref}" t="inlineStr" s="1"><is><t>{xml_escape(str(col_name))}</t></is></c>'
        )
    lines.append(f'<row r="1">{"".join(header_cells)}</row>')

    # Filas de datos
    for r_offset, row in enumerate(sheet.rows, start=2):
        cells = []
        for c_idx, val in enumerate(row, start=1):
            ref = f"{_col_letter(c_idx)}{r_offset}"
            if val is None or val == "":
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t></t></is></c>')
            elif _is_numeric_value(val):
                cells.append(f'<c r="{ref}"><v>{xml_escape(str(val).strip())}</v></c>')
            else:
                cells.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{xml_escape(str(val))}</t></is></c>'
                )
        lines.append(f'<row r="{r_offset}">{"".join(cells)}</row>')

    lines.append("</sheetData>")
    lines.append("</worksheet>")
    return "".join(lines)


def export_sheets_to_xlsx(sheets: Sequence[WorkbookSheet]) -> bytes:
    """Genera un archivo .xlsx OOXML válido y multi-hoja usando únicamente stdlib."""
    if not sheets:
        raise ValueError("Se requiere al menos una hoja para generar el archivo XLSX.")

    sanitized_names: list[str] = []
    used: set[str] = set()
    for idx, sh in enumerate(sheets, start=1):
        base = _sanitize_sheet_name(sh.name, idx)
        candidate = base
        suffix = 2
        while candidate in used:
            tail = f"_{suffix}"
            candidate = f"{base[: 31 - len(tail)]}{tail}"
            suffix += 1
        used.add(candidate)
        sanitized_names.append(candidate)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # [Content_Types].xml
        sheet_overrides = "".join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            f'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(1, len(sheets) + 1)
        )
        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            f"{sheet_overrides}"
            "</Types>"
        )
        zf.writestr("[Content_Types].xml", content_types)

        # _rels/.rels
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/>'
            "</Relationships>",
        )

        # xl/styles.xml (s="0" normal, s="1" negrita)
        zf.writestr(
            "xl/styles.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2">'
            '<font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><name val="Calibri"/></font>'
            "</fonts>"
            '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
            '<borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2">'
            '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
            "</cellXfs>"
            "</styleSheet>",
        )

        # xl/workbook.xml y xl/_rels/workbook.xml.rels
        wb_sheets_xml = []
        wb_rels_xml = [
            '<Relationship Id="rIdStyles" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/>'
        ]
        for idx, (sh, s_name) in enumerate(zip(sheets, sanitized_names), start=1):
            wb_sheets_xml.append(
                f'<sheet name="{xml_escape(s_name)}" sheetId="{idx}" r:id="rId{idx}"/>'
            )
            wb_rels_xml.append(
                f'<Relationship Id="rId{idx}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{idx}.xml"/>'
            )
            zf.writestr(f"xl/worksheets/sheet{idx}.xml", _build_worksheet_xml(sh))

        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets>{"".join(wb_sheets_xml)}</sheets>'
            "</workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{"".join(wb_rels_xml)}'
            "</Relationships>",
        )

    return buf.getvalue()


def report_to_workbook_sheets(report_type: str, data: dict[str, Any]) -> list[WorkbookSheet]:
    """Convierte cualquiera de los reportes RF-11 en una lista de WorkbookSheet para CSV/XLSX."""
    if report_type == "income_vs_expense":
        cb = data["cash_basis"]
        ab = data["accrual_basis"]
        return [
            WorkbookSheet(
                name="Ingresos vs Egresos",
                columns=("Sección", "Indicador", "Valor"),
                rows=(
                    ("Base Caja", "Ingresos USD", cb["income_usd"]),
                    ("Base Caja", "Ingresos VES", cb["income_ves"]),
                    ("Base Caja", "Total Ingresos Equiv. USD", cb["income_total_equiv_usd"]),
                    ("Base Caja", "Egresos USD", cb["expense_usd"]),
                    ("Base Caja", "Egresos VES", cb["expense_ves"]),
                    ("Base Caja", "Total Egresos Equiv. USD", cb["expense_total_equiv_usd"]),
                    ("Base Caja", "Flujo Neto USD", cb["net_cash_usd"]),
                    ("Base Caja", "Flujo Neto VES", cb["net_cash_ves"]),
                    ("Base Caja", "Flujo Neto Equiv. USD", cb["net_cash_equiv_usd"]),
                    ("Base Devengada", "Facturado en Avisos USD", ab["billed_notices_usd"]),
                    ("Base Devengada", "Cobrado sobre Facturado USD", ab["collected_from_billed_usd"]),
                    ("Base Devengada", "Pendiente sobre Facturado USD", ab["outstanding_from_billed_usd"]),
                    ("Base Devengada", "Tasa de Cobranza (%)", ab["collection_rate_percent"]),
                    ("Base Devengada", "Total Gastos USD", ab["total_expenses_usd"]),
                    ("Base Devengada", "Gastos Pagados USD", ab["paid_expenses_usd"]),
                    ("Base Devengada", "Gastos Por Pagar USD", ab["unpaid_expenses_usd"]),
                    ("Base Devengada", "Resultado Devengado USD", ab["accrued_surplus_usd"]),
                ),
            )
        ]

    if report_type == "expenses_by_category":
        cat_rows = tuple(
            (
                c["category"],
                c["count"],
                c["common_usd"],
                c["exclusive_usd"],
                c["total_usd"],
                c["paid_usd"],
                c["unpaid_usd"],
                c["share_percent"],
            )
            for c in data["categories"]
        )
        sup_rows = tuple((s["supplier_name"], s["count"], s["total_usd"]) for s in data["suppliers"])
        return [
            WorkbookSheet(
                name="Gastos por Categoria",
                columns=(
                    "Categoría",
                    "Cantidad",
                    "Común USD",
                    "Exclusivo USD",
                    "Total USD",
                    "Pagado USD",
                    "Por Pagar USD",
                    "Participación (%)",
                ),
                rows=cat_rows,
            ),
            WorkbookSheet(
                name="Gastos por Proveedor",
                columns=("Proveedor", "Cantidad", "Total USD"),
                rows=sup_rows,
            ),
        ]

    if report_type == "delinquency":
        unit_rows = tuple(
            (
                u["unit_code"],
                u["owner_name"],
                u["outstanding_usd"],
                u["overdue_usd"],
                u["credit_balance_usd"],
                u["overdue_months"],
                u["aging_bucket"],
            )
            for u in data["units"]
        )
        bucket_rows = tuple(
            (label, b["unit_count"], b["outstanding_usd"], b["overdue_usd"])
            for label, b in data["buckets"].items()
        )
        return [
            WorkbookSheet(
                name="Morosidad por Unidad",
                columns=(
                    "Unidad",
                    "Propietario",
                    "Saldo Pendiente USD",
                    "Vencido USD",
                    "Saldo a Favor USD",
                    "Meses Vencidos",
                    "Tramo",
                ),
                rows=unit_rows,
            ),
            WorkbookSheet(
                name="Resumen Tramos",
                columns=("Tramo", "Unidades", "Pendiente USD", "Vencido USD"),
                rows=bucket_rows,
            ),
        ]

    if report_type == "funds_reconciliation":
        f_rows = tuple(
            (
                f["fund_name"],
                f["fund_type"],
                f["accounting_balance_usd"],
                f["available_cash_usd"],
                f["available_cash_ves"],
                f["available_cash_equiv_usd"],
                f["liquidity_variance_usd"],
                f["coverage_percent"],
            )
            for f in data["funds"]
        )
        a_rows = tuple(
            (
                a["account_name"],
                a["account_type"],
                a["currency"],
                a["bank_name"],
                a["fund"],
                a["current_balance"],
                a["equiv_usd"],
            )
            for a in data["treasury_accounts"]
        )
        return [
            WorkbookSheet(
                name="Fondos",
                columns=(
                    "Fondo",
                    "Tipo",
                    "Obligación Contable USD",
                    "Efectivo USD",
                    "Efectivo VES",
                    "Efectivo Equiv. USD",
                    "Variación Liquidez USD",
                    "Cobertura (%)",
                ),
                rows=f_rows,
            ),
            WorkbookSheet(
                name="Cuentas Tesoreria",
                columns=("Cuenta", "Tipo", "Moneda", "Banco", "Fondo", "Saldo Actual", "Equiv. USD"),
                rows=a_rows,
            ),
        ]

    if report_type == "labor_liability":
        s = data["summary"]
        summary_sheet = WorkbookSheet(
            name="Resumen Pasivo Laboral",
            columns=("Concepto", "Valor"),
            rows=(
                ("Trabajadores Activos", data["active_workers_count"]),
                ("Garantía Acumulada USD", s["total_accumulated_guarantee_usd"]),
                ("Retroactividad Comparativa USD", s["total_retroactive_prestaciones_usd"]),
                ("Prestaciones Aplicables USD", s["total_applicable_prestaciones_usd"]),
                ("Intereses Acumulados USD", s["total_accumulated_interest_usd"]),
                ("Provisión Vacaciones/Bono USD", s["total_vacation_provision_usd"]),
                ("Provisión Utilidades USD", s["total_profit_sharing_provision_usd"]),
                ("Anticipos Otorgados USD", s["total_accumulated_advances_usd"]),
                ("Pasivo Laboral Neto USD", s["total_net_liability_usd"]),
                ("Efectivo Fondo Prestaciones USD", s["payroll_fund_cash_usd"]),
                ("Brecha de Fondeo USD", s["funding_shortfall_usd"]),
                ("Cobertura del Fondo (%)", s["coverage_percent"]),
            ),
        )
        sheets = [summary_sheet]
        if data["workers"]:
            w_rows = tuple(
                (
                    w["worker_code"],
                    w["full_name"],
                    w["position"],
                    w["hire_date"],
                    w["completed_years"],
                    w["base_monthly_usd"],
                    w["daily_integral_usd"],
                    w["accumulated_guarantee_usd"],
                    w["retroactive_prestaciones_usd"],
                    w["selected_regime"],
                    w["accumulated_interest_usd"],
                    w["vacation_provision_usd"],
                    w["profit_sharing_provision_usd"],
                    w["accumulated_advances_usd"],
                    w["net_liability_usd"],
                )
                for w in data["workers"]
            )
            sheets.append(
                WorkbookSheet(
                    name="Detalle Trabajadores",
                    columns=(
                        "Código",
                        "Nombre",
                        "Cargo",
                        "Ingreso",
                        "Años",
                        "Salario Base USD",
                        "Salario Integral Diario USD",
                        "Garantía USD",
                        "Retroactividad USD",
                        "Régimen Aplicable",
                        "Intereses USD",
                        "Vacaciones USD",
                        "Utilidades USD",
                        "Anticipos USD",
                        "Pasivo Neto USD",
                    ),
                    rows=w_rows,
                )
            )
        return sheets

    if report_type == "unit_statement":
        l_rows = tuple(
            (
                row["date"],
                row["entry_type"],
                row["reference"],
                row["period_key"],
                row["description"],
                row["debit_usd"],
                row["credit_usd"],
                row["running_balance_usd"],
            )
            for row in data["ledger"]
        )
        return [
            WorkbookSheet(
                name=f"EdoCuenta_{data['unit_code']}",
                columns=(
                    "Fecha",
                    "Tipo",
                    "Referencia",
                    "Período",
                    "Descripción",
                    "Cargo USD",
                    "Abono USD",
                    "Saldo Acumulado USD",
                ),
                rows=l_rows,
            )
        ]

    if report_type == "assembly":
        ex = data["executive_summary"]
        sheets = [
            WorkbookSheet(
                name="Resumen Asamblea",
                columns=("Indicador", "Valor"),
                rows=(
                    ("Condominio", data["condominium_name"]),
                    ("Fecha de Corte", data["as_of_date"]),
                    ("Total Unidades Activas", ex["total_units"]),
                    ("Unidades Morosas", ex["delinquent_units"]),
                    ("Cuentas por Cobrar USD", ex["accounts_receivable_usd"]),
                    ("Saldo Vencido USD", ex["overdue_receivable_usd"]),
                    ("Saldos a Favor Unidades USD", ex["unit_credit_balances_usd"]),
                    ("Ingresos Caja Equiv. USD", ex["cash_income_equiv_usd"]),
                    ("Egresos Caja Equiv. USD", ex["cash_expense_equiv_usd"]),
                    ("Flujo Neto Caja Equiv. USD", ex["net_cash_flow_equiv_usd"]),
                    ("Tesorería Total Equiv. USD", ex["total_treasury_equiv_usd"]),
                    ("Obligación Fondos USD", ex["total_funds_accounting_usd"]),
                    ("Pasivo Laboral Neto USD", ex["total_labor_liability_usd"]),
                    ("Cobertura Pasivo Laboral (%)", ex["labor_liability_coverage_percent"]),
                ),
            )
        ]
        sheets.extend(report_to_workbook_sheets("delinquency", data["delinquency"]))
        sheets.extend(report_to_workbook_sheets("income_vs_expense", data["income_vs_expense"]))
        sheets.extend(report_to_workbook_sheets("expenses_by_category", data["expenses_by_category"]))
        sheets.extend(report_to_workbook_sheets("funds_reconciliation", data["funds_reconciliation"]))
        sheets.extend(report_to_workbook_sheets("labor_liability", data["labor_liability"]))
        return sheets

    raise ValueError(f"Tipo de reporte no soportado para exportación: {report_type}")


def accounting_report_to_workbook_sheets(report_type: str, data: dict[str, Any]) -> list[WorkbookSheet]:
    """Convierte reportes contables ERPNext GL en WorkbookSheet para exportación CSV/XLSX."""
    if report_type == "trial_balance":
        tb = data.get("trial_balance") or data
        rows = [
            (
                r.get("account_number") or "",
                r.get("account_name") or r.get("account") or "",
                r.get("account_currency") or "USD",
                r.get("opening_debit_usd", 0),
                r.get("opening_credit_usd", 0),
                r.get("period_debit_usd", 0),
                r.get("period_credit_usd", 0),
                r.get("closing_debit_usd", 0),
                r.get("closing_credit_usd", 0),
                r.get("balance_account_currency", 0) if r.get("account_currency") == "VES" else "",
            )
            for r in (tb.get("rows") or [])
        ]
        tots = tb.get("totals") or {}
        rows.append(
            (
                "",
                "TOTALES",
                "USD",
                tots.get("opening_debit_usd", 0),
                tots.get("opening_credit_usd", 0),
                tots.get("period_debit_usd", 0),
                tots.get("period_credit_usd", 0),
                tots.get("closing_debit_usd", 0),
                tots.get("closing_credit_usd", 0),
                "",
            )
        )
        return [
            WorkbookSheet(
                name="Balance Comprobacion",
                columns=(
                    "Código",
                    "Cuenta",
                    "Moneda",
                    "Apertura Debe USD",
                    "Apertura Haber USD",
                    "Período Debe USD",
                    "Período Haber USD",
                    "Saldo Deudor USD",
                    "Saldo Acreedor USD",
                    "Saldo Nativo VES",
                ),
                rows=tuple(rows),
            )
        ]

    if report_type == "balance_sheet":
        bs = data.get("balance_sheet") or data
        tots = bs.get("totals") or {}
        rows: list[tuple[Any, ...]] = []
        for a in bs.get("assets") or []:
            rows.append(
                (
                    "Activo",
                    a.get("account_number") or "",
                    a.get("account_name") or a.get("account") or "",
                    a.get("account_currency") or "USD",
                    a.get("balance_usd", 0),
                    a.get("balance_account_currency", 0) if a.get("account_currency") == "VES" else "",
                )
            )
        rows.append(("Activo", "", "TOTAL ACTIVO", "USD", tots.get("assets_usd", 0), ""))
        for l in bs.get("liabilities") or []:
            rows.append(
                (
                    "Pasivo",
                    l.get("account_number") or "",
                    l.get("account_name") or l.get("account") or "",
                    l.get("account_currency") or "USD",
                    l.get("balance_usd", 0),
                    "",
                )
            )
        rows.append(("Pasivo", "", "TOTAL PASIVO", "USD", tots.get("liabilities_usd", 0), ""))
        for eq in bs.get("equity") or []:
            rows.append(
                (
                    "Patrimonio y Fondos",
                    eq.get("account_number") or "",
                    eq.get("account_name") or eq.get("account") or "",
                    eq.get("account_currency") or "USD",
                    eq.get("balance_usd", 0),
                    "",
                )
            )
        rows.append(("Patrimonio y Fondos", "", "Resultado Acumulado del Ejercicio", "USD", bs.get("current_result_usd", 0), ""))
        rows.append(("Patrimonio y Fondos", "", "TOTAL PASIVO + PATRIMONIO", "USD", tots.get("liabilities_and_equity_usd", 0), ""))
        return [
            WorkbookSheet(
                name="Balance General",
                columns=("Sección", "Código", "Cuenta", "Moneda", "Saldo USD", "Saldo Nativo VES"),
                rows=tuple(rows),
            )
        ]

    if report_type == "income_statement":
        inc = data.get("income_statement") or data
        tots = inc.get("totals") or {}
        rows = []
        for i in inc.get("income") or []:
            rows.append(("Ingreso", i.get("account_number") or "", i.get("account_name") or i.get("account") or "", i.get("amount_usd", 0)))
        rows.append(("Ingreso", "", "TOTAL INGRESOS", tots.get("income_usd", 0)))
        for ex in inc.get("expenses") or []:
            rows.append(("Gasto", ex.get("account_number") or "", ex.get("account_name") or ex.get("account") or "", ex.get("amount_usd", 0)))
        rows.append(("Gasto", "", "TOTAL GASTOS", tots.get("expenses_usd", 0)))
        rows.append(("Resultado", "", "RESULTADO NETO DEL PERÍODO", tots.get("net_result_usd", 0)))
        return [
            WorkbookSheet(
                name="Estado Resultados",
                columns=("Tipo", "Código", "Cuenta", "Monto USD"),
                rows=tuple(rows),
            )
        ]

    if report_type == "financial_statements":
        sheets: list[WorkbookSheet] = []
        sheets.extend(accounting_report_to_workbook_sheets("trial_balance", data))
        sheets.extend(accounting_report_to_workbook_sheets("balance_sheet", data))
        sheets.extend(accounting_report_to_workbook_sheets("income_statement", data))
        return sheets

    if report_type == "journal_entries":
        items = data.get("items") or []
        rows = tuple(
            (
                je.get("name") or "",
                je.get("posting_date") or "",
                je.get("voucher_type") or "",
                je.get("source_doctype") or "Manual",
                je.get("source_name") or "",
                je.get("cheque_no") or "",
                je.get("user_remark") or "",
                je.get("total_debit", 0),
                je.get("total_credit", 0),
                "Contabilizado" if je.get("docstatus") == 1 else ("Revertido" if je.get("docstatus") == 2 else "Borrador"),
            )
            for je in items
        )
        return [
            WorkbookSheet(
                name="Libro Diario",
                columns=(
                    "Asiento",
                    "Fecha",
                    "Tipo Comprobante",
                    "Módulo Origen",
                    "Documento Origen",
                    "Referencia",
                    "Concepto",
                    "Total Debe USD",
                    "Total Haber USD",
                    "Estado",
                ),
                rows=rows,
            )
        ]

    if report_type == "account_ledger":
        acc_cur = data.get("account_currency") or "USD"
        rows = [
            (
                data.get("from_date") or "",
                "SALDO INICIAL",
                "",
                "Saldo de apertura al inicio del período",
                0,
                0,
                data.get("opening_balance_usd", 0),
                data.get("opening_balance_account_currency", 0) if acc_cur == "VES" else "",
            )
        ]
        for r in data.get("rows") or []:
            rows.append(
                (
                    r.get("posting_date") or "",
                    r.get("voucher_no") or "",
                    r.get("voucher_type") or "",
                    r.get("remarks") or "",
                    r.get("debit_usd", 0),
                    r.get("credit_usd", 0),
                    r.get("running_balance_usd", 0),
                    r.get("running_balance_account_currency", 0) if acc_cur == "VES" else "",
                )
            )
        rows.append(
            (
                data.get("to_date") or "",
                "TOTALES / CIERRE",
                "",
                "Totales del período y saldo final",
                data.get("total_debit_usd", 0),
                data.get("total_credit_usd", 0),
                data.get("closing_balance_usd", 0),
                data.get("closing_balance_account_currency", 0) if acc_cur == "VES" else "",
            )
        )
        return [
            WorkbookSheet(
                name=f"Mayor_{data.get('account_number') or 'Cuenta'}",
                columns=(
                    "Fecha",
                    "Asiento",
                    "Tipo",
                    "Concepto",
                    "Debe USD",
                    "Haber USD",
                    "Saldo Corrido USD",
                    "Saldo Corrido VES",
                ),
                rows=tuple(rows),
            )
        ]

    raise ValueError(f"Reporte contable no soportado para exportación: {report_type}")
