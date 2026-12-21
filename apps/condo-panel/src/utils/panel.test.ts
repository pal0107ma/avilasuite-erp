import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildDiscoveryCacheKey,
  extractFrappeErrorMessage,
  formatMoney,
  isValidApiBaseUrl,
  sanitizeReturnTo
} from "./formatters";

describe("condo-panel utilities", () => {
  it("validates discovered api_base URLs and builds scoped discovery cache keys", () => {
    assert.equal(isValidApiBaseUrl("https://api-c3d4.avilasuite.com"), true);
    assert.equal(isValidApiBaseUrl("http://localhost:9081"), true);
    assert.equal(isValidApiBaseUrl("javascript:alert(1)"), false);
    assert.equal(isValidApiBaseUrl(""), false);
    assert.equal(
      buildDiscoveryCacheKey("Panel-A1B2.AvilaSuite.com", "user-sub-1"),
      "avilasuite:condo-discovery:panel-a1b2.avilasuite.com:user-sub-1"
    );
  });

  it("extracts readable Spanish validation messages from Frappe _server_messages", () => {
    const payload = {
      _server_messages: JSON.stringify([
        JSON.stringify({ message: "<p>El anticipo excede el <b>75%</b> permitido.</p>" })
      ])
    };
    assert.equal(
      extractFrappeErrorMessage(payload, "Error"),
      "El anticipo excede el 75% permitido."
    );
    assert.equal(extractFrappeErrorMessage({ message: "Token inválido" }, "Error"), "Token inválido");
    assert.equal(extractFrappeErrorMessage(null, "Error genérico"), "Error genérico");
  });

  it("sanitizes returnTo paths and formats USD/VES amounts", () => {
    assert.equal(sanitizeReturnTo("/units?tab=1"), "/units?tab=1");
    assert.equal(sanitizeReturnTo("//evil.com"), "/dashboard");
    assert.equal(sanitizeReturnTo("/callback?code=123"), "/dashboard");
    assert.match(formatMoney(125.5, "USD"), /^\$/);
    assert.match(formatMoney(5000, "VES"), /^Bs\./);
  });
});
