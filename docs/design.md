# Design

See `requirements.md` for the full analysis (all tiers). Record decisions here before writing code.

## Architecture

```mermaid
flowchart LR
  caller["Caller<br/>any phone"] <--> twilio["Twilio<br/>SIP trunk"] <--> lk["LiveKit Cloud<br/>SIP + room"] <--> agent["Agent<br/>STT → LLM → TTS"]
  agent <-->|HTTP tool calls| api["Tools API<br/>FastAPI"]
  api <--> db[("Postgres<br/>all app data")]
  api -->|enqueue post-call job| redis[("Redis<br/>job queue")]
  redis --> worker["Celery worker<br/>summaries, evals"]
  worker --> db
  dash["Dashboard<br/>Next.js"] -->|reads| api

  classDef mvp fill:#EEEDFE,stroke:#534AB7,color:#3C3489
  classDef v1 fill:#E1F5EE,stroke:#0F6E56,color:#085041
  class caller,twilio,lk,agent,api,db mvp
  class redis,worker,dash v1
```

Purple = MVP, teal = added in V1.

### During a call

1. The caller dials the Twilio number; Twilio forwards the call over the Elastic SIP trunk.
2. LiveKit Cloud's inbound trunk accepts it, and the dispatch rule creates a room and adds the caller as a SIP participant.
3. LiveKit dispatches the agent into the room. The agent connects *out* to LiveKit Cloud, so it can run on a laptop with no public URL.
4. When the LLM needs data it calls a tool, which is a thin HTTP call to the tools API. Only the API touches Postgres, so booking rules (unique slot index, idempotency) live in one place and can be tested without voice.

### One turn inside the agent

```
Caller audio ──► Silero VAD ──► Deepgram STT (streaming)
                      │                    │
                      └──► Turn detector: "finished?" ── yes ──► Gemini LLM
                                                                   │
                                          (optional tool call → API → back to LLM)
                                                                   ▼
Caller hears ◄── LiveKit room ◄── Deepgram TTS ◄──── first sentence of reply
```

