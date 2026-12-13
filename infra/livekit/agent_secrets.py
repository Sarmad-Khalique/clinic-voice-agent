"""Write .env.agent: only the secrets the deployed agent needs, taken from .env.

    python3 infra/livekit/agent_secrets.py https://<your-api>.onrender.com

Leaves out LIVEKIT_* (LiveKit Cloud injects its own and refuses them) and database settings
(the agent never touches the database). Prints key names only, never values.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AGENT_KEYS = (
    "DEEPGRAM_API_KEY",
    "OPENAI_API_KEY",
    "GOOGLE_API_KEY",
    "LLM_PROVIDER",
    "LLM_MODEL",
    "OPENAI_REASONING_EFFORT",
    "TOOLS_API_KEY",
    "CLINIC_NAME",
    "CLINIC_TIMEZONE",
)


def read_env(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]  # quoted in .env, e.g. a value with shell characters
            values[key.strip()] = value
    return values


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        sys.exit("usage: agent_secrets.py https://<your-api>.onrender.com")
    env = read_env(ROOT / ".env")
    secrets = {key: env[key] for key in AGENT_KEYS if env.get(key)}
    secrets["API_BASE_URL"] = sys.argv[1].rstrip("/")
    secrets["APP_ENV"] = "production"
    for required in ("DEEPGRAM_API_KEY", "TOOLS_API_KEY"):
        if required not in secrets:
            sys.exit(f"{required} is missing from .env")
    out = ROOT / ".env.agent"
    out.write_text("".join(f"{key}={value}\n" for key, value in secrets.items()))
    print(f"wrote {out.name}: {', '.join(secrets)}")


if __name__ == "__main__":
    main()
