# 10: Gemini as a fallback chat model

**What to build:** With a Google AI Studio key set, Questions are still answered when Groq's free limit is used up.

**Blocked by:** None (can start immediately)

**Status:** ready-for-human

- [x] Asked last, after Groq and OpenRouter, only when a key is set, with the same refusal handling
- [x] Model and reasoning effort come from `.env`; the default is the cheapest Flash-Lite open to new users
- [ ] One real call confirms the key and model (waits for the analyst to add the key)
