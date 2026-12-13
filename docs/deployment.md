# Deployment

Everything runs in the US East area, close to the callers and to each other:

| Piece | Where | Plan |
|---|---|---|
| Phone number + call routing | LiveKit Cloud | Build (free): 1 number, 50 inbound min/month |
| Voice agent | LiveKit Cloud agent hosting, `us-east` (Ashburn, Virginia) | Build (free): 1 agent, 1,000 session min/month, 5 concurrent calls, no cold-start prevention |
| Tools API | Render web service, `virginia` | Free: sleeps after ~15 min idle |
| Postgres | Supabase, `us-east-1` session pooler | Free |
| Speech + LLM | Deepgram, OpenAI (or Gemini) | Their free tier / pay as you go |

The agent and the API share one secret, `TOOLS_API_KEY`, sent as `Authorization: Bearer <key>`. The API refuses to start in production without it. `/health` stays open for Render's health check.

## Architecture

```mermaid
flowchart TB
  caller["Caller<br/>phone or browser"]

  subgraph lk["LiveKit Cloud · us-east, Ashburn"]
    room["Number + room<br/>live audio both ways"]
    agent["Voice agent<br/>VAD, turns, tools"]
  end

  providers["Deepgram + OpenAI<br/>speech and language"]
  api["Tools API<br/>Render, Virginia"]
  db[("Postgres<br/>Supabase, us-east-1")]

  caller <-->|"phone network (SIP) or WebRTC"| room
  room <-->|"dispatch to clinic-receptionist"| agent
  agent <-->|"WebSocket streams"| providers
  agent -->|"HTTPS + Bearer TOOLS_API_KEY"| api
  api <-->|"psycopg over TLS"| db
```

The voice agent is the hub: it is the only piece that talks to everything else.

| Connection | How | What travels |
|---|---|---|
| Caller → LiveKit | Phone: phone network → LiveKit SIP (the rented number). Browser: WebRTC (LiveKit Meet) | Live audio, both ways |
| Room → agent | The dispatch rule sends each new `call-…` room to `clinic-receptionist`, which joins as a participant | Caller audio in, agent voice out, the caller's number (`sip.phoneNumber`) |
| Agent ↔ Deepgram | WebSocket streams | Speech-to-text: audio up, words back. Text-to-speech: reply text up, audio back |
| Agent ↔ OpenAI | Responses API over WebSocket | The conversation so far up, Luna's reply or tool call back |
| Agent → tools API | HTTPS, `Authorization: Bearer <TOOLS_API_KEY>`, 3 s timeout, safe reads retried once | Tool calls (patient, slots, booking, message), the call record, each turn's latency |
| API ↔ Postgres | psycopg over TLS to Supabase's session pooler | SQL |

Each service holds only its own secrets: the agent (on LiveKit Cloud) has the Deepgram, OpenAI and Google keys, `TOOLS_API_KEY` and the API's URL; the API (on Render) has the database URL and password and `TOOLS_API_KEY`. The API has no LLM keys and the agent has no database password.

One turn of a call: the caller speaks → LiveKit carries the audio to the agent → Silero hears speech, Deepgram turns it into text → the turn detector decides the caller has finished → Luna replies, or calls a tool (HTTPS to Render, which queries Supabase) → Deepgram speaks the reply → LiveKit carries it back. Everything after the caller's own connection stays in the Virginia area.

## 1. Push the code

Render builds from GitHub, so push the commit you want to deploy.

## 2. Tools API on Render

1. Render dashboard → **New** → **Blueprint** → pick this repository. Render reads `render.yaml`: one Docker web service, `virginia`, free plan, health check `/health`.

   Use Blueprint, not **New → Web Service**: a plain web service ignores `render.yaml` and builds the root `Dockerfile`, which is the *agent's* image (the deploy then fails with `ws_url is required, or set LIVEKIT_URL`). If that happened, set **Settings → Build & Deploy → Dockerfile Path** to `./api/Dockerfile` with build context `.`, and add the environment variables from `render.yaml` by hand.
