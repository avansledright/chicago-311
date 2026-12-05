#!/usr/bin/env bash
# Build the Claude desktop app artifacts into dist/:
#   chicago-311-<version>.mcpb   one-click desktop extension (MCP server)
#   chicago-311-skill.zip        the skill, for Settings > Capabilities > Skills
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(python3 -c "import json;print(json.load(open('$ROOT/desktop/manifest.json'))['version'])")"
BUILD="$(mktemp -d)"; trap 'rm -rf "$BUILD"' EXIT
mkdir -p "$ROOT/dist" "$BUILD/bundle" "$BUILD/skill"

cp "$ROOT/desktop/manifest.json" "$ROOT/LICENSE" "$BUILD/bundle/"
cp "$ROOT/server/pyproject.toml" "$ROOT/server/uv.lock" "$BUILD/bundle/"
cp -r "$ROOT/server/chi311_mcp" "$BUILD/bundle/"
find "$BUILD/bundle" -name __pycache__ -prune -exec rm -rf {} +
[ -f "$ROOT/desktop/icon.png" ] && cp "$ROOT/desktop/icon.png" "$BUILD/bundle/"

npx -y @anthropic-ai/mcpb validate "$BUILD/bundle/manifest.json"
npx -y @anthropic-ai/mcpb pack "$BUILD/bundle" "$ROOT/dist/chicago-311-$VERSION.mcpb"

cp -r "$ROOT/skills/chicago-311" "$BUILD/skill/"
(cd "$BUILD/skill" && rm -f "$ROOT/dist/chicago-311-skill.zip" && zip -qr "$ROOT/dist/chicago-311-skill.zip" chicago-311)
ls -l "$ROOT/dist"
