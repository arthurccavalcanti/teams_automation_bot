#!/usr/bin/env python3
"""Build Microsoft Teams app package (.zip)"""

from __future__ import annotations

import json
import os
import sys
import zipfile
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "deploy" / "teams"
OUT_DIR = ROOT / "dist"
OUT_ZIP = OUT_DIR / "teams-app.zip"

# Para mudar ícones, substituir deploy/teams/color.png e deploy/teams/outline.png

def main() -> int:
    load_dotenv(ROOT / ".env")
    app_id = (os.getenv("MICROSOFT_APP_ID") or "").strip()
    if not app_id:
        print("MICROSOFT_APP_ID é obrigatório", file=sys.stderr)
        return 1

    color = ASSETS / "color.png"
    outline = ASSETS / "outline.png"
    for path in (color, outline):
        if not path.is_file():
            print(f"Missing icon: {path}", file=sys.stderr)
            return 1

    manifest = {
        "$schema": "https://developer.microsoft.com/en-us/json-schemas/teams/v1.17/MicrosoftTeams.schema.json",
        "manifestVersion": "1.17",
        "version": "1.0.0",
        "id": app_id,
        "developer": {
            "name": "Teams Automation Bot",
            "websiteUrl": "https://localhost",
            "privacyUrl": "https://localhost/privacy",
            "termsOfUseUrl": "https://localhost/terms",
        },
        "name": {"short": "Teams Bot", "full": "Teams Automation Bot"},
        "description": {
            "short": "Documentation pipeline bot",
            "full": "Teams bot for documentation pipeline and Q&A.",
        },
        "icons": {"color": "color.png", "outline": "outline.png"},
        "accentColor": "#FFFFFF",
        "bots": [
            {
                "botId": app_id,
                "scopes": ["personal", "team", "groupchat"],
                "supportsFiles": False,
                "isNotificationOnly": False,
            }
        ],
        "permissions": ["identity", "messageTeamMembers"],
        "validDomains": [],
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT_ZIP, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        zf.write(color, "color.png")
        zf.write(outline, "outline.png")

    print(f"Wrote {OUT_ZIP}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
