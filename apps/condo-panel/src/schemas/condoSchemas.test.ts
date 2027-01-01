import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  createAssignUnitOwnerSchema,
  createExchangeRateSchema,
  createExpenseSchema,
  createPayrollRunSchema,
  createTreasuryAccountSchema,
  createTreasuryMovementSchema,
  createUnitSchema,
  createWorkerSchema,
  custodyHandoverSchema,
  custodyOperationSchema,
  editUnitSchema,
  fundFormSchema,
  ownerFormSchema,
  payExpenseSchema,
  reconcileAccountSchema,
  recurringTemplateSchema,
  updateSettingsSchema
} from "./condoSchemas";

describe("condo-panel Joi schemas", () => {
  it("validates owner document without hyphens (V/E without leading zero, J/G allowing leading zeros)", () => {
    const validNatural = ownerFormSchema.validate({
      full_name: "Luis Palma",
      cedula: "v32145380",
      email: "PalmaLuis0107@gmail.com",
      phone: "0412-1234567",
      address: "",
      notes: "",
      status: "Activo"
    });
    assert.equal(validNatural.error, undefined);
    assert.equal(validNatural.value.cedula, "V32145380");
    assert.equal(validNatural.value.email, "palmaluis0107@gmail.com");

    const validJuridical = ownerFormSchema.validate({
      full_name: "Inversiones Ávila C.A.",
      cedula: "j000123456",
      email: "",
      phone: "+58 414 1234567",
      address: "",
      notes: "",
      status: "Activo"
    });
    assert.equal(validJuridical.error, undefined);
    assert.equal(validJuridical.value.cedula, "J000123456");
    assert.equal(validJuridical.value.phone, "+584141234567");

    const validGov = ownerFormSchema.validate({
      full_name: "Ente Público",
      cedula: "g2000123450",
      email: "",
      phone: "",
      address: "",
      notes: "",
      status: "Activo"
    });
    assert.equal(validGov.error, undefined);
    assert.equal(validGov.value.cedula, "G2000123450");

    for (const badDoc of ["", "V-32145380", "J-00012345-6", "V01234567", "E0012345", "V12345", "12345678", "J12345678", "G12345678901"]) {
      const res = ownerFormSchema.validate({
        full_name: "Prueba",
        cedula: badDoc,
        email: "",
        phone: "",
        address: "",
        notes: "",
        status: "Activo"
      });
      assert.ok(res.error, `Expected owner cedula/RIF ${JSON.stringify(badDoc)} to fail`);
    }

    const badEmail = ownerFormSchema.validate({
      full_name: "Prueba",
      cedula: "V12345678",
      email: "correo-invalido",
      phone: "",
      address: "",
      notes: "",
      status: "Activo"
    });
    assert.ok(badEmail.error);

    const badPhone = ownerFormSchema.validate({
      full_name: "Prueba",
      cedula: "V12345678",
      email: "",
      phone: "12345",
      address: "",
      notes: "",
      status: "Activo"
    });
    assert.ok(badPhone.error);
  });

  it("enforces strict natural cédula on workers (rejects juridical RIF and leading zeros)", () => {
    const ok = createWorkerSchema.validate({
      worker_code: "TRAB-001",
      full_name: "Pedro Pérez",
      cedula: "e-81234567",
      position: "Conserje",
      hire_date: "2025-01-15",
      salary_currency: "USD",
      base_salary_monthly: "300",
      cestaticket_monthly_usd: "40",
      pay_frequency: "Quincenal"
    });
    assert.equal(ok.error, undefined);
    assert.equal(ok.value.cedula, "E81234567");

    const okNoHyphen = createWorkerSchema.validate({
      worker_code: "TRAB-002",
      full_name: "Ana López",
      cedula: "v32145380",
      position: "Conserje",
      hire_date: "2025-01-15",
      salary_currency: "USD",
      base_salary_monthly: "300",
      cestaticket_monthly_usd: "40",
      pay_frequency: "Quincenal"
    });
    assert.equal(okNoHyphen.error, undefined);
    assert.equal(okNoHyphen.value.cedula, "V32145380");

    for (const bad of ["J123456789", "J-12345678-9", "V01234567", "V-01234567", "V12345"]) {
      const res = createWorkerSchema.validate({
        worker_code: "TRAB-001",
        full_name: "Pedro Pérez",
        cedula: bad,
        position: "Conserje",
        hire_date: "2025-01-15",
        salary_currency: "USD",
        base_salary_monthly: "300",
        cestaticket_monthly_usd: "40",
        pay_frequency: "Quincenal"
      });
      assert.ok(res.error, `Expected worker cedula ${bad} to fail`);
    }
  });

  it("validates unit area_m2 and co-ownership available percentage limit", () => {
    assert.equal(
      createUnitSchema.validate({ unit_code: "a-01", tower_block: "A", floor: "1", area_m2: "75.5" })
        .error,
      undefined
    );
    assert.ok(
      createUnitSchema.validate({ unit_code: "A 01", tower_block: "", floor: "", area_m2: "75" }).error
    );
    assert.ok(
      createUnitSchema.validate({ unit_code: "A-01", tower_block: "", floor: "", area_m2: "0" }).error
    );

    const editOk = editUnitSchema.validate({
      unit_code: "a-101",
      tower_block: "A",
      floor: "1",
      area_m2: "80",
      status: "Activa"
    });
    assert.equal(editOk.error, undefined);
    assert.equal(editOk.value.unit_code, "A-101");
    assert.ok(
      editUnitSchema.validate({
        unit_code: "A 101",
        tower_block: "A",
        floor: "1",
        area_m2: "80",
        status: "Activa"
      }).error
    );

    const assignSchema = createAssignUnitOwnerSchema(40);
    assert.equal(
      assignSchema.validate({
        owner_id: "OWN-00001",
        ownership_percent: "40",
        is_primary: false,
        start_date: "2026-12-20",
        notes: ""
      }).error,
      undefined
    );
    assert.ok(
      assignSchema.validate({
        owner_id: "OWN-00001",
        ownership_percent: "45",
        is_primary: false,
        start_date: "2026-12-20",
        notes: ""
      }).error
    );
  });

  it("enforces conditional rules on expenses, treasury movements, payroll runs and settings", () => {
    // Gasto exclusivo requiere target_unit
    assert.ok(
      createExpenseSchema.validate({
        expense_date: "2026-12-20",
        expense_type: "Exclusivo",
        target_unit: "",
        category: "Reparación",
        description: "Llave de paso",
        supplier_name: "Plomería",
        invoice_number: "",
        original_currency: "USD",
        original_amount: "50"
      }).error
    );

    // Transferencia rechaza misma cuenta origen y destino
    assert.ok(
      createTreasuryMovementSchema.validate({
        movement_type: "Transferencia",
        movement_date: "2026-12-20",
        source_account: "Zelle USD",
        source_amount: "100",
        destination_account: "Zelle USD",
        destination_amount: "",
        exchange_rate: "",
        reference_number: "",
        notes: ""
      }).error
    );

    // Nómina rechaza end_date < start_date
    assert.ok(
      createPayrollRunSchema.validate({
        period_key: "2026-12",
        pay_frequency: "Quincenal",
        period_sequence: "1ra Quincena",
        start_date: "2026-12-15",
        end_date: "2026-12-01",
        payment_date: "2026-12-15"
      }).error
    );

    // Configuración valida cutoff_day 1..28, URL BCV y tasa positiva
    assert.ok(
      updateSettingsSchema.validate({
        condominium_name: "Res. Ávila",
        rif: "J-12345678-9",
        email_sender: "admin@avila.com",
        reserve_fund_percent: 10,
        cutoff_day: 31,
        due_days: 10,
        lottt_profit_sharing_days: 30,
        lottt_annual_interest_rate: 12,
        auto_sync_bcv_rate: true,
        bcv_rate_api_url: ""
      }).error
    );

    assert.equal(
      updateSettingsSchema.validate({
        condominium_name: "Res. Ávila",
        rif: "J-12345678-9",
        email_sender: "admin@avila.com",
        reserve_fund_percent: 10,
        cutoff_day: 25,
        due_days: 10,
        lottt_profit_sharing_days: 30,
        lottt_annual_interest_rate: 12,
        auto_sync_bcv_rate: true,
        bcv_rate_api_url: "https://ve.dolarapi.com/v1/dolares/oficial"
      }).error,
      undefined
    );

    assert.ok(
      updateSettingsSchema.validate({
        condominium_name: "Res. Ávila",
        rif: "J-12345678-9",
        email_sender: "admin@avila.com",
        reserve_fund_percent: 10,
        cutoff_day: 25,
        due_days: 10,
        lottt_profit_sharing_days: 30,
        lottt_annual_interest_rate: 12,
        auto_sync_bcv_rate: true,
        bcv_rate_api_url: "ftp://invalid.local/rate"
      }).error
    );

    assert.equal(
      createExchangeRateSchema.validate({
        rate_date: "2026-12-20",
        rate: "52.45",
        source: "BCV",
        notes: ""
      }).error,
      undefined
    );

    // Abono parcial a gasto valida monto positivo y fecha
    assert.equal(
      payExpenseSchema.validate({
        treasury_account: "acc-uuid-1",
        amount: "150.5",
        movement_date: "2026-12-20",
        exchange_rate: "",
        reference_number: "REF-01",
        notes: ""
      }).error,
      undefined
    );
    assert.ok(
      payExpenseSchema.validate({
        treasury_account: "acc-uuid-1",
        amount: "0",
        movement_date: "2026-12-20",
        exchange_rate: "",
        reference_number: "",
        notes: ""
      }).error
    );

    // Fondo valida obligación contable >= 0 y cuenta valida saldo inicial >= 0
    assert.equal(
      fundFormSchema.validate({
        fund_name: "Fondo de Reserva",
        fund_type: "Reserva",
        is_default_reserve: true,
        status: "Activo",
        accounting_balance_usd: "1500",
        description: ""
      }).error,
      undefined
    );
    assert.ok(
      fundFormSchema.validate({
        fund_name: "Fondo de Reserva",
        fund_type: "Reserva",
        is_default_reserve: true,
        status: "Activo",
        accounting_balance_usd: "-10",
        description: ""
      }).error
    );
    assert.equal(
      createTreasuryAccountSchema.validate({
        account_name: "Zelle Principal",
        account_type: "Billetera Digital",
        custodian_owner: "",
        currency: "USD",
        bank_name: "Bank of America",
        account_number: "",
        fund: "",
        opening_balance: "500",
        opening_date: "2026-12-20",
        opening_reference: "SALDO-INI"
      }).error,
      undefined
    );

    // Custodio solo permitido en Caja o Custodia Terceros
    assert.equal(
      createTreasuryAccountSchema.validate({
        account_name: "Efectivo Junta USD",
        account_type: "Custodia Terceros",
        custodian_owner: "owner-uuid-1",
        currency: "USD",
        bank_name: "",
        account_number: "",
        fund: "",
        accepts_owner_payments: false
      }).error,
      undefined
    );
    assert.ok(
      createTreasuryAccountSchema.validate({
        account_name: "Banesco USD",
        account_type: "Banco",
        custodian_owner: "owner-uuid-1",
        currency: "USD",
        bank_name: "Banesco",
        account_number: "",
        fund: ""
      }).error
    );

    // Operación rápida de custodia
    assert.equal(
      custodyOperationSchema.validate({
        operation_mode: "assign",
        custody_account: "ta-cust-1",
        counterparty_account: "ta-bank-1",
        movement_date: "2026-12-27",
        amount: "200",
        exchange_rate: "",
        reference_number: "ENT-01",
        notes: "Efectivo compras"
      }).error,
      undefined
    );
    assert.ok(
      custodyOperationSchema.validate({
        operation_mode: "assign",
        custody_account: "ta-cust-1",
        counterparty_account: "ta-cust-1",
        movement_date: "2026-12-27",
        amount: "200",
        exchange_rate: "",
        reference_number: "",
        notes: ""
      }).error
    );

    // Transferencia con comisión IGTF, relevo de custodio y arqueo
    assert.equal(
      createTreasuryMovementSchema.validate({
        movement_type: "Transferencia",
        movement_date: "2026-12-28",
        movement_category: "",
        fund: "",
        source_account: "ta-bank-1",
        source_amount: "100",
        bank_fee_amount: "3",
        destination_account: "ta-cust-1",
        destination_amount: "",
        exchange_rate: "",
        reference_number: "IGTF-1",
        notes: "Con 3% IGTF"
      }).error,
      undefined
    );
    assert.equal(
      custodyHandoverSchema.validate({
        new_custodian_owner: "owner-uuid-2",
        new_account_name: "Custodia USD — María",
        handover_date: "2026-12-28",
        reference_number: "ACTA-01",
        notes: "Cambio de Junta"
      }).error,
      undefined
    );
    assert.equal(
      reconcileAccountSchema.validate({
        statement_date: "2026-12-28",
        actual_balance: "0",
        adjustment_category: "Comisión Bancaria / IGTF",
        exchange_rate: "",
        reference_number: "ARQ-01",
        notes: ""
      }).error,
      undefined
    );
  });

  it("validates extended expense cases (inline initial, fund, deferred, reimbursement, tower) and recurring templates", () => {
    const baseExpense = {
      expense_date: "2026-12-26",
      expense_type: "Extraordinario",
      allocation_basis: "Por Torre (Alícuota)",
      target_tower: "A",
      target_unit: "",
      apply_reserve_fund: false,
      category: "Mantenimiento",
      description: "Compra de bomba Torre A",
      supplier_name: "Bombas C.A.",
      invoice_number: "FAC-900",
      original_currency: "USD",
      original_amount: "3000",
      initial_payment_mode: "Parcial",
      initial_payment_account: "acc-usd-1",
      initial_payment_amount: "1500",
      initial_payment_date: "2026-12-26",
      initial_payment_exchange_rate: "",
      initial_payment_reference: "REF-100",
      charge_to_fund: false,
      fund: "",
      exclude_from_settlement: false,
      is_deferred: true,
      installment_count: 3,
      is_reimbursement: false,
      reimbursement_unit: "",
      reimbursement_person_name: "",
      reimbursement_mode: ""
    };

    assert.equal(createExpenseSchema.validate(baseExpense).error, undefined);

    // Por Torre sin target_tower debe fallar
    assert.ok(createExpenseSchema.validate({ ...baseExpense, target_tower: "" }).error);
    // Pago parcial sin monto inicial debe fallar
    assert.ok(createExpenseSchema.validate({ ...baseExpense, initial_payment_amount: "" }).error);
    // Cargo a fondo sin fondo debe fallar
    assert.ok(createExpenseSchema.validate({ ...baseExpense, charge_to_fund: true, fund: "" }).error);
    // Diferido con 1 cuota debe fallar
    assert.ok(createExpenseSchema.validate({ ...baseExpense, is_deferred: true, installment_count: 1 }).error);
    // Reembolso sin unidad debe fallar
    assert.ok(
      createExpenseSchema.validate({
        ...baseExpense,
        is_reimbursement: true,
        reimbursement_unit: "",
        reimbursement_mode: "Saldo a Favor"
      }).error
    );

    // Plantilla recurrente válida
    assert.equal(
      recurringTemplateSchema.validate({
        template_name: "Vigilancia Mensual",
        status: "Activo",
        expense_type: "Común",
        allocation_basis: "Alícuota",
        target_tower: "",
        target_unit: "",
        apply_reserve_fund: true,
        category: "Seguridad",
        supplier_name: "Vigilancia Ávila",
        description: "Servicio de vigilancia 24/7",
        original_currency: "USD",
        default_amount: "650",
        is_variable_amount: false,
        default_day_of_month: 5,
        fund: "",
        charge_to_fund: false,
        exclude_from_settlement: false,
        default_payment_mode: "Por Pagar",
        default_treasury_account: ""
      }).error,
      undefined
    );
  });
});
