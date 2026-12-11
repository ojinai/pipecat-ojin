"""Write a one-hour link that joins your example room from meet.livekit.io.

Run it from this directory (it reads the same ``.env`` as the bot) and open the link
it writes. The link carries a token for your room, so it goes to a private file,
never to the terminal:

    python join_link.py                 # writes join-link.txt (owner-only)
    open "$(cat join-link.txt)"         # macOS; xdg-open on Linux
"""

import os
import pathlib
from datetime import timedelta
from urllib.parse import urlencode

from dotenv import load_dotenv
from livekit import api as livekit_api

load_dotenv(override=True)

OUT = pathlib.Path("join-link.txt")


def main() -> None:
    """Mint a token for a participant called ``me`` and write the join link."""
    url = os.environ["LIVEKIT_URL"]
    room = os.getenv("LIVEKIT_ROOM_NAME") or "ojin-demo"
    token = (
        livekit_api.AccessToken(
            os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"]
        )
        .with_identity("me")
        .with_grants(livekit_api.VideoGrants(room_join=True, room=room))
        .with_ttl(timedelta(hours=1))
        .to_jwt()
    )
    query = urlencode({"liveKitUrl": url, "token": token})
    OUT.touch(mode=0o600)
    OUT.write_text(f"https://meet.livekit.io/custom?{query}\n")
    print(f"Wrote {OUT} for room {room!r}. Open the link in your browser.")


if __name__ == "__main__":
    main()
