# 06: Streamed Answer with page Citations

**What to build:** Asking a Question streams an Answer whose Citations point to saved Evidence.

**Blocked by:** 05

**Status:** ready-for-agent

- [ ] LLM provider with Groq primary and OpenRouter fallback on 429
- [ ] Context capped near 4K tokens
- [ ] Typed SSE events: retrieving, generating, done
- [ ] Evidence saved with the Answer; every Citation resolves to one
- [ ] Says it does not know when no Evidence is found
- [ ] Filing text is treated as data, never as instructions
