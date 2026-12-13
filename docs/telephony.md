# Telephony setup (LiveKit phone number)

A caller dials a LiveKit-rented US number. LiveKit's **dispatch rule** creates one room per call and dispatches our agent (`clinic-receptionist`) into it. No Twilio and no SIP trunk are needed for a LiveKit number.

```
Caller ──► LiveKit US number ──► dispatch rule (room "call-…") ──► agent clinic-receptionist
                                                                     │
                                                         tools API (localhost while developing)
```

The agent runs on your laptop in `dev` mode. It connects *out* to LiveKit Cloud, so the tools API can stay on `localhost`.

## One-time setup

1. **LiveKit Cloud project.** Sign up at https://cloud.livekit.io, create a project, then Settings → API keys. Put the three values in `.env`:

   ```
   LIVEKIT_URL=wss://<your-project>.livekit.cloud
   LIVEKIT_API_KEY=...
   LIVEKIT_API_SECRET=...
   ```

2. **LiveKit CLI** (`lk`), then log in to the project:

   ```bash
   brew install livekit-cli
   lk cloud auth
   ```

3. **Rent the free US number.** Dashboard: Telephony → Phone Numbers → Rent a number → pick an area code → Confirm. Or with the CLI:

   ```bash
   lk number search --country-code US --area-code 415
   lk number purchase --numbers +1415XXXXXXX
   ```

4. **Create the dispatch rule** from the file in this repo:

   ```bash
   lk sip dispatch create infra/livekit/dispatch-rule.json
   ```

   It makes one room per caller (prefix `call-`) and dispatches the agent named `clinic-receptionist`. That name must match `AGENT_NAME` in settings (default `clinic-receptionist`).

5. **Attach the rule to the number.** Dashboard: Phone Numbers → the number's ⋮ → Assign dispatch rule. Or:

   ```bash
   lk number list
   lk sip dispatch list
   lk number update --id <PHONE_NUMBER_ID> --sip-dispatch-rule-id <DISPATCH_RULE_ID>
   ```

   New or changed rules take a few seconds to propagate.

## Taking a call

```bash
docker compose up -d postgres
uv run uvicorn clinic_api.main:app --reload            # terminal 1
uv run python -m clinic_agent.main dev                  # terminal 2
```

Call the number. The agent reads the caller's number from the SIP participant (`sip.phoneNumber`) and stores it on the call record, and offers it as the default callback number for messages. When the caller hangs up, the session closes and the call outcome is saved.

## Free testing without dialling the number

Calling a US number from outside the US costs money. To test the same LiveKit Cloud path (dispatch by agent name, the `dev` agent, real-time audio) for free, join from the browser instead of a phone:

```bash
uv run python -m clinic_agent.main dev                  # keep it running (API running too)

# in another terminal, from the repo root: sign the token with the project's API key from .env
export $(grep -E '^LIVEKIT_(URL|API_KEY|API_SECRET)=' .env | xargs)
lk token create --url "$LIVEKIT_URL" --api-key "$LIVEKIT_API_KEY" --api-secret "$LIVEKIT_API_SECRET" \
  --join --room "test-$(date +%s)" --identity me \
  --agent clinic-receptionist --valid-for 30m --open meet
```

Passing the keys explicitly matters if you logged the CLI in with `lk cloud auth --user-auth` (beta): in that mode `lk room list` and token-backed joins were rejected with 401 Unauthorized, and Meet just showed "Disconnected".

LiveKit Meet opens in the browser with the agent dispatched into the room; talk to it through the browser's microphone. It skips only the phone network itself, so the caller's number is unknown (`calls.from_number` stays empty) and messages need a callback number spoken. These calls use agent session minutes (1,000/month on Build), not the 50 phone minutes.

## Limits (Build plan, as of Dec 2026)

- 1 free US local number, **50 free inbound minutes / month**: keep developing in console mode, which uses no minutes.
- Inbound only; outbound calls need a SIP provider such as Twilio (Stretch: no-show follow-ups).
- Up to 5 concurrent agent sessions; Gemini's free tier (15 requests/min) limits concurrency first.
- Room names contain the caller's number, so they appear in LiveKit logs. Fine for this demo (fake data), worth knowing.
- With LiveKit keys set, the turn detector uses LiveKit's hosted model (free allowance for locally run agents); without keys it uses the local model.
