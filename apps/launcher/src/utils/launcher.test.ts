import assert from "node:assert/strict";
import test from "node:test";
import { createKeycloakUserSchema } from "../schemas/user.schema";
import type { ManagerCondominiumItem } from "../types/launcher";
import { filterCondominiums, isSafePanelUrl, sanitizeReturnTo } from "./condominiumFilter";

const sampleCondos: ManagerCondominiumItem[] = [
  {
    id: "c-1",
    domain_id: "dom-1",
    name: "Residencias El Ávila",
    rif: "J-12345678-9",
    location: "Chacao, Caracas",
    site: "site-0123456789abcdef0123456789abcdef.avilasuite.com",
    panel_url: "https://panel-0123456789abcdef0123456789abcdef.avilasuite.com",
    status: "active"
  },
  {
    id: "c-2",
    domain_id: "dom-1",
    name: "Conjunto Parque del Este",
    rif: "J-87654321-0",
    location: "Los Palos Grandes, Miranda",
    site: "site-fedcba9876543210fedcba9876543210.avilasuite.com",
    panel_url: "https://panel-fedcba9876543210fedcba9876543210.avilasuite.com",
    status: "active"
  }
];

test("filterCondominiums matches by name, RIF and location case/accent-insensitively", () => {
  assert.equal(filterCondominiums(sampleCondos, "").length, 2);
  assert.deepEqual(
    filterCondominiums(sampleCondos, "avila").map((c) => c.id),
    ["c-1"]
  );
  assert.deepEqual(
    filterCondominiums(sampleCondos, "j-87654321").map((c) => c.id),
    ["c-2"]
  );
  assert.deepEqual(
    filterCondominiums(sampleCondos, "Chacao").map((c) => c.id),
    ["c-1"]
  );
  assert.equal(filterCondominiums(sampleCondos, "Maracaibo").length, 0);
});

test("isSafePanelUrl only permits http and https protocols", () => {
  assert.equal(isSafePanelUrl("https://panel-abc.avilasuite.com"), true);
  assert.equal(isSafePanelUrl("http://localhost:3010"), true);
  assert.equal(isSafePanelUrl("javascript:alert(1)"), false);
  assert.equal(isSafePanelUrl("data:text/html,<h1>x</h1>"), false);
  assert.equal(isSafePanelUrl("not-a-url"), false);
});

test("sanitizeReturnTo guards against open redirects and defaults to /condominiums", () => {
  assert.equal(sanitizeReturnTo("/users"), "/users");
  assert.equal(sanitizeReturnTo("/condominiums?q=avila"), "/condominiums?q=avila");
  assert.equal(sanitizeReturnTo("/"), "/condominiums");
  assert.equal(sanitizeReturnTo("/callback?code=123"), "/condominiums");
  assert.equal(sanitizeReturnTo("//evil.example"), "/condominiums");
  assert.equal(sanitizeReturnTo("https://evil.example"), "/condominiums");
  assert.equal(sanitizeReturnTo(undefined), "/condominiums");
});

test("createKeycloakUserSchema validates required fields, defaults and password rules", () => {
  const valid = createKeycloakUserSchema.validate({
    email: "operador@gestora.com",
    firstName: "María",
    lastName: "Pérez"
  });
  assert.equal(valid.error, undefined);
  assert.equal(valid.value.assignUserManagerRole, false);
  assert.equal(valid.value.sendUpdatePasswordEmail, true);

  const weakPass = createKeycloakUserSchema.validate({
    email: "operador@gestora.com",
    firstName: "María",
    lastName: "Pérez",
    temporaryPassword: "weak"
  });
  assert.ok(weakPass.error);

  const strongPass = createKeycloakUserSchema.validate({
    email: "operador@gestora.com",
    firstName: "María",
    lastName: "Pérez",
    temporaryPassword: "AvilaPass123"
  });
  assert.equal(strongPass.error, undefined);
});
