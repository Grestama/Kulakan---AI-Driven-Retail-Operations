import { describe, expect, it } from "vitest";
import {
  buildWhatsAppWebUrl,
  normalizeWhatsAppPhone,
  renderWhatsAppTemplate,
} from "@/lib/utils/whatsapp";

describe("WhatsApp Web phone normalization and template helpers", () => {
  it("normalizes Indonesian 08..., +62..., 62..., and formatted numbers cleanly", () => {
    expect(normalizeWhatsAppPhone("0812-3456-7890")).toEqual({
      e164: "+6281234567890",
      waDigits: "6281234567890",
    });
    expect(normalizeWhatsAppPhone("+62 857 1111 2222")).toEqual({
      e164: "+6285711112222",
      waDigits: "6285711112222",
    });
    expect(normalizeWhatsAppPhone("6281399998888")).toEqual({
      e164: "+6281399998888",
      waDigits: "6281399998888",
    });
    expect(normalizeWhatsAppPhone("0062811223344")).toEqual({
      e164: "+62811223344",
      waDigits: "62811223344",
    });
  });

  it("rejects empty or invalid numbers", () => {
    expect(normalizeWhatsAppPhone("")).toBeNull();
    expect(normalizeWhatsAppPhone("123")).toBeNull();
    expect(normalizeWhatsAppPhone("abc-xyz")).toBeNull();
  });

  it("renders placeholders safely and builds valid wa.me URLs", () => {
    const rendered = renderWhatsAppTemplate(
      "Halo {nama_pemasok} ({kode_pemasok}), dari {nama_toko}: {detail}",
      {
        "{nama_pemasok}": "UMKM Bu Sari",
        "{kode_pemasok}": "SUP-01",
        "{nama_toko}": "Kedai Smart",
        "{detail}": "25 kotak Bakpia",
      },
    );
    expect(rendered).toBe("Halo UMKM Bu Sari (SUP-01), dari Kedai Smart: 25 kotak Bakpia");

    const url = buildWhatsAppWebUrl("081234567890", rendered);
    expect(url).toBe(
      `https://wa.me/6281234567890?text=${encodeURIComponent(rendered)}`,
    );
    expect(buildWhatsAppWebUrl("081234567890")).toBe("https://wa.me/6281234567890");
    expect(buildWhatsAppWebUrl("invalid")).toBeNull();
  });
});
