"""Generación determinista y almacenamiento permanente en MinIO de PDFs de avisos de cobro.

No envía correos electrónicos: solo genera/persiste el PDF inmutable del aviso en MinIO
(`sites/{site}/notices/{YYYY-MM}/{notice_id}.pdf`) y lo expone para descarga.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
import html
from typing import Any

from condominium_management.services.attachments import (
    build_notice_pdf_object_key,
    validate_tenant_object_key,
)
from condominium_management.services.money import quantize_money, quantize_rate, to_decimal
from condominium_management.services.storage import MinioConfig, MinioStorageService


@dataclass(frozen=True)
class NoticeExpenseLine:
    category: str
    description: str
    expense_type: str
    original_currency: str
    original_amount: Decimal
    amount_usd: Decimal
    allocation_label: str = ""
    installment_label: str = ""


@dataclass(frozen=True)
class NoticeFundExpenseLine:
    fund_name: str
    supplier_name: str
    description: str
    amount_usd: Decimal


@dataclass(frozen=True)
class NoticeBankAccount:
    account_name: str
    account_type: str
    currency: str
    bank_name: str
    account_number: str
    holder_name: str
    bank_code: str = ""
    holder_document: str = ""
    pago_movil_phone: str = ""
    payment_instructions: str = ""


@dataclass(frozen=True)
class NoticePdfContext:
    notice_id: str
    period_key: str
    status: str
    condominium_name: str
    condominium_rif: str
    condominium_address: str
    unit_code: str
    owner_name: str
    issue_date: str
    due_date: str
    aliquot_percent: Decimal
    exchange_rate_usd_ves: Decimal
    common_expenses_total_usd: Decimal
    reserve_fund_percent: Decimal
    reserve_contribution_total_usd: Decimal
    exclusive_expenses_total_usd: Decimal
    common_share_usd: Decimal
    reserve_share_usd: Decimal
    exclusive_charges_usd: Decimal
    rounding_adjustment_usd: Decimal
    total_usd: Decimal
    total_ves: Decimal
    outstanding_usd: Decimal
    is_opening_balance: bool = False
    expenses: list[NoticeExpenseLine] = field(default_factory=list)
    fund_executed_expenses: list[NoticeFundExpenseLine] = field(default_factory=list)
    payment_accounts: list[NoticeBankAccount] = field(default_factory=list)


def _fmt_money(value: Decimal | float | str, currency: str = "USD") -> str:
    q = quantize_money(to_decimal(value))
    formatted = f"{q:,.2f}"
    return f"Bs. {formatted}" if currency == "VES" else f"US$ {formatted}"


def _fmt_rate(value: Decimal | float | str) -> str:
    q = quantize_rate(to_decimal(value))
    return f"{q:,.4f}"


def _esc(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def build_notice_pdf_html(ctx: NoticePdfContext) -> str:
    """Construye HTML autocontenido (sin recursos externos) listo para renderizar a PDF."""
    expense_rows_html = ""
    if ctx.expenses:
        rows: list[str] = []
        for exp in ctx.expenses:
            if exp.expense_type == "Común":
                badge_bg, badge_fg = "#E8F1F5", "#1F4E5F"
            elif exp.expense_type == "Extraordinario":
                badge_bg, badge_fg = "#F3E8FA", "#6B2D8B"
            else:
                badge_bg, badge_fg = "#FDF2E2", "#8A5300"

            extra_badges: list[str] = []
            if exp.allocation_label:
                extra_badges.append(
                    f'<span class="badge" style="background:#EEF4F7;color:#355666;margin-left:3px;">{_esc(exp.allocation_label)}</span>'
                )
            if exp.installment_label:
                extra_badges.append(
                    f'<span class="badge" style="background:#E6F4EA;color:#1E6A3A;margin-left:3px;">{_esc(exp.installment_label)}</span>'
                )

            rows.append(
                f"""
                <tr>
                  <td>{_esc(exp.category or 'General')}</td>
                  <td>{_esc(exp.description)}</td>
                  <td><span class="badge" style="background:{badge_bg};color:{badge_fg};">{_esc(exp.expense_type)}</span>{"".join(extra_badges)}</td>
                  <td class="num">{_esc(_fmt_money(exp.original_amount, exp.original_currency))}</td>
                  <td class="num strong">{_esc(_fmt_money(exp.amount_usd, 'USD'))}</td>
                </tr>
                """
            )
        expense_rows_html = "\n".join(rows)
    else:
        empty_label = (
            "Aviso correspondiente a saldo inicial de corte migrado."
            if ctx.is_opening_balance
            else "Sin detalle de gastos individuales adjunto."
        )
        expense_rows_html = f'<tr><td colspan="5" class="muted">{_esc(empty_label)}</td></tr>'

    fund_expenses_html = ""
    if ctx.fund_executed_expenses:
        f_rows: list[str] = []
        for fexp in ctx.fund_executed_expenses:
            f_rows.append(
                f"""
                <tr>
                  <td><span class="badge" style="background:#E8F1F5;color:#1F4E5F;">{_esc(fexp.fund_name or 'Fondo')}</span></td>
                  <td>{_esc(fexp.supplier_name or '—')}</td>
                  <td>{_esc(fexp.description)}</td>
                  <td class="num">{_esc(_fmt_money(fexp.amount_usd, 'USD'))}</td>
                  <td class="num strong">US$ 0.00</td>
                </tr>
                """
            )
        fund_expenses_html = f"""
        <div class="section">
          <div class="section-title">Gastos Ejecutados con Cargo a Fondos (Informativo — US$ 0.00 en este recibo)</div>
          <table>
            <thead>
              <tr>
                <th>Fondo</th>
                <th>Proveedor</th>
                <th>Descripción</th>
                <th class="num">Monto Ejecutado</th>
                <th class="num">Cargo en Recibo</th>
              </tr>
            </thead>
            <tbody>
              {"".join(f_rows)}
            </tbody>
          </table>
        </div>
        """

    accounts_html = ""
    if ctx.payment_accounts:
        acc_rows: list[str] = []
        for acc in ctx.payment_accounts:
            bank_label = (
                f"{acc.bank_code} · {acc.bank_name}"
                if acc.bank_code and acc.bank_name
                else (acc.bank_name or acc.bank_code or acc.account_type)
            )
            details_parts: list[str] = []
            if acc.account_number:
                details_parts.append(f'<div class="mono">{_esc(acc.account_number)}</div>')
            if acc.pago_movil_phone:
                details_parts.append(f'<div>Pago Móvil: <span class="mono">{_esc(acc.pago_movil_phone)}</span></div>')
            if acc.payment_instructions:
                details_parts.append(f'<div style="color:#526670;font-size:9px;">{_esc(acc.payment_instructions)}</div>')
            holder_parts: list[str] = []
            if acc.holder_name:
                holder_parts.append(_esc(acc.holder_name))
            if acc.holder_document:
                holder_parts.append(f'<span class="mono">{_esc(acc.holder_document)}</span>')
            acc_rows.append(
                f"""
                <tr>
                  <td class="strong">{_esc(acc.account_name)}</td>
                  <td>{_esc(bank_label)}</td>
                  <td>{_esc(acc.currency)}</td>
                  <td>{"".join(details_parts) or "—"}</td>
                  <td>{"<br/>".join(holder_parts) or "—"}</td>
                </tr>
                """
            )
        accounts_html = f"""
        <div class="section">
          <div class="section-title">Cuentas Autorizadas para el Pago</div>
          <table>
            <thead>
              <tr>
                <th>Cuenta</th>
                <th>Banco / Plataforma</th>
                <th>Moneda</th>
                <th>Cuenta / Pago Móvil / Identificador</th>
                <th>Titular / RIF</th>
              </tr>
            </thead>
            <tbody>
              {"".join(acc_rows)}
            </tbody>
          </table>
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <title>Aviso de Cobro {_esc(ctx.period_key)} - {_esc(ctx.unit_code)}</title>
  <style>
    @page {{ size: letter; margin: 12mm; }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
      color: #182A33;
      font-size: 11px;
      line-height: 1.4;
      margin: 0;
      padding: 0;
    }}
    .header {{
      border-bottom: 3px solid #1F4E5F;
      padding-bottom: 10px;
      margin-bottom: 14px;
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
    }}
    .brand-title {{ font-size: 18px; font-weight: 700; color: #1F4E5F; margin: 0 0 2px 0; }}
    .brand-sub {{ color: #526670; font-size: 10px; margin: 0; }}
    .doc-box {{ text-align: right; }}
    .doc-title {{ font-size: 14px; font-weight: 700; color: #1F4E5F; margin: 0; text-transform: uppercase; }}
    .doc-meta {{ font-size: 10px; color: #526670; margin-top: 2px; }}
    .grid {{
      display: table;
      width: 100%;
      border-collapse: separate;
      border-spacing: 8px 0;
      margin: 0 -8px 14px -8px;
    }}
    .grid-col {{
      display: table-cell;
      width: 50%;
      background: #F5F7F8;
      border: 1px solid #DCE5EA;
      border-radius: 6px;
      padding: 10px 12px;
      vertical-align: top;
    }}
    .kv-label {{ font-size: 9px; text-transform: uppercase; color: #526670; letter-spacing: 0.4px; }}
    .kv-val {{ font-size: 12px; font-weight: 700; color: #182A33; margin-bottom: 6px; }}
    .section {{ margin-bottom: 14px; }}
    .section-title {{
      font-size: 11px;
      font-weight: 700;
      color: #1F4E5F;
      text-transform: uppercase;
      letter-spacing: 0.5px;
      border-bottom: 1px solid #DCE5EA;
      padding-bottom: 4px;
      margin-bottom: 8px;
    }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ border-bottom: 1px solid #E6EEF2; padding: 5px 6px; text-align: left; vertical-align: top; }}
    th {{ background: #EEF4F7; color: #1F4E5F; font-size: 10px; font-weight: 700; }}
    .num {{ text-align: right; white-space: nowrap; }}
    .strong {{ font-weight: 700; }}
    .mono {{ font-family: "Courier New", monospace; font-size: 10px; }}
    .muted {{ color: #647781; font-style: italic; text-align: center; padding: 10px; }}
    .badge {{
      display: inline-block;
      padding: 1px 6px;
      border-radius: 10px;
      font-size: 9px;
      font-weight: 600;
    }}
    .summary-box {{
      background: #F5F7F8;
      border: 1px solid #C8D9E1;
      border-radius: 6px;
      padding: 10px 12px;
    }}
    .total-row td {{
      border-top: 2px solid #1F4E5F;
      border-bottom: none;
      font-size: 13px;
      font-weight: 700;
      color: #1F4E5F;
      padding-top: 8px;
    }}
    .footer {{
      margin-top: 16px;
      padding-top: 8px;
      border-top: 1px solid #DCE5EA;
      font-size: 9px;
      color: #647781;
      text-align: center;
    }}
  </style>
</head>
<body>
  <div class="header">
    <div>
      <div class="brand-title">{_esc(ctx.condominium_name)}</div>
      <div class="brand-sub">RIF: {_esc(ctx.condominium_rif)}</div>
      {f'<div class="brand-sub">{_esc(ctx.condominium_address)}</div>' if ctx.condominium_address else ''}
    </div>
    <div class="doc-box">
      <div class="doc-title">Aviso de Cobro</div>
      <div class="doc-meta">Período: <strong>{_esc(ctx.period_key)}</strong></div>
      <div class="doc-meta">Referencia: <span class="mono">{_esc(ctx.notice_id)}</span></div>
      <div class="doc-meta">Estado: <strong>{_esc(ctx.status)}</strong></div>
    </div>
  </div>

  <div class="grid">
    <div class="grid-col">
      <div class="kv-label">Unidad</div>
      <div class="kv-val">{_esc(ctx.unit_code)} &nbsp;·&nbsp; Alícuota: {_esc(f"{ctx.aliquot_percent:.4f}")}%</div>
      <div class="kv-label">Propietario al emitir</div>
      <div class="kv-val" style="margin-bottom:0;">{_esc(ctx.owner_name or 'Propietario registrado')}</div>
    </div>
    <div class="grid-col">
      <div class="kv-label">Emisión / Vencimiento</div>
      <div class="kv-val">{_esc(ctx.issue_date)} &nbsp;→&nbsp; {_esc(ctx.due_date)}</div>
      <div class="kv-label">Tasa de Cambio Referencial (BCV)</div>
      <div class="kv-val" style="margin-bottom:0;">1 USD = Bs. {_esc(_fmt_rate(ctx.exchange_rate_usd_ves))}</div>
    </div>
  </div>

  <div class="section">
    <div class="section-title">Desglose de Gastos del Período ({_esc(ctx.period_key)})</div>
    <table>
      <thead>
        <tr>
          <th>Categoría</th>
          <th>Descripción</th>
          <th>Tipo</th>
          <th class="num">Monto Original</th>
          <th class="num">Equivalente USD</th>
        </tr>
      </thead>
      <tbody>
        {expense_rows_html}
      </tbody>
    </table>
    <div style="margin-top:6px;font-size:10px;color:#526670;">
      Total Gastos Comunes del Condominio: <strong>{_esc(_fmt_money(ctx.common_expenses_total_usd))}</strong>
      &nbsp;|&nbsp; Fondo de Reserva ({_esc(f"{ctx.reserve_fund_percent:.2f}")}%): <strong>{_esc(_fmt_money(ctx.reserve_contribution_total_usd))}</strong>
      &nbsp;|&nbsp; Gastos Exclusivos: <strong>{_esc(_fmt_money(ctx.exclusive_expenses_total_usd))}</strong>
    </div>
  </div>

  {fund_expenses_html}

  <div class="section summary-box">
    <div class="section-title" style="margin-top:0;">Cuota Correspondiente a la Unidad {_esc(ctx.unit_code)}</div>
    <table>
      <tbody>
        <tr>
          <td>Cuota de Gastos Comunes (Alícuota {_esc(f"{ctx.aliquot_percent:.4f}")}%)</td>
          <td class="num strong">{_esc(_fmt_money(ctx.common_share_usd))}</td>
        </tr>
        <tr>
          <td>Aporte al Fondo de Reserva ({_esc(f"{ctx.reserve_fund_percent:.2f}")}%)</td>
          <td class="num strong">{_esc(_fmt_money(ctx.reserve_share_usd))}</td>
        </tr>
        <tr>
          <td>Cargos Exclusivos de la Unidad</td>
          <td class="num strong">{_esc(_fmt_money(ctx.exclusive_charges_usd))}</td>
        </tr>
        <tr>
          <td>Ajuste de Redondeo al Centavo (Hamilton)</td>
          <td class="num">{_esc(_fmt_money(ctx.rounding_adjustment_usd))}</td>
        </tr>
        <tr class="total-row">
          <td>TOTAL AVISO DE COBRO (USD)</td>
          <td class="num">{_esc(_fmt_money(ctx.total_usd, 'USD'))}</td>
        </tr>
        <tr>
          <td class="strong" style="color:#4A90B8;">EQUIVALENTE EN BOLÍVARES (Tasa Bs. {_esc(_fmt_rate(ctx.exchange_rate_usd_ves))})</td>
          <td class="num strong" style="color:#4A90B8;">{_esc(_fmt_money(ctx.total_ves, 'VES'))}</td>
        </tr>
        <tr>
          <td class="strong">Saldo Pendiente Actual del Aviso (USD)</td>
          <td class="num strong">{_esc(_fmt_money(ctx.outstanding_usd, 'USD'))}</td>
        </tr>
      </tbody>
    </table>
  </div>

  {accounts_html}

  <div class="footer">
    Documento emitido por ÁvilaSuite · Aviso de cobro inmutable correspondiente al cierre {_esc(ctx.period_key)}.
    Recuerda reportar tu pago o abono y subir tu comprobante en el Portal de Propietarios.
  </div>
</body>
</html>
"""


def _storage_from_site_settings() -> MinioStorageService:
    import frappe

    overrides: dict[str, str | None] = {}
    try:
        settings = frappe.get_single("Condominium Settings")
        if settings.minio_endpoint:
            overrides["endpoint_url"] = settings.minio_endpoint
        if settings.minio_files_bucket:
            overrides["files_bucket"] = settings.minio_files_bucket
        if settings.minio_backups_bucket:
            overrides["backups_bucket"] = settings.minio_backups_bucket
    except Exception:
        pass
    return MinioStorageService(config=MinioConfig.from_env(overrides))


def _load_notice_pdf_context(notice_name: str) -> NoticePdfContext:
    import frappe

    notice = frappe.get_doc("Condominium Notice", notice_name)
    settings = frappe.get_single("Condominium Settings")

    unit_meta = (
        frappe.db.get_value("Condominium Unit", notice.unit, ["unit_code", "tower_block"], as_dict=True)
        or {}
    )
    unit_code = unit_meta.get("unit_code") or notice.unit_code_snapshot or notice.unit
    unit_tower_norm = str(unit_meta.get("tower_block") or "").strip().lower()

    expenses: list[NoticeExpenseLine] = []
    fund_executed_expenses: list[NoticeFundExpenseLine] = []
    common_total = to_decimal(0)
    reserve_pct = to_decimal(settings.reserve_fund_percent or 0)
    reserve_total = to_decimal(0)
    exclusive_total = to_decimal(0)

    if notice.settlement and frappe.db.exists("Monthly Settlement", notice.settlement):
        settlement = frappe.get_doc("Monthly Settlement", notice.settlement)
        common_total = to_decimal(settlement.common_expenses_usd or 0)
        reserve_pct = to_decimal(settlement.reserve_fund_percent or 0)
        reserve_total = to_decimal(settlement.reserve_contribution_usd or 0)
        exclusive_total = to_decimal(settlement.exclusive_expenses_usd or 0)
        for row in settlement.expenses or []:
            basis = str(getattr(row, "allocation_basis", None) or "Alícuota").strip()
            target_tower = str(getattr(row, "target_tower", None) or "").strip()
            inst_label = str(getattr(row, "installment_label", None) or "").strip()

            applies_to_unit = False
            if row.expense_type == "Exclusivo":
                applies_to_unit = row.target_unit == notice.unit
            elif basis.startswith("Por Torre"):
                applies_to_unit = bool(target_tower) and target_tower.lower() == unit_tower_norm
            else:
                applies_to_unit = True

            if applies_to_unit:
                alloc_label = ""
                if row.expense_type != "Exclusivo":
                    if basis == "Partes Iguales":
                        alloc_label = "Partes iguales"
                    elif basis == "Por Torre (Alícuota)":
                        alloc_label = f"Torre {target_tower} · Alícuota"
                    elif basis == "Por Torre (Partes Iguales)":
                        alloc_label = f"Torre {target_tower} · Iguales"

                expenses.append(
                    NoticeExpenseLine(
                        category=str(row.category or "General"),
                        description=str(row.description or ""),
                        expense_type=str(row.expense_type or "Común"),
                        original_currency=str(row.original_currency or "USD"),
                        original_amount=to_decimal(row.original_amount or 0),
                        amount_usd=to_decimal(row.amount_usd or 0),
                        allocation_label=alloc_label,
                        installment_label=inst_label,
                    )
                )

    if notice.period_key and not int(notice.is_opening_balance or 0):
        fund_rows = frappe.get_all(
            "Condominium Expense",
            filters={
                "period_key": notice.period_key,
                "docstatus": 1,
                "charge_to_fund": 1,
                "exclude_from_settlement": 1,
            },
            fields=["fund", "supplier_name", "description", "amount_usd"],
            order_by="expense_date asc, name asc",
            ignore_permissions=True,
        )
        if fund_rows:
            fund_ids = sorted({str(r["fund"]) for r in fund_rows if r.get("fund")})
            fund_names = {
                f["name"]: f["fund_name"]
                for f in frappe.get_all(
                    "Condominium Fund",
                    filters={"name": ["in", fund_ids]},
                    fields=["name", "fund_name"],
                    ignore_permissions=True,
                )
            } if fund_ids else {}
            for fr in fund_rows:
                fund_executed_expenses.append(
                    NoticeFundExpenseLine(
                        fund_name=str(fund_names.get(fr.get("fund"), "") or "Fondo"),
                        supplier_name=str(fr.get("supplier_name") or ""),
                        description=str(fr.get("description") or ""),
                        amount_usd=to_decimal(fr.get("amount_usd") or 0),
                    )
                )

    account_rows = frappe.get_all(
        "Treasury Account",
        filters={"status": "Activa", "accepts_owner_payments": 1},
        fields=[
            "account_name",
            "account_type",
            "currency",
            "bank_name",
            "bank_code",
            "account_number",
            "holder_name",
            "holder_document",
            "pago_movil_phone",
            "payment_instructions",
        ],
        order_by="currency asc, account_name asc",
        ignore_permissions=True,
    )
    payment_accounts = [
        NoticeBankAccount(
            account_name=str(a.get("account_name") or ""),
            account_type=str(a.get("account_type") or ""),
            currency=str(a.get("currency") or "USD"),
            bank_name=str(a.get("bank_name") or ""),
            account_number=str(a.get("account_number") or ""),
            holder_name=str(a.get("holder_name") or ""),
            bank_code=str(a.get("bank_code") or ""),
            holder_document=str(a.get("holder_document") or ""),
            pago_movil_phone=str(a.get("pago_movil_phone") or ""),
            payment_instructions=str(a.get("payment_instructions") or ""),
        )
        for a in account_rows
    ]

    return NoticePdfContext(
        notice_id=notice.name,
        period_key=str(notice.period_key or ""),
        status=str(notice.status or "Emitido"),
        condominium_name=str(settings.condominium_name or "Condominio"),
        condominium_rif=str(settings.rif or ""),
        condominium_address=str(settings.address or ""),
        unit_code=str(unit_code),
        owner_name=str(notice.owner_snapshot or ""),
        issue_date=str(notice.issue_date or ""),
        due_date=str(notice.due_date or ""),
        aliquot_percent=to_decimal(notice.aliquot_percent or 0),
        exchange_rate_usd_ves=to_decimal(notice.exchange_rate_usd_ves or 0),
        common_expenses_total_usd=common_total,
        reserve_fund_percent=reserve_pct,
        reserve_contribution_total_usd=reserve_total,
        exclusive_expenses_total_usd=exclusive_total,
        common_share_usd=to_decimal(notice.common_share_usd or 0),
        reserve_share_usd=to_decimal(notice.reserve_share_usd or 0),
        exclusive_charges_usd=to_decimal(notice.exclusive_charges_usd or 0),
        rounding_adjustment_usd=to_decimal(notice.rounding_adjustment_usd or 0),
        total_usd=to_decimal(notice.total_usd or 0),
        total_ves=to_decimal(notice.total_ves or 0),
        outstanding_usd=to_decimal(notice.outstanding_usd or 0),
        is_opening_balance=bool(int(notice.is_opening_balance or 0)),
        expenses=expenses,
        fund_executed_expenses=fund_executed_expenses,
        payment_accounts=payment_accounts,
    )


def render_html_to_pdf_bytes(html_content: str) -> bytes:
    """Renderiza HTML a bytes PDF usando el motor nativo de Frappe v16."""
    from frappe.utils.pdf import get_pdf

    pdf_bytes = get_pdf(
        html_content,
        options={
            "page-size": "Letter",
            "margin-top": "12mm",
            "margin-right": "12mm",
            "margin-bottom": "12mm",
            "margin-left": "12mm",
            "encoding": "UTF-8",
        },
    )
    if not isinstance(pdf_bytes, (bytes, bytearray)) or not bytes(pdf_bytes).startswith(b"%PDF-"):
        raise RuntimeError("El motor PDF de Frappe no devolvió un archivo PDF válido.")
    return bytes(pdf_bytes)


def ensure_notice_pdf(notice_name: str, *, force_regenerate: bool = False) -> tuple[str, bytes]:
    """Obtiene el PDF inmutable del aviso desde MinIO o lo genera y persiste al vuelo."""
    import frappe

    notice = frappe.db.get_value(
        "Condominium Notice",
        notice_name,
        ["name", "period_key", "pdf_s3_key", "docstatus"],
        as_dict=True,
    )
    if not notice or int(notice["docstatus"]) != 1:
        frappe.throw(f"El aviso de cobro '{notice_name}' no existe o no está emitido.", frappe.DoesNotExistError)

    storage = _storage_from_site_settings()
    existing_key = str(notice.get("pdf_s3_key") or "").strip()

    if existing_key and not force_regenerate:
        try:
            validated_key = validate_tenant_object_key(frappe.local.site, existing_key)
            payload, _ = storage.get_object_bytes(validated_key, bucket_kind="files")
            if payload.startswith(b"%PDF-"):
                return validated_key, payload
        except FileNotFoundError:
            pass

    ctx = _load_notice_pdf_context(notice_name)
    html_content = build_notice_pdf_html(ctx)
    pdf_bytes = render_html_to_pdf_bytes(html_content)

    object_key = build_notice_pdf_object_key(frappe.local.site, ctx.period_key, notice_name)
    storage.upload_bytes(
        object_key=object_key,
        payload=pdf_bytes,
        content_type="application/pdf",
        bucket_kind="files",
    )
    frappe.db.set_value("Condominium Notice", notice_name, "pdf_s3_key", object_key, update_modified=False)
    frappe.db.commit()
    return object_key, pdf_bytes


def generate_settlement_notice_pdfs(settlement_name: str, force_regenerate: bool = False) -> dict[str, Any]:
    """Job en segundo plano para generar los PDFs inmutables de todos los avisos de un cierre."""
    import frappe

    notices = frappe.get_all(
        "Condominium Notice",
        filters={"settlement": settlement_name, "docstatus": 1},
        pluck="name",
        order_by="unit_code_snapshot asc",
        ignore_permissions=True,
    )
    generated: list[str] = []
    failed: list[dict[str, str]] = []
    for notice_name in notices:
        try:
            ensure_notice_pdf(notice_name, force_regenerate=force_regenerate)
            generated.append(notice_name)
        except Exception as exc:
            frappe.log_error(
                title=f"Error generando PDF del aviso {notice_name}",
                message=frappe.get_traceback(),
            )
            failed.append({"notice": notice_name, "error": str(exc)})

    return {
        "settlement": settlement_name,
        "total": len(notices),
        "generated_count": len(generated),
        "failed_count": len(failed),
        "failed": failed,
    }
