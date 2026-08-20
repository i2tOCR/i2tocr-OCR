import { describe, expect, it, vi } from "vitest";

import { worker } from "../src/index";

function request(fields: Record<string, string> = {}, apiKey = "secret"): Request {
  const form = new FormData();
  form.set("file", new File(["image"], "persian.png", { type: "image/png" }));
  for (const [key, value] of Object.entries(fields)) form.set(key, value);
  return new Request("https://example.com/ocr/sync", {
    method: "POST",
    headers: { "X-API-Key": apiKey },
    body: form,
  });
}

function env(text = "سلام دنیا") {
  return {
    API_KEY: "secret",
    AI: {
      toMarkdown: vi.fn().mockResolvedValue({
        format: "text",
        data: text,
        name: "persian.png",
        mimetype: "image/png",
      }),
    },
  } as never;
}

describe("Cloudflare OCR Worker", () => {
  it("reports health", async () => {
    const response = await worker.fetch(new Request("https://example.com/"), env());
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ status: "ok" });
  });

  it("preserves Persian output and defaults", async () => {
    const response = await worker.fetch(request(), env());
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({
      status: "success",
      data: { language: "fas", config: "--psm 6", text: "سلام دنیا" },
    });
  });

  it("accepts mixed Persian and English", async () => {
    const response = await worker.fetch(request({ lang: "fas+eng" }), env("متن OCR 123"));
    expect(response.status).toBe(200);
  });

  it("requires an API key", async () => {
    const response = await worker.fetch(request({}, "wrong"), env());
    expect(response.status).toBe(401);
  });

  it("rejects unsafe config", async () => {
    const response = await worker.fetch(request({ config: "--psm 6 -c debug=true" }), env());
    expect(response.status).toBe(400);
  });
});
