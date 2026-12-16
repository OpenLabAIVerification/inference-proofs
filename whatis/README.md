# whatis.inferenceproofs.ai

This folder holds the standalone explainer page (`index.html`) served at `https://whatis.inferenceproofs.ai`. It is a single self-contained HTML document (embedded fonts, styles, scripts and canvas shaders) deployed as its own Vercel project so changes here never trigger a rebuild of `www.inferenceproofs.ai` (`web/`).

## Vercel project setup

Create a separate Vercel project connected to this GitHub repository, alongside the existing project for `web/`:

1. In the Vercel dashboard (in the same team that owns `inferenceproofs.ai`), choose **Add New -> Project** and import `ai-verification-observatory/inference-proofs`.
2. Name the project (for example `inference-proofs-whatis`).
3. Set **Root Directory** to `whatis`.
4. Leave **Framework Preset** as **Other** and keep **Build Command**, **Output Directory** and **Install Command** at their defaults (`whatis/vercel.json` sets `framework: null`, `buildCommand: null`, `outputDirectory: "."`, security headers and the `ignoreCommand`).
5. Click **Deploy**.
6. In **Project Settings -> Domains**, add `whatis.inferenceproofs.ai`.

Because `inferenceproofs.ai` already uses Vercel DNS (`ns1.vercel-dns.com`, `ns2.vercel-dns.com`), adding `whatis.inferenceproofs.ai` in the project's Domains settings creates the subdomain record and issues its TLS certificate automatically.

## CLI alternative

With the Vercel CLI installed and logged into the team that owns `inferenceproofs.ai`:

```sh
cd whatis
vercel link --yes --project inference-proofs-whatis
vercel --prod
vercel domains add whatis.inferenceproofs.ai inference-proofs-whatis
```

Set **Root Directory** to `whatis` and connect the GitHub repository in **Project Settings -> Git** so pushes to `main` touching `whatis/` deploy automatically.

## Local preview

```sh
python3 -I -m http.server 4441 --bind 127.0.0.1 --directory whatis
```

Then open `http://127.0.0.1:4441/`.

## Configuration notes

- `vercel.json` skips deployments unless files under `whatis/` changed (`ignoreCommand`), while still allowing the first production deployment when `VERCEL_GIT_PREVIOUS_SHA` is empty.
- `vercel.json` sets a Content-Security-Policy tailored to the self-contained page (`script-src 'self' 'unsafe-inline'`, `style-src 'self' 'unsafe-inline'`, `font-src 'self' data:`), with `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin` and `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- `.vercelignore` excludes `README.md` and dotfiles from deployment output.
