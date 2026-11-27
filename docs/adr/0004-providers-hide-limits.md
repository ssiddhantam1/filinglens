# Provider modules own retries, fallback and budgets

Groq is the primary LLM, OpenRouter free models and then Gemini (when a key is set) are the fallbacks, and Cloudflare Workers AI runs embeddings and reranking, each behind our own interface with base URLs in `.env`. Retry, 429 fallback and the shared Cloudflare daily budget stay inside the provider modules so callers never handle them. Tests and CI use fake providers only; only the manual eval script calls real APIs.
