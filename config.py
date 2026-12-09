import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

missing = [k for k in ("DISCORD_TOKEN", "DISCORD_CHANNEL_ID", "SHREDUP_REPO") if not os.environ.get(k)]
if missing:
    sys.exit(f"Missing in .env: {', '.join(missing)}")

DISCORD_TOKEN = os.environ["DISCORD_TOKEN"]
CHANNEL_ID = int(os.environ["DISCORD_CHANNEL_ID"])
REPO = str(Path(os.environ["SHREDUP_REPO"]).expanduser().resolve())