2. Render asks for the three secrets (`sync: false`, so they never come from git):
   - `DATABASE_URL`: the Supabase session pooler URL **without** the password, with `?sslmode=require` (same as in `.env`).
   - `DB_PASSWORD`: from `.env`.
   - `TOOLS_API_KEY`: from `.env`. Copy it without printing it: `grep '^TOOLS_API_KEY=' .env | cut -d= -f2- | pbcopy`
3. Deploy. On start the container runs `alembic upgrade head` (already-applied migrations are skipped), then uvicorn.
4. Check it (use your service URL):

   ```bash
   curl https://<your-service>.onrender.com/health
   ```

   ```bash
   curl -H "Authorization: Bearer $(grep '^TOOLS_API_KEY=' .env | cut -d= -f2-)" https://<your-service>.onrender.com/providers
   ```

   Expect `{"status":"ok"}`, then the two doctors. Without the header, `/providers` returns 401.

**Keeping it awake (recommended before a test round).** A free Render service sleeps after about 15 minutes idle and takes up to a minute to wake. The agent waits 3 s for the API, so the first lookup after a quiet spell can fail. Either open `/health` a minute before calling, or have a free cron service (for example cron-job.org) request `/health` every 10 minutes. One always-on service fits in Render's 750 free instance hours a month.

## 3. Voice agent on LiveKit Cloud

1. Write the agent's secrets file (only what the agent needs; LiveKit injects its own `LIVEKIT_*` values):

   ```bash
   python3 infra/livekit/agent_secrets.py https://<your-service>.onrender.com
   ```

2. From the repo root, create and deploy the agent. The root `Dockerfile` is the agent's image; the build runs on LiveKit's build service.

   Load only the LiveKit values into the shell (sourcing all of `.env` breaks if a password contains shell characters such as `&` or `|`, and the shell doesn't need the other secrets):

   ```bash
   export $(grep -E '^LIVEKIT_(URL|API_KEY|API_SECRET)=' .env | xargs)
   ```

   ```bash
   lk agent create --region us-east --secrets-file .env.agent --url "$LIVEKIT_URL" --api-key "$LIVEKIT_API_KEY" --api-secret "$LIVEKIT_API_SECRET" .
   ```

   This writes `livekit.toml` (project subdomain and agent id, no secrets). Commit it so later deploys target the same agent.

3. Watch it start:

   ```bash
   lk agent status
   ```

   ```bash
   lk agent logs
   ```

4. **Stop the local agent** (`dev` mode) if it's running. Both register as `clinic-receptionist`, and a call could be sent to either.

Later changes: `lk agent deploy` (code) and `lk agent update-secrets --secrets-file .env.agent` (secrets; restarts the agent).

## 4. Test round

1. Note the start time in UTC, so the latency report covers only these calls: `date -u +%Y-%m-%dT%H:%M:%SZ`
2. Wake the API (open `/health`), then call the number, or join from the browser for free:

   ```bash
   lk token create --url "$LIVEKIT_URL" --api-key "$LIVEKIT_API_KEY" --api-secret "$LIVEKIT_API_SECRET" --join --room "test-$(date +%s)" --identity me --agent clinic-receptionist --valid-for 30m --open meet
   ```

3. After the calls, the latency report (replace the time):

   ```bash
   curl -H "Authorization: Bearer $(grep '^TOOLS_API_KEY=' .env | cut -d= -f2-)" "https://<your-service>.onrender.com/reports/latency?since=2026-12-14T15:00:00Z"
   ```

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Agent says it can't reach the system; API logs show 401 | `TOOLS_API_KEY` differs between Render and `.env.agent` |
| Agent logs show connection errors to the API | `API_BASE_URL` in `.env.agent` is wrong; rerun step 3.1 and `lk agent update-secrets` |
| First lookup of the day fails, later ones work | Render was asleep; wake it first or keep it awake |
| API won't start: `TOOLS_API_KEY must be set in production` | The secret is missing on Render |
| Call never gets an agent | Agent not running (`lk agent status`), or the dispatch rule's agent name differs from `clinic-receptionist` |
