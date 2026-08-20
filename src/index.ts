interface Env {
  AI: Ai;
  API_KEY?: string;
}

interface OCRData {
  language: string;
  config: string;
  text: string;
}

interface ServerResponse {
  status: "success" | "failure";
  data: OCRData | null;
  detail: string | null;
}

const MAX_FILE_BYTES = 5 * 1024 * 1024;
const ALLOWED_LANGUAGES = new Set(["fas", "fas+eng"]);
const PSM_PATTERN = /^--psm\s+([0-9]|1[0-3])$/;

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "Content-Type, X-API-Key",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      ...corsHeaders,
      "Content-Type": "application/json; charset=utf-8",
    },
  });
}

function failure(detail: string, status: number): Response {
  return json({ status: "failure", data: null, detail } satisfies ServerResponse, status);
}

async function recognize(request: Request, env: Env): Promise<Response> {
  if (!env.API_KEY) {
    return failure("API key is not configured on Cloudflare.", 503);
  }
  if (request.headers.get("X-API-Key") !== env.API_KEY) {
    return failure("Missing or invalid API key.", 401);
  }

  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return failure("Request must use multipart/form-data.", 400);
  }

  const file = form.get("file");
  if (!(file instanceof File) || file.size === 0) {
    return failure("A non-empty image file is required.", 400);
  }
  if (!file.type.startsWith("image/")) {
    return failure("Only image uploads are supported.", 415);
  }
  if (file.size > MAX_FILE_BYTES) {
    return failure("File exceeds the 5 MB limit.", 413);
  }

  const lang = String(form.get("lang") ?? "fas").trim().toLowerCase();
  if (!ALLOWED_LANGUAGES.has(lang)) {
    return failure("Language must be 'fas' or 'fas+eng'.", 400);
  }

  const config = String(form.get("config") ?? "--psm 6").trim();
  if (!PSM_PATTERN.test(config)) {
    return failure("Config must be exactly '--psm N' (N: 0-13).", 400);
  }

  try {
    const converted = await env.AI.toMarkdown(
      { name: file.name || "image", blob: file },
      { conversionOptions: { output: { format: "text" } } },
    );
    const result = Array.isArray(converted) ? converted[0] : converted;

    if (!result || result.format === "error" || !("data" in result)) {
      return failure("Cloudflare AI could not recognize this image.", 422);
    }

    return json({
      status: "success",
      data: {
        language: lang,
        config,
        text: result.data.trim(),
      },
      detail: null,
    } satisfies ServerResponse);
  } catch {
    return failure("Cloudflare AI processing failed.", 502);
  }
}

export const worker = {
  async fetch(request: Request, env: Env): Promise<Response> {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders });
    }

    const path = new URL(request.url).pathname;
    if (request.method === "GET" && path === "/") {
      return json({
        status: "ok",
        service: "i2t Persian OCR API",
        runtime: "Cloudflare Workers AI",
      });
    }

    if (request.method === "POST" && (path === "/ocr" || path === "/ocr/sync")) {
      return recognize(request, env);
    }

    return failure("Not found.", 404);
  },
};

export default worker;
