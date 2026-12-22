"""Builds the Claude Desktop extension (.mcpb) for this hub: the bridge script plus a manifest with
this hub's address and the paired computer's key filled in, so installing is one click."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
VERSION = "1.0.0"


def build(hub_url: str, key: str) -> bytes:
    manifest = {
        "manifest_version": "0.3",
        "name": "buzzard",
        "display_name": "Buzzard game show",
        "version": VERSION,
        "description": "Write games for your Buzzard family game-show buzzer and run it from Claude.",
        "long_description": "Connects Claude Desktop to your Buzzard hub on the home network: write and save "
                            "Jeopardy-style games, set players and pictures, run the game, check scores.",
        "author": {"name": "Buzzard", "url": "https://github.com/jafeather/buzzard"},
        "repository": {"type": "git", "url": "https://github.com/jafeather/buzzard"},
        "icon": "icon.png",
        "server": {
            "type": "node",
            "entry_point": "server/index.js",
            "mcp_config": {
                "command": "node",
                "args": ["${__dirname}/server/index.js"],
                "env": {"BUZZARD_URL": "${user_config.hub_url}", "BUZZARD_KEY": "${user_config.key}"},
            },
        },
        "user_config": {
            "hub_url": {"type": "string", "title": "Hub address",
                        "description": "Your Buzzard hub on the home network", "required": True,
                        "default": hub_url},
            "key": {"type": "string", "title": "AI key",
                    "description": "This computer's key from the hub's Connect page (remove it on the settings page)",
                    "required": True, "sensitive": True, "default": key},
        },
        "compatibility": {"platforms": ["darwin", "win32", "linux"], "runtimes": {"node": ">=18.0.0"}},
        "keywords": ["game", "trivia", "jeopardy", "family"],
        "license": "MIT",
        "prompts": [{"name": "write_game", "description": "Write a Buzzard game and save it to the hub",
                     "text": "Write a Buzzard game: ask me for topics, ages and difficulty, then save it."}],
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        z.write(HERE / "extension" / "server.js", "server/index.js")
        z.writestr("icon.png", _icon())
    return out.getvalue()


def _icon() -> bytes:
    from PIL import Image
    img = Image.open(HERE / "static" / "img" / "mascot.webp").convert("RGBA")
    img.thumbnail((512, 512))
    canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    canvas.paste(img, ((512 - img.width) // 2, (512 - img.height) // 2), img)
    b = io.BytesIO()
    canvas.save(b, "PNG")
    return b.getvalue()
