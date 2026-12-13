# agent/

LiveKit Agents (Python) voice receptionist: Silero VAD → Deepgram STT → LiveKit turn detector → Gemini or OpenAI → Deepgram TTS. It talks to the tools API over HTTP and never touches the database.

## Layers

```
clinic_agent/
  main.py            entrypoint: voice pipeline, call record start/end      (LiveKit)
  agent.py           Receptionist(Agent): LLM tools as thin delegations      (LiveKit)
  tools/actions.py   what each tool does + safety guards                     (plain Python)
  clients/tools_api  typed HTTP client for the tools API, timeouts, retries  (httpx)
  state.py           per-call memory: verified patient, offered slots, ...
  prompts/           system prompt and greeting, built per call
  speech.py          dates/times as natural spoken text
  silence.py         caller-silence policy: check in once, then hang up
  fillers.py         phrase rotation and the slow-tool reminder
  turns.py           per-turn transcript + latency, queued to the API in order
  telephony.py       caller/dialled numbers from the SIP participant
  config.py          settings and API keys from .env
  outbound/          (Stretch) no-show follow-up calls
```

Only `main.py` and `agent.py` import LiveKit; `tests/test_architecture.py` enforces it. The agent and the API share an HTTP contract, never code, so `clients/tools_api.py` has its own copy of the response models.

## Safety guards (enforced in code, not the prompt)

| Guard | Why |
|-------|-----|
| Bookings use the patient verified in this call; the LLM only passes a `slot_id` | A caller can't talk the LLM into booking for, or probing, another patient |
| Only slots offered in this call can be booked | A hallucinated slot id is refused |
| Booking is two-step: read back first, book on a later caller turn | Explicit confirmation is guaranteed. The end-to-end test caught Gemini booking without it when this was only a prompt rule |
| Identification is capped at 2 failed attempts | Then the agent offers to take a message |
| Idempotency key `<session>:book:<slot>` built in code | A retried booking returns the same appointment |
| Reads and bookings retried once on timeout; messages never | Only safe-to-repeat requests are retried |
| Caller silent for 8 s: "Are you still there?"; silent another 8 s: fixed goodbye, then hang up (`silence.py`, no LLM call) | Ends the call even if the LLM forgets `end_call` or the LLM is failing; covers the spec's "long silence" scenario |
| A lookup started without speaking gets a fixed filler ("Let me check that for you.", rotated) flushed to speech at once (`llm_node`); a tool still running after 2.5 s gets "Still looking into that, thanks for bearing with me." once | The caller never sits in silence while the agent works. The prompt asks the LLM to say its own short line first; the code covers the times it doesn't |

## Run it locally

Needs the tools API running (see `api/README.md`) and `DEEPGRAM_API_KEY` in `.env`, plus the key for the chosen LLM: `GOOGLE_API_KEY` (default) or, with `LLM_PROVIDER=openai`, `OPENAI_API_KEY`.

```bash
uv run python -m clinic_agent.main download-files   # once: VAD + turn-detector weights
uv run python -m clinic_agent.main console          # talk through your mic; Ctrl+T toggles text mode
uv run python -m clinic_agent.main dev              # real phone calls via LiveKit Cloud (see docs/telephony.md)
```

Try: "I'd like to book an appointment" → "Sarah Khan, 3rd of March 1992" → "Thursday afternoon with Dr. Carter" → pick a time → "yes".

## Tests

```bash
uv run pytest tests/agent          # client (real API in-process), actions (fake API), speech
uv run pytest -m llm               # full conversation with the real LLM from LLM_PROVIDER (spends quota; output varies)
```
