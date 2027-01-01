"""Generación de PDFs legales LOTTT (Recibo de Pago Art. 106 y Planilla/Finiquito de Liquidación).

HTML autocontenido sin recursos externos renderizado on-demand con el motor PDF de Frappe.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
import html
from typing import Any

from condominium_management.services.money import quantize_money, quantize_rate, to_decimal, usd_to_ves
from condominium_management.services.notice_pdf import render_html_to_pdf_bytes


def _fmt_money(value: Decimal | float | str, currency: str = "USD") -> str:
    q = quantize_money(to_decimal(value or 0))
    formatted = f"{q:,.2f}"
    return f"Bs. {formatted}" if currency == "VES" else f"US$ {formatted}"


def _fmt_rate(value: Decimal | float | str) -> str:
    q = quantize_rate(to_decimal(value or 0))
    return f"{q:,.4f}"


def _esc(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


@dataclass(frozen=True)
class PayrollSlipPdfItem:
    concept_code: str
    concept_name: str
    concept_type: str  # Asignación | Deducción | Aporte Patronal
    amount_usd: Decimal
    amount_ves: Decimal


@dataclass(frozen=True)
class PayrollSlipPdfContext:
    slip_name: str
    payroll_run: str
    period_key: str
    pay_frequency: str
    start_date: str
    end_date: str
    payment_date: str
    condominium_name: str
    condominium_rif: str
    condominium_address: str
    worker_code: str
    worker_name: str
    worker_cedula: str
    worker_position: str
    hire_date: str
    exchange_rate_usd_ves: Decimal
    daily_base_salary_usd: Decimal
    daily_integral_salary_usd: Decimal
    gross_earnings_usd: Decimal
    total_deductions_usd: Decimal
    net_pay_usd: Decimal
    net_pay_ves: Decimal
    items: list[PayrollSlipPdfItem] = field(default_factory=list)


@dataclass(frozen=True)
class LaborSettlementPdfContext:
    movement_name: str
    condominium_name: str
    condominium_rif: str
    condominium_address: str
    worker_code: str
    worker_name: str
    worker_cedula: str
    worker_position: str
    hire_date: str
    termination_date: str
    termination_reason: str
    service_duration_label: str
    exchange_rate_usd_ves: Decimal
    daily_integral_salary_usd: Decimal
    selected_regime: str
    accumulated_guarantee_usd: Decimal
    retroactive_prestaciones_usd: Decimal
    applicable_prestaciones_usd: Decimal
    indemnification_usd: Decimal
    accumulated_interest_usd: Decimal
    fractional_vacation_usd: Decimal
    fractional_profit_sharing_usd: Decimal
    accumulated_advances_usd: Decimal
    net_settlement_usd: Decimal
    net_settlement_ves: Decimal
    notes: str = ""


_COMMON_CSS = """
  @page { size: letter; margin: 14mm 15mm; }
  body { font-family: Helvetica, Arial, sans-serif; color: #1A2B34; font-size: 10.5px; line-height: 1.45; margin: 0; }
  .header { border-bottom: 2px solid #1F4E5F; padding-bottom: 10px; margin-bottom: 14px; }
  .header-table { width: 100%; border-collapse: collapse; }
  .condo-name { font-size: 15px; font-weight: 700; color: #1F4E5F; }
  .doc-title { font-size: 13px; font-weight: 700; color: #1F4E5F; text-align: right; text-transform: uppercase; }
  .muted { color: #5B6E78; font-size: 9.5px; }
  .box { border: 1px solid #D5E0E6; border-radius: 4px; padding: 9px 11px; margin-bottom: 12px; background: #FAFBFD; }
  .info-grid { width: 100%; border-collapse: collapse; }
  .info-grid td { padding: 3px 6px; vertical-align: top; }
  .label { color: #5B6E78; font-size: 9px; text-transform: uppercase; letter-spacing: 0.3px; }
  .val { font-weight: 700; color: #1A2B34; font-size: 10.5px; }
  table.data { width: 100%; border-collapse: collapse; margin-bottom: 12px; }
  table.data th { background: #1F4E5F; color: #FFFFFF; text-align: left; padding: 6px 8px; font-size: 9.5px; }
  table.data th.num, table.data td.num { text-align: right; }
  table.data td { border-bottom: 1px solid #E4ECEF; padding: 6px 8px; }
  table.data tr.total td { background: #F1F6F8; font-weight: 700; border-top: 1.5px solid #1F4E5F; }
  .net-box { border: 1.5px solid #1F4E5F; background: #EEF6F8; border-radius: 5px; padding: 10px 14px; margin-bottom: 16px; }
  .net-amount { font-size: 16px; font-weight: 700; color: #1F4E5F; }
  .legal-note { font-size: 9.5px; color: #3D505A; text-align: justify; margin-bottom: 24px; }
  .sig-table { width: 100%; border-collapse: collapse; margin-top: 28px; }
  .sig-cell { width: 45%; text-align: center; padding-top: 34px; }
  .sig-line { border-top: 1px solid #1A2B34; padding-top: 5px; font-weight: 600; font-size: 10px; }
"""


def build_payroll_slip_pdf_html(ctx: PayrollSlipPdfContext) -> str:
    """Construye el HTML del Recibo de Pago de Nómina conforme al Art. 106 LOTTT."""
    earnings = [i for i in ctx.items if i.concept_type == "Asignación"]
    deductions = [i for i in ctx.items if i.concept_type == "Deducción"]

    rows_html = []
    for item in earnings:
        rows_html.append(
            f"<tr>"
            f"<td>{_esc(item.concept_code)}</td>"
            f"<td>{_esc(item.concept_name)}</td>"
            f"<td class='num'>{_esc(_fmt_money(item.amount_usd, 'USD'))}</td>"
            f"<td class='num'>—</td>"
            f"<td class='num'>{_esc(_fmt_money(item.amount_ves, 'VES'))}</td>"
            f"</tr>"
        )
    for item in deductions:
        rows_html.append(
            f"<tr>"
            f"<td>{_esc(item.concept_code)}</td>"
            f"<td>{_esc(item.concept_name)}</td>"
            f"<td class='num'>—</td>"
            f"<td class='num'>{_esc(_fmt_money(item.amount_usd, 'USD'))}</td>"
            f"<td class='num'>-{_esc(_fmt_money(item.amount_ves, 'VES'))}</td>"
            f"</tr>"
        )

    gross_ves = usd_to_ves(ctx.gross_earnings_usd, ctx.exchange_rate_usd_ves) if ctx.exchange_rate_usd_ves > 0 else Decimal("0")
    ded_ves = usd_to_ves(ctx.total_deductions_usd, ctx.exchange_rate_usd_ves) if ctx.exchange_rate_usd_ves > 0 else Decimal("0")

    return f"""<!DOCTYPE html>
<html lang="es">
<head><meta charset="utf-8" /><style>{_COMMON_CSS}</style></head>
<body>
  <div class="header">
    <table class="header-table">
      <tr>
        <td>
          <div class="condo-name">{_esc(ctx.condominium_name)}</div>
          <div class="muted">RIF: {_esc(ctx.condominium_rif or 'N/D')} · {_esc(ctx.condominium_address)}</div>
        </td>
        <td style="text-align:right;">
          <div class="doc-title">Recibo de Pago de Nómina</div>
          <div class="muted">Art. 106 LOTTT · {_esc(ctx.slip_name)} ({_esc(ctx.payroll_run)})</div>
        </td>
      </tr>
    </table>
  </div>

  <div class="box">
    <table class="info-grid">
      <tr>
        <td style="width:36%;"><div class="label">Trabajador</div><div class="val">{_esc(ctx.worker_name)}</div></td>
        <td style="width:20%;"><div class="label">Cédula</div><div class="val">{_esc(ctx.worker_cedula)}</div></td>
        <td style="width:24%;"><div class="label">Cargo</div><div class="val">{_esc(ctx.worker_position)}</div></td>
        <td style="width:20%;"><div class="label">Fecha Ingreso</div><div class="val">{_esc(ctx.hire_date)}</div></td>
      </tr>
      <tr>
        <td><div class="label">Período / Frecuencia</div><div class="val">{_esc(ctx.period_key)} ({_esc(ctx.pay_frequency)})</div></td>
        <td><div class="label">Lapso</div><div class="val">{_esc(ctx.start_date)} al {_esc(ctx.end_date)}</div></td>
        <td><div class="label">Fecha de Pago</div><div class="val">{_esc(ctx.payment_date)}</div></td>
        <td><div class="label">Tasa BCV</div><div class="val">{_esc(_fmt_rate(ctx.exchange_rate_usd_ves))} Bs/$</div></td>
      </tr>
      <tr>
        <td><div class="label">Código Trabajador</div><div class="val">{_esc(ctx.worker_code)}</div></td>
        <td><div class="label">Salario Diario Base</div><div class="val">{_esc(_fmt_money(ctx.daily_base_salary_usd))}</div></td>
        <td colspan="2"><div class="label">Salario Integral Diario (Art. 104 LOTTT)</div><div class="val">{_esc(_fmt_money(ctx.daily_integral_salary_usd))}</div></td>
      </tr>
    </table>
  </div>

  <table class="data">
    <thead>
      <tr>
        <th style="width:16%;">Código</th>
        <th style="width:38%;">Concepto</th>
        <th class="num" style="width:15%;">Asignación (USD)</th>
        <th class="num" style="width:15%;">Deducción (USD)</th>
        <th class="num" style="width:16%;">Equiv. (VES)</th>
      </tr>
    </thead>
    <tbody>
      {"".join(rows_html)}
      <tr class="total">
        <td colspan="2">TOTALES DEL PERÍODO</td>
        <td class="num">{_esc(_fmt_money(ctx.gross_earnings_usd, 'USD'))}</td>
        <td class="num">{_esc(_fmt_money(ctx.total_deductions_usd, 'USD'))}</td>
        <td class="num">{_esc(_fmt_money(gross_ves - ded_ves, 'VES'))}</td>
      </tr>
    </tbody>
  </table>

  <div class="net-box">
    <table class="header-table">
      <tr>
        <td>
          <div class="label">Neto a Pagar al Trabajador (USD)</div>
          <div class="net-amount">{_esc(_fmt_money(ctx.net_pay_usd, 'USD'))}</div>
        </td>
        <td style="text-align:right;">
          <div class="label">Equivalente en Bolívares (Tasa {_esc(_fmt_rate(ctx.exchange_rate_usd_ves))})</div>
          <div class="net-amount">{_esc(_fmt_money(ctx.net_pay_ves, 'VES'))}</div>
        </td>
      </tr>
    </table>
  </div>

  <div class="legal-note">
    Hago constar que he recibido de <strong>{_esc(ctx.condominium_name)}</strong> a mi entera satisfacción el monto neto
    indicado en el presente recibo de pago correspondiente al lapso del {_esc(ctx.start_date)} al {_esc(ctx.end_date)},
    conforme a lo previsto en el artículo 106 de la Ley Orgánica del Trabajo, los Trabajadores y las Trabajadoras (LOTTT).
  </div>

  <table class="sig-table">
    <tr>
      <td class="sig-cell"><div class="sig-line">Por la Administración / Junta de Condominio</div></td>
      <td style="width:10%;"></td>
      <td class="sig-cell"><div class="sig-line">Recibí Conforme: {_esc(ctx.worker_name)}<br /><span class="muted">C.I.: {_esc(ctx.worker_cedula)}</span></div></td>
    </tr>
  </table>
</body>
</html>"""


def build_labor_settlement_pdf_html(ctx: LaborSettlementPdfContext) -> str:
    """Construye el HTML de la Planilla / Finiquito de Liquidación Final LOTTT."""
    rate = ctx.exchange_rate_usd_ves
    def _ves_str(amt_usd: Decimal) -> str:
        return _fmt_money(usd_to_ves(amt_usd, rate), "VES") if rate > 0 else "—"

    rows = [
        (
            f"Prestaciones Sociales Art. 142 LOTTT (Régimen aplicado: {ctx.selected_regime})",
            ctx.applicable_prestaciones_usd,
            False,
        ),
    ]
    if ctx.indemnification_usd > 0:
        rows.append(("Indemnización por Despido Injustificado (Art. 92 LOTTT)", ctx.indemnification_usd, False))
    if ctx.accumulated_interest_usd > 0:
        rows.append(("Intereses sobre Prestaciones Sociales acumulados", ctx.accumulated_interest_usd, False))
    if ctx.fractional_vacation_usd > 0:
        rows.append(("Vacaciones y Bono Vacacional Fraccionado (Art. 195-196)", ctx.fractional_vacation_usd, False))
    if ctx.fractional_profit_sharing_usd > 0:
        rows.append(("Utilidades / Aguinaldos Fraccionados", ctx.fractional_profit_sharing_usd, False))
    if ctx.accumulated_advances_usd > 0:
        rows.append(("Menos: Anticipos de Prestaciones otorgados (Art. 144)", ctx.accumulated_advances_usd, True))

    rows_html = []
    for label, amt, is_ded in rows:
        prefix = "-" if is_ded else ""
        rows_html.append(
            f"<tr>"
            f"<td>{_esc(label)}</td>"
            f"<td class='num'>{prefix}{_esc(_fmt_money(amt, 'USD'))}</td>"
            f"<td class='num'>{prefix}{_esc(_ves_str(amt))}</td>"
            f"</tr>"
        )

    return f"""<!DOCTYPE html>
<html lang="es">
<head><meta charset="utf-8" /><style>{_COMMON_CSS}</style></head>
<body>
  <div class="header">
    <table class="header-table">
      <tr>
        <td>
          <div class="condo-name">{_esc(ctx.condominium_name)}</div>
          <div class="muted">RIF: {_esc(ctx.condominium_rif or 'N/D')} · {_esc(ctx.condominium_address)}</div>
        </td>
        <td style="text-align:right;">
          <div class="doc-title">Liquidación Final y Finiquito</div>
          <div class="muted">LOTTT Art. 142 · {_esc(ctx.movement_name)}</div>
        </td>
      </tr>
    </table>
  </div>

  <div class="box">
    <table class="info-grid">
      <tr>
        <td style="width:36%;"><div class="label">Trabajador</div><div class="val">{_esc(ctx.worker_name)}</div></td>
        <td style="width:20%;"><div class="label">Cédula</div><div class="val">{_esc(ctx.worker_cedula)}</div></td>
        <td style="width:24%;"><div class="label">Cargo</div><div class="val">{_esc(ctx.worker_position)}</div></td>
        <td style="width:20%;"><div class="label">Motivo de Egreso</div><div class="val">{_esc(ctx.termination_reason)}</div></td>
      </tr>
      <tr>
        <td><div class="label">Fecha Ingreso</div><div class="val">{_esc(ctx.hire_date)}</div></td>
        <td><div class="label">Fecha Egreso</div><div class="val">{_esc(ctx.termination_date)}</div></td>
        <td><div class="label">Antigüedad</div><div class="val">{_esc(ctx.service_duration_label)}</div></td>
        <td><div class="label">Salario Integral Diario</div><div class="val">{_esc(_fmt_money(ctx.daily_integral_salary_usd))}</div></td>
      </tr>
      <tr>
        <td><div class="label">Garantía Acumulada (142a/b)</div><div class="val">{_esc(_fmt_money(ctx.accumulated_guarantee_usd))}</div></td>
        <td><div class="label">Retroactividad (142c)</div><div class="val">{_esc(_fmt_money(ctx.retroactive_prestaciones_usd))}</div></td>
        <td><div class="label">Régimen Más Favorable</div><div class="val">{_esc(ctx.selected_regime)}</div></td>
        <td><div class="label">Tasa BCV</div><div class="val">{_esc(_fmt_rate(ctx.exchange_rate_usd_ves))} Bs/$</div></td>
      </tr>
    </table>
  </div>

  <table class="data">
    <thead>
      <tr>
        <th style="width:62%;">Concepto de Liquidación</th>
        <th class="num" style="width:19%;">Monto (USD)</th>
        <th class="num" style="width:19%;">Equiv. (VES)</th>
      </tr>
    </thead>
    <tbody>
      {"".join(rows_html)}
      <tr class="total">
        <td>NETO TOTAL A PAGAR POR LIQUIDACIÓN FINAL</td>
        <td class="num">{_esc(_fmt_money(ctx.net_settlement_usd, 'USD'))}</td>
        <td class="num">{_esc(_fmt_money(ctx.net_settlement_ves, 'VES'))}</td>
      </tr>
    </tbody>
  </table>

  <div class="net-box">
    <table class="header-table">
      <tr>
        <td>
          <div class="label">Neto Liquidación Final (USD)</div>
          <div class="net-amount">{_esc(_fmt_money(ctx.net_settlement_usd, 'USD'))}</div>
        </td>
        <td style="text-align:right;">
          <div class="label">Equivalente en Bolívares</div>
          <div class="net-amount">{_esc(_fmt_money(ctx.net_settlement_ves, 'VES'))}</div>
        </td>
      </tr>
    </table>
  </div>

  {f'<div class="box"><div class="label">Observaciones</div><div>{_esc(ctx.notes)}</div></div>' if ctx.notes else ''}

  <div class="legal-note">
    Yo, <strong>{_esc(ctx.worker_name)}</strong>, titular de la cédula de identidad <strong>{_esc(ctx.worker_cedula)}</strong>,
    declaro haber recibido de <strong>{_esc(ctx.condominium_name)}</strong> la totalidad de las prestaciones sociales,
    intereses, vacaciones y utilidades fraccionadas y demás conceptos derivados de la relación laboral finalizada el
    {_esc(ctx.termination_date)} ({_esc(ctx.termination_reason)}), otorgando el más amplio y definitivo finiquito de ley.
  </div>

  <table class="sig-table">
    <tr>
      <td class="sig-cell"><div class="sig-line">Por el Condominio / Patrono</div></td>
      <td style="width:10%;"></td>
      <td class="sig-cell"><div class="sig-line">Recibí Conforme: {_esc(ctx.worker_name)}<br /><span class="muted">C.I.: {_esc(ctx.worker_cedula)}</span></div></td>
    </tr>
  </table>
</body>
</html>"""


def generate_payroll_slip_pdf_bytes(slip_name: str) -> tuple[str, bytes]:
    """Genera on-demand el PDF de un Condominium Payroll Slip (Recibo de Pago Art. 106)."""
    import frappe

    if not slip_name or not frappe.db.exists("Condominium Payroll Slip", slip_name):
        frappe.throw(f"No se encontró el recibo de nómina '{slip_name}'.", frappe.DoesNotExistError)

    slip = frappe.get_doc("Condominium Payroll Slip", slip_name)
    worker = frappe.db.get_value(
        "Condominium Worker",
        slip.worker,
        ["worker_code", "full_name", "cedula", "position", "hire_date"],
        as_dict=True,
    ) or {}
    settings = frappe.get_single("Condominium Settings")

    ctx = PayrollSlipPdfContext(
        slip_name=slip.name,
        payroll_run=slip.payroll_run or "",
        period_key=slip.period_key or "",
        pay_frequency=slip.pay_frequency or "",
        start_date=str(slip.start_date or ""),
        end_date=str(slip.end_date or ""),
        payment_date=str(slip.payment_date or ""),
        condominium_name=settings.condominium_name or "Condominio",
        condominium_rif=settings.rif or "",
        condominium_address=settings.address or "",
        worker_code=worker.get("worker_code") or slip.worker,
        worker_name=slip.worker_name or worker.get("full_name") or slip.worker,
        worker_cedula=worker.get("cedula") or "",
        worker_position=slip.position_snapshot or worker.get("position") or "",
        hire_date=str(worker.get("hire_date") or ""),
        exchange_rate_usd_ves=to_decimal(slip.exchange_rate_usd_ves or 0),
        daily_base_salary_usd=to_decimal(slip.daily_base_salary_usd or 0),
        daily_integral_salary_usd=to_decimal(slip.daily_integral_salary_usd or 0),
        gross_earnings_usd=to_decimal(slip.gross_earnings_usd or 0),
        total_deductions_usd=to_decimal(slip.total_deductions_usd or 0),
        net_pay_usd=to_decimal(slip.net_pay_usd or 0),
        net_pay_ves=to_decimal(slip.net_pay_ves or 0),
        items=[
            PayrollSlipPdfItem(
                concept_code=str(r.concept or ""),
                concept_name=str(r.concept_name or r.concept or ""),
                concept_type=str(r.concept_type or "Asignación"),
                amount_usd=to_decimal(r.amount_usd or 0),
                amount_ves=to_decimal(r.amount_ves or 0),
            )
            for r in (slip.items or [])
        ],
    )
    pdf_bytes = render_html_to_pdf_bytes(build_payroll_slip_pdf_html(ctx))
    filename = f"recibo_nomina_{ctx.worker_code}_{ctx.period_key}_{slip.name}.pdf"
    return filename, pdf_bytes


def generate_labor_settlement_pdf_bytes(movement_name: str) -> tuple[str, bytes]:
    """Genera on-demand el PDF de Finiquito / Planilla de Liquidación Final LOTTT."""
    import json
    import frappe
    from condominium_management.services.payroll import compute_service_duration

    if not movement_name or not frappe.db.exists("Labor Liability Movement", movement_name):
        frappe.throw(f"No se encontró el movimiento laboral '{movement_name}'.", frappe.DoesNotExistError)

    llm = frappe.get_doc("Labor Liability Movement", movement_name)
    if llm.movement_type != "Liquidación Final":
        frappe.throw("El PDF de Finiquito solo aplica a movimientos de tipo 'Liquidación Final'.")

    worker = frappe.db.get_value(
        "Condominium Worker",
        llm.worker,
        ["worker_code", "full_name", "cedula", "position", "hire_date"],
        as_dict=True,
    ) or {}
    settings = frappe.get_single("Condominium Settings")
    snap = json.loads(getattr(llm, "snapshot_json", "") or "{}")

    years, months, days = compute_service_duration(worker["hire_date"], llm.movement_date)
    rate = to_decimal(llm.exchange_rate_usd_ves or 0)
    net_usd = quantize_money(to_decimal(llm.amount_usd or 0))
    net_ves = usd_to_ves(net_usd, rate) if rate > 0 else Decimal("0")

    ctx = LaborSettlementPdfContext(
        movement_name=llm.name,
        condominium_name=settings.condominium_name or "Condominio",
        condominium_rif=settings.rif or "",
        condominium_address=settings.address or "",
        worker_code=worker.get("worker_code") or llm.worker,
        worker_name=worker.get("full_name") or llm.worker,
        worker_cedula=worker.get("cedula") or "",
        worker_position=worker.get("position") or "",
        hire_date=str(worker.get("hire_date") or ""),
        termination_date=str(llm.movement_date or ""),
        termination_reason=str(getattr(llm, "termination_reason", None) or "Renuncia"),
        service_duration_label=f"{years} año(s), {months} mes(es), {days} día(s)",
        exchange_rate_usd_ves=rate,
        daily_integral_salary_usd=to_decimal(llm.daily_integral_salary_usd or 0),
        selected_regime=str(llm.selected_regime or "Garantía"),
        accumulated_guarantee_usd=to_decimal(snap.get("accumulated_guarantee_usd") or 0),
        retroactive_prestaciones_usd=to_decimal(llm.retroactive_prestaciones_usd or 0),
        applicable_prestaciones_usd=to_decimal(llm.applicable_prestaciones_usd or 0),
        indemnification_usd=to_decimal(getattr(llm, "indemnification_usd", 0) or 0),
        accumulated_interest_usd=to_decimal(snap.get("accumulated_interest_usd") or 0),
        fractional_vacation_usd=to_decimal(llm.fractional_vacation_usd or 0),
        fractional_profit_sharing_usd=to_decimal(llm.fractional_profit_sharing_usd or 0),
        accumulated_advances_usd=to_decimal(snap.get("accumulated_advances_usd") or 0),
        net_settlement_usd=net_usd,
        net_settlement_ves=net_ves,
        notes=str(llm.notes or ""),
    )
    pdf_bytes = render_html_to_pdf_bytes(build_labor_settlement_pdf_html(ctx))
    filename = f"liquidacion_lottt_{ctx.worker_code}_{llm.name}.pdf"
    return filename, pdf_bytes
