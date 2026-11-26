# 02: Upload a Filing and get text Chunks

**What to build:** Uploading a PDF starts an Ingestion job whose status can be followed, ending in text Chunks that know their page and bounding box.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Rejects non-PDF, oversized and duplicate uploads
- [ ] Job status moves from queued to done or failed with a reason
- [ ] Each Chunk is about 500 tokens with page and bounding box
- [ ] Chunks carry the user id
