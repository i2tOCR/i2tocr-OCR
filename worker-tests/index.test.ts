import { describe, expect, it, vi } from "vitest";

import { worker } from "../src/index";

const sample = new File(["image"], "persian.png", { type: "image/png" });

function request(
  fields: Record<string, string> = {},
  apiKey = "secret",
  file: File | null = sample,
  path = "/ocr/sync",
): Request {
  const form = new FormData();
  if (file) form.set("file", file);
  for (const [key, value] of Object.entries(fields)) form.set(key, value);
  return new Request(`https://example.com${path}`, {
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

  it("uses the same response contract on both OCR endpoints", async () => {
    const first = await worker.fetch(request(), env());
    const second = await worker.fetch(request({}, "secret", sample, "/ocr"), env());
    expect(await second.json()).toEqual(await first.json());
  });

  it("responds to browser preflights", async () => {
    const response = await worker.fetch(new Request("https://example.com/ocr", { method: "OPTIONS" }), env());
    expect(response.status).toBe(204);
    expect(response.headers.get("Access-Control-Allow-Headers")).toContain("X-API-Key");
  });

  it("rejects missing files and unsupported media", async () => {
    const missing = await worker.fetch(request({}, "secret", null), env());
    const wrongType = await worker.fetch(request({}, "secret", new File(["x"], "text.txt", { type: "text/plain" })), env());
    expect(missing.status).toBe(400);
    expect(wrongType.status).toBe(415);
  });

  it("rejects unsupported languages and oversized files", async () => {
    const badLanguage = await worker.fetch(request({ lang: "eng" }), env());
    const largeFile = new File([new Uint8Array(5 * 1024 * 1024 + 1)], "large.png", { type: "image/png" });
    expect(badLanguage.status).toBe(400);
    expect((await worker.fetch(request({}, "secret", largeFile), env())).status).toBe(413);
  });

  it("reports missing credentials and upstream errors", async () => {
    const unavailable = await worker.fetch(request(), {} as Parameters<typeof worker.fetch>[1]);
    const upstream = await worker.fetch(request(), {
      API_KEY: "secret", AI: { toMarkdown: vi.fn().mockRejectedValue(new Error("unavailable")) },
    } as never);
    expect(unavailable.status).toBe(503);
    expect(upstream.status).toBe(502);
    expect(await upstream.json()).toMatchObject({ status: "failure", data: null });
  });

  it("rejects unsafe config", async () => {
    const response = await worker.fetch(request({ config: "--psm 6 -c debug=true" }), env());
    expect(response.status).toBe(400);
  });
});
