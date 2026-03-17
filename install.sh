#!/bin/bash
# Install Smart Trim into DaVinci Resolve's Scripts/Utility folder via symlink.
# The script will then appear in Workspace → Scripts → Utility.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
RESOLVE_SCRIPTS="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility"

# Check for ffmpeg
if command -v ffmpeg &> /dev/null; then
    echo "ffmpeg found: $(command -v ffmpeg)"
else
    echo "WARNING: ffmpeg not found. Smart Trim needs it for audio analysis."
    echo "  Install with: brew install ffmpeg"
fi

# Check that Resolve is installed
RESOLVE_SUPPORT="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve"
if [ ! -d "$RESOLVE_SUPPORT" ]; then
    echo "ERROR: DaVinci Resolve does not appear to be installed."
    echo "  Expected: $RESOLVE_SUPPORT"
    exit 1
fi

mkdir -p "$RESOLVE_SCRIPTS"

# Remove old phase 1/2 symlinks if they exist
rm -f "$RESOLVE_SCRIPTS/autocut_phase1.py"
rm -f "$RESOLVE_SCRIPTS/autocut_phase2.py"

ln -sf "$SCRIPT_DIR/smart_trim.py" "$RESOLVE_SCRIPTS/smart_trim.py"

echo ""
echo "Installed: smart_trim.py"
echo "  → $RESOLVE_SCRIPTS/"
echo ""
echo "Open DaVinci Resolve → Workspace → Scripts → Utility → smart_trim"
