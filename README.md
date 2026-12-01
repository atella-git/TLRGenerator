# TLRGenerator
Gen AI solution to create TLR report based on template

## GenAI gateway setup

Set these values in the project's local `.env` (see [.env.example](./.env.example)):

```dotenv
GENAI_API_KEY=your-gateway-key
GENAI_BASE_URL=https://your-gateway.example.com/v1
GENAI_MODEL=your-gateway-model-id
```

Use the base URL and exact model ID from your organization's gateway
documentation. Omit `/chat/completions` from the base URL. Restart Streamlit
after editing `.env`, and leave **GenAI model override** blank to use
`GENAI_MODEL`. Dry run does not require gateway settings. RAG embedding
credentials are configured separately.

## ChromaDB certificate errors

The first time you use local RAG embeddings, ChromaDB downloads its MiniLM
model from Amazon S3 and caches it locally. If generation fails with
`CERTIFICATE_VERIFY_FAILED` on a network that intercepts HTTPS, ask IT for a
trusted PEM CA bundle that includes your organization’s CA and the public
roots your HTTPS clients need. Set `SSL_CERT_FILE` in the project’s `.env`
(see [.env.example](./.env.example)) and restart Streamlit. ChromaDB uses
HTTPX for this download, so `REQUESTS_CA_BUNDLE` alone will not fix it.
Keep TLS verification enabled.

## Table header extraction behavior

When a TLF table uses stacked column headers (for example, cohort on one row,
population on the next, then `N=` on a third row), parsing collapses those
leading header rows into a single header row per column. The `(N=...)` portion
is forced onto its own line in the same cell (for example,
`Cohort 1 Primary Refractory NSCLC` line break `(N=13)`), and table header text
is centered in rendered outputs.
