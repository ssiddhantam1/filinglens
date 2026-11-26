# 06: Streamed Answer with page Citations

**What to build:** Asking a Question streams an Answer whose Citations point to saved Evidence.

**Blocked by:** 05

**Status:** resolved

- [x] LLM provider with Groq primary and OpenRouter fallback on 429
- [x] Context capped near 4K tokens
- [x] Typed SSE events: retrieving, generating, done
- [x] Evidence saved with the Answer; every Citation resolves to one
- [x] Says it does not know when no Evidence is found
- [x] Filing text is treated as data, never as instructions

## Comments

Review follow-up not built: Groq and OpenRouter have no daily Budget of their own. A refusal (including 429) moves on to the fallback.
