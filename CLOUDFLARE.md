# Deploy to Cloudflare Workers without a payment card

The hosted API uses Cloudflare Workers AI Markdown Conversion. Cloudflare runs
the multilingual Gemma vision model internally for image OCR. The local Python
and Docker implementation remains available for development, but it is not
used by the deployed Worker.

## 1. Create a free Cloudflare account

Create an account at <https://dash.cloudflare.com/sign-up> and enable Workers
and Workers AI. Cloudflare Workers AI includes a daily free allocation; this
project does not use paid Cloudflare Containers.

## 2. Install and log in

From the project directory:

```bash
npm install
npx wrangler login
```

The login command opens Cloudflare in your browser for authorization.

## 3. Configure the API key

Generate a random value locally:

```bash
openssl rand -base64 32
```

Store it as an encrypted Worker secret:

```bash
npx wrangler secret put API_KEY
```

Paste the generated value when prompted and save the same value securely for
the iOS app. Never commit the API key to GitHub.

## 4. Deploy

```bash
npm run typecheck
npm test
npm run deploy
```

Wrangler prints an HTTPS URL similar to:

```text
https://i2tocr-persian-ocr.YOUR_SUBDOMAIN.workers.dev
```

Test health:

```bash
curl https://i2tocr-persian-ocr.YOUR_SUBDOMAIN.workers.dev/
```

Test Persian OCR:

```bash
curl --fail-with-body \
  -H 'X-API-Key: YOUR_API_KEY' \
  -F 'file=@persian-document.jpg' \
  -F 'lang=fas+eng' \
  -F 'config=--psm 6' \
  https://i2tocr-persian-ocr.YOUR_SUBDOMAIN.workers.dev/ocr/sync
```

## 5. Configure iOS

```swift
let url = URL(
    string: "https://i2tocr-persian-ocr.YOUR_SUBDOMAIN.workers.dev/ocr/sync"
)!

request.setValue("YOUR_API_KEY", forHTTPHeaderField: "X-API-Key")
```

Use `lang=fas` for Persian and `lang=fas+eng` for mixed Persian/English text.

## Important limits

- Images are limited to 5 MB by this Worker.
- Workers AI has a daily free allocation. Requests fail after that allocation
  is exhausted until the next reset; no automatic paid overage is enabled on
  the free plan.
- The deployed version uses AI-based multilingual OCR, so output can differ
  from local Tesseract results. Test it with representative Persian images.
