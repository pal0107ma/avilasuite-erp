import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  createAssignUnitOwnerSchema,
  createExchangeRateSchema,
  createExpenseSchema,
  createPayrollRunSchema,
  createTreasuryMovementSchema,
  createUnitSchema,
  createWorkerSchema,
  editUnitSchema,
  ownerFormSchema,
  updateSettingsSchema
} from "./condoSchemas";

describe("condo-panel Joi schemas", () => {
  it("validates owner cédula without leading zeros and juridical RIF", () => {
    const validNatural = ownerFormSchema.validate({
      full_name: "Luis Palma",
      cedula: "v-32145380",
      email: "PalmaLuis0107@gmail.com",
      phone: "0412-1234567",
      address: "",
      notes: "",
      status: "Activo"
    });
    assert.equal(validNatural.error, undefined);
    assert.equal(validNatural.value.cedula, "V-32145380");
    assert.equal(validNatural.value.email, "palmaluis0107@gmail.com");

    const validJuridical = ownerFormSchema.validate({
      full_name: "Inversiones Ávila C.A.",
      cedula: "j-40123456-7",
      email: "",
      phone: "+58 414 1234567",
      address: "",
      notes: "",
      status: "Activo"
    });
    assert.equal(validJuridical.error, undefined);
    assert.equal(validJuridical.value.cedula, "J-40123456-7");
    assert.equal(validJuridical.value.phone, "+584141234567");

    for (const badDoc of ["", "V-01234567", "E-0012345", "V-12345", "12345678", "J-01234567-9", "J-12345678"]) {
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
      cedula: "V-12345678",
      email: "correo-invalido",
      phone: "",
      address: "",
      notes: "",
      status: "Activo"
    });
    assert.ok(badEmail.error);

    const badPhone = ownerFormSchema.validate({
      full_name: "Prueba",
      cedula: "V-12345678",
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
    assert.equal(ok.value.cedula, "E-81234567");

    for (const bad of ["J-12345678-9", "V-01234567", "V-12345"]) {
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
  });
});