- **Silero VAD** detects whether there is speech in the audio right now. It also triggers interruptions when the caller talks over the agent.
- **LiveKit turn detector** (`livekit.agents.inference.TurnDetector`) listens to the caller's audio (how they speak, not just the words) plus the conversation so far, and decides whether they have finished, so a mid-sentence pause ("my date of birth is… um… March third") doesn't end the turn. On LiveKit Cloud it uses the hosted model; locally without LiveKit keys it falls back to a small model that runs on the laptop.
- Per-turn metrics stored in `call_turns`: `e2e_latency_ms` (caller stops → agent audio starts), `llm_ttft_ms` (time to first LLM token), `tts_ttfb_ms` (time to first TTS audio). Turns with a tool call are slower: one API round trip plus a second LLM call.
  - Source: LiveKit's per-message metrics (`ChatMessage.metrics`: `e2e_latency`, `llm_node_ttft`, `tts_node_ttfb`, in seconds), read on `conversation_item_added`. The session-level `metrics_collected` event is deprecated in LiveKit Agents 1.9.
  - Sending: `turns.py` queues each turn and posts them one at a time, in order, from a background task, so logging never adds latency to the call it measures. A failed post is logged and dropped (not retried: the insert isn't idempotent). The queue is drained before the call is marked ended.
  - Every caller and agent message is stored, so `call_turns` is also the transcript. Fixed phrases (greeting) have no latency; replies after a tool call have no `e2e_latency_ms` because they don't follow the caller stopping.
  - Report: `GET /reports/latency?since=<ISO time>` returns count, median and p95 per metric (Postgres `percentile_cont`); `since` separates a test round, such as the deployed version, from earlier calls.

### After the call (V1)

1. The agent tells the API the call ended.
2. The API enqueues a post-call job on Redis.
3. The Celery worker reads the transcript, generates a summary (and eval results) with the LLM, and writes them to Postgres. If the worker dies, the job stays queued and is retried with backoff.
4. The dashboard reads calls, transcripts, latency and eval scores through the API.

### Where things run during development

| Piece | Where |
|-------|-------|
| Agent | Laptop; LiveKit console mode (local mic/speakers) until the telephony step |
| Tools API, Postgres (Redis in V1) | Docker Compose on the laptop; agent calls the API on `localhost` |
| LiveKit, Twilio, Deepgram, Gemini | Their cloud services, free tiers |

## Decisions

Status: **decided** = chosen; **proposed** = suggested, not yet confirmed; **open** = still to decide.

| Decision | Choice | Status |
|----------|--------|--------|
| Target | End product (MVP → V1 → Stretch), built tier by tier | decided |
| Cost approach | Free tiers only until the public demo; pay only for the demo month | decided |
| STT | Deepgram (`livekit-agents[deepgram]`) | decided |
| LLM | Google Gemini `gemini-3.5-flash-lite` via `livekit-agents[google]`, free tier from Google AI Studio (`GOOGLE_API_KEY`). OpenAI is the switchable alternative: `LLM_PROVIDER=openai` uses `gpt-6-luna` (the newest small OpenAI tier and the cheapest current one: $0.10 / $0.50 per 1M input / output tokens on LiveKit's price list, vs $0.75 / $4.50 for `gpt-5.4-mini`; step up to `gpt-6.1-terra` if its tool calls prove unreliable) through the Responses API (`livekit-agents[openai]`, `OPENAI_API_KEY`, paid), with reasoning effort `low` (`OPENAI_REASONING_EFFORT`). `none` was tried to remove pauses (a browser test call on `low` had one 3.75 s pause before Luna called a tool; other turns took 0.3–0.9 s) but broke tool use: replaying the opening of a booking call, Luna on `none` called `end_call` right after asking for the caller's name, or called `find_patient` with empty arguments, in 4 of 4 runs with either prompt; on `low` it was correct in 4 of 4. A receptionist that hangs up is worse than one that pauses, so pauses are covered by fillers instead. `LLM_MODEL` overrides either default. The choice is made only in `build_llm` (`main.py`); everything else sees LiveKit's common `llm.LLM`. | decided |
| TTS | Deepgram Aura, voice `aura-2-andromeda-en` (same provider and key as STT). Configurable with `TTS_VOICE`. | proposed |
| VAD / turn detection | Silero VAD + LiveKit `inference.TurnDetector` (the older `turn_detector` plugin is deprecated in LiveKit Agents 1.9) | decided |
| Hosting – Postgres | Supabase free tier, session pooler in AWS `us-east-1` (Virginia), next to LiveKit's `us-east` agent region. `DATABASE_URL` without the password plus `DB_PASSWORD`. Local Docker stays for tests and offline work. Measured from the developer's laptop in Pakistan: ~220 ms per query round trip, ~0.85 s per API request, ~3.8 s for the first (new connection), so run the API near the database rather than on the laptop. | decided |
| Hosting – API | Render free web service, `virginia`, Docker (`api/Dockerfile`, `render.yaml`), next to Supabase and the agent. Migrations run on container start (no pre-deploy step on the free plan). Sleeps after ~15 min idle: wake or ping it before test calls. See `docs/deployment.md`. | decided |
| Hosting – agent | LiveKit Cloud agent hosting, `us-east` (Ashburn), root `Dockerfile`. No model download step: the VAD and local turn-detector weights ship inside their Python packages, and the hosted turn detector is used on LiveKit Cloud | decided |
| Hosting – Redis, worker | Open (V1) | open |
| Agent → API auth | One shared secret, `TOOLS_API_KEY`, as a Bearer token on every route except `/health`; compared in constant time; the API refuses to start in production without it. Enough while the agent is the only client; the V1 dashboard will need per-user auth. | decided |
| Hosting – dashboard | Open (V1) | open |
| Development without a phone | LiveKit console mode (local microphone/speakers) until telephony step | decided |
| Phone number | LiveKit-rented US local number (free on Build, 50 inbound min/month), dispatch rule in `infra/livekit/dispatch-rule.json`, agent dispatched explicitly as `clinic-receptionist`. No Twilio for the MVP: a Twilio trial only accepts verified callers, and the agent code is identical either way. Twilio SIP trunk later for outbound (Stretch) or more minutes. WhatsApp calling (free for callers in Pakistan) planned as a second channel via LiveKit's WhatsApp connector. Setup: `docs/telephony.md`. | decided |
| Clinic setup | 2 doctors, 30-minute slots, Mon–Fri 09:00–17:00 (last slot starts 16:30), time zone `America/New_York` (US Eastern, with daylight saving) to match the US phone number and US callers; changed from `Asia/Karachi` after a US caller asked for "4 PM today" when it was already evening in Karachi. Slots stored in UTC, spoken in clinic local time. | decided |
| Caller identification | Exact date-of-birth match + fuzzy name match using Postgres `pg_trgm` similarity (enable the extension in the first migration). Similarity threshold to be tuned against seed data. | decided |
| Languages | English for MVP; Urdu/Arabic only if picked as Stretch | open |
| Monthly budget cap | $0 during development; demo-month cap open | open |
| Identification fallback / handoff target | `take_message` for MVP; V1 handoff target open | open |
| Stretch items (pick 1–2) | – | open |

## Free-tier plan and limits

Figures are as reported in Oct–Nov 2026; verify in each provider's console before relying on them.

| Service | Free allowance | Limit that matters |
|---------|----------------|--------------------|
| Gemini Flash-Lite | ~10 requests/min, ~500 requests/day per project | A booking call uses ~15–20 LLM requests (each turn + each tool call), so ~25 test calls/day. Flash is ~20 requests/day (about one call), so don't use it on the free tier. Free-tier prompts may be used by Google; fine because all data is fake. |
| Deepgram | $200 sign-up credit | Covers STT + TTS for development. Expiry terms unclear. |
| LiveKit Cloud (Build) | 1,000 agent session minutes/month, 5 concurrent sessions | Hard cap, no overage. |
| Twilio trial | Trial credit | Inbound calls only from up to 5 verified numbers, so strangers cannot call. Must upgrade for the public demo. |

Consequences:

- Rate-limit (429) errors from Gemini can happen mid-call on the free tier. The V1 "tools API times out" handling (retry once, then offer a callback) should also cover LLM errors.
- V1 LLM-judge evals in CI share the same daily Gemini quota. Run them only on `main` or cap the number of cases, or use a paid key for CI.
- Before the public demo: paid Gemini key, upgraded Twilio account. Set the demo-month budget cap then.

## Trade-offs

- **Pipeline vs realtime model:** a modular STT → LLM → TTS pipeline instead of a speech-to-speech realtime model. It exposes per-stage latency (`llm_ttft_ms`, `tts_ttfb_ms`), lets each provider be swapped independently, and matches the project's goal of showing real-time voice pipeline skills. Cost: more moving parts and usually higher end-to-end latency than a realtime model.
- **Safety rules in code, not in the prompt:** a prompt is a request the LLM may ignore; code is a guarantee. The end-to-end test with Gemini Flash-Lite caught it booking as soon as the caller picked a time, despite the prompt saying to confirm first. So the agent enforces, in `tools/actions.py`: bookings use the patient verified in this call (the LLM can't name another patient); only slots offered in this call can be booked; identification attempts are capped; and booking is two-step: the first `book_appointment` call only returns a read-back, and a second call for the same slot books it only after the caller has spoken again (counted from the conversation, so it works for voice and text).
- **Ending the call: measured, plus a safety net.** Deciding that a conversation is over needs language understanding, so unlike the guards above it can't be fully enforced in code. Three layers: (1) a prompt that doesn't contradict the tool: "never say goodbye yourself" clashed with `end_call` asking the model to say goodbye, and Gemini Flash-Lite returned empty responses; (2) a repeated real-LLM test that replays the real call where the agent said goodbye but didn't hang up: 2 of 3 runs hung up before the fix, 10 of 10 after; (3) a code safety net (`silence.py`): 8 s of caller silence gets "Are you still there?", another 8 s gets a fixed goodbye and a hang-up, with no LLM call, so it works even when the LLM is failing. The deployed test round found two problems: 15 s felt far too long when a caller is silent from the start, and the goodbye never came. LiveKit reports a caller as "away" only once, so after the check-in the safety net must call `session.reset_away_timer()` to restart the countdown. The unit test's fake session had emitted "away" twice and hid this, so a regression test now runs LiveKit's real `AgentSession` (no audio or network). On a phone line the caller hanging up also ends the session.
- **Staying on topic: measured.** In a deployed test call the caller asked for Python code and the agent answered ("I can help with general Python code") and listed operators. Like ending a call, judging what is "about the clinic" needs language understanding, so it's a prompt rule (only appointments, messages, hours and doctors; decline everything else, not even partly, and offer clinic help) checked by a repeated real-LLM test that replays that call and asks LiveKit's LLM judge whether the reply declined and redirected: 0 of 5 before the rule, 5 of 5 after.
- **English only: measured.** Asked to switch language, the agent replied in Spanish and then Urdu, and the audio came out garbled: the voice (Deepgram Aura, an English voice) and speech-to-text (`en-US`) are English-only; only the LLM is multilingual. Deepgram's speech-to-text does support Urdu, but Aura-2's voices don't, so serving Urdu would need another voice provider and per-language fixed phrases. Until then a prompt rule keeps the agent in English and offers a staff callback, checked by a repeated real-LLM test replaying that call (Spanish and Urdu requests, LLM judge): 2 of 6 before, 6 of 6 after.
- **Sounding human while it works.** In a browser test call the caller sat through about 6 s of silence during a slot lookup and asked "Hello? Anyone there?". A receptionist fills those moments, so three layers: (1) the prompt asks for brief acknowledgements ("Sure.", "Got it.") and a short line before each lookup, spoken in the same reply as the tool call, so it costs no extra time and sounds different each time; (2) when the LLM calls `find_patient` or `list_available_slots` without saying anything, `llm_node` adds a fixed, rotated filler and flushes it to text-to-speech while the tool runs (fixed text: no extra LLM call, works when the LLM struggles); (3) a tool still running after 2.5 s gets one "Still looking into that, thanks for bearing with me.". Fillers are limited to read-only lookups: a caller who interrupts a filler also cuts off the reply after it, and a booking or message must be confirmed out loud. The "still looking" line can't be interrupted for the same reason and stays out of the chat history so the LLM doesn't repeat it. Not covered: the time before the LLM decides to call a tool. LiveKit's "fast pre-response" (a second, smaller model speaking instantly every turn) would cover it but doubles LLM requests; turning reasoning off would have been the cheaper fix but broke tool use (see the LLM decision), so latency logging should show how often these pauses happen before paying for that.
- **Free-tier rate limit:** `gemini-3.5-flash-lite` allows 15 requests/minute on the free tier. One lively call can use 10+ (a request per turn plus one per tool call), so two concurrent calls would hit it. Real-LLM tests must be spaced out; the demo and load tests need a paid key.
- **Idempotency keys:** a retried request (tools API timeout, network blip) must not create a second booking or cancel twice. Each key is stored in an `idempotency_keys` table with the operation, a hash of the request and the id of the resource it produced, so book, cancel and reschedule all use one mechanism; a retry returns that resource, and a key reused for a different request is rejected. Storing a reference (not a serialised HTTP response) keeps persistence independent of the API format. Keys are generated in agent code (deterministic from the call's session id + operation + target, e.g. `<session>:book:<slot>`), never by the LLM, so a retry reuses the same key. The partial unique index on `appointments(slot_id) WHERE status = 'booked'` separately guarantees no double-booking between two different callers.
