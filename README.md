# Smart Trim for DaVinci Resolve

A DaVinci Resolve script that automatically detects and removes silence from your timeline. Built for content creators who want tight, jump-cut style edits without manually scrubbing through footage.

## Requirements

- **DaVinci Resolve Studio** (free version does not support scripting)
- **macOS**
- **ffmpeg** — the script auto-detects it from your PATH or common install locations
  - Install via Homebrew: `brew install ffmpeg`

## Installation

1. Clone or download this repo
2. Run the install script:

```bash
chmod +x install.sh
./install.sh
```

This creates a symlink from the repo into Resolve's Scripts/Utility folder. You only need to do this once — any changes to `smart_trim.py` will be picked up automatically.

3. Open DaVinci Resolve
4. Go to **Workspace > Scripts > Utility > smart_trim**

## How to Use

### Step 1: Set up your timeline

- Drag your footage onto a timeline in Resolve
- **Important:** Match your project frame rate to your source footage frame rate. When Resolve asks "Change timeline frame rate to match clip?" say **Yes**. This avoids frame count mismatches during the cut process.

### Step 2: Detect silence

Click **Detect Silence** to analyze the audio. The tool will report how many segments it found and how much time would be saved.

### Step 3: Preview (recommended)

Click **Preview Markers** to place red markers on your timeline showing exactly where silence would be removed. Scroll through and check that the cuts look right before committing.

- If too many pauses are being kept, lower the **Min Silence** value
- If speech is getting cut, lower the **Silence Threshold** (more negative = more conservative)
- Click **Clear Preview** to remove the markers and try different settings

### Step 4: Apply cuts

When you're happy with the preview, click **Apply Cuts**. This creates a **new timeline** with the silence removed. Your original timeline is never modified.

## Settings

### Silence Threshold (dB)

The volume level below which audio is considered silence.

| Value | Behavior |
|-------|----------|
| -50 | Very conservative — only dead silence gets cut |
| -40 | **Good default** — catches pauses but not speech |
| -35 | More aggressive — may catch quiet trailing words |
| -30 | Very aggressive — only clear speech is kept |

**How to calibrate:** Go to the Fairlight page in Resolve. Play your video and watch the audio meters. Note the level during your speech (usually -12 to -6 dB) and during pauses (usually -45 to -55 dB). Set the threshold between those two values.

### Min Silence (ms)

How long a pause must last to be removed. Shorter = more cuts.

| Value | Behavior |
|-------|----------|
| 300 ms | Very tight — YouTube jump-cut style |
| 400 ms | Tight but natural |
| 500-600 ms | **Good default** — removes thinking pauses |
| 1000 ms | Only removes long pauses |

**How to calibrate:** Zoom into your audio waveform on the Edit page. Find a pause you'd want to cut and measure it by clicking at the start and end and noting the timecodes.

### Min Keep Duration (ms)

Any non-silent segment shorter than this is treated as noise (mouth clicks, breaths) and gets absorbed into the surrounding silence.

| Value | Behavior |
|-------|----------|
| 0 ms | Disabled — keep every sound, no matter how short |
| 200 ms | Catches most mouth clicks and breaths |
| 300 ms | **Good default** — only real words/phrases are kept |
| 500 ms | Very aggressive — may swallow short words |

**The problem this solves:** Without this setting, a mouth click between two pauses creates two separate silences with a tiny noise blip in between. That blip ends up as a useless 0.1-second clip in your edit. This setting merges those two silences into one clean gap.

## Recommended Starting Settings

| Use Case | Threshold | Min Silence | Min Keep |
|----------|-----------|-------------|----------|
| First time / safe | -40 dB | 600 ms | 300 ms |
| YouTube talking head | -35 dB | 400 ms | 300 ms |
| Tight jump cuts | -35 dB | 300 ms | 200 ms |
| Podcast / interview | -45 dB | 800 ms | 300 ms |

## Workflow Tips

- **Always preview first.** Use Preview Markers to check the cuts before applying.
- **Iterate with detect, not multiple passes.** Each "Detect Silence" re-analyzes from scratch. Tweak settings and re-detect until the preview looks right, then apply once.
- **Your original timeline is safe.** Apply Cuts always creates a new timeline. If you don't like the result, just delete it and try again.
- **Re-run after changing settings.** You need to click Detect Silence again after changing any parameter — the preview and apply buttons use the last detection result.

## Troubleshooting

**"ffmpeg not found" error in the UI**
- Install ffmpeg: `brew install ffmpeg`
- If you installed it a different way, make sure `ffmpeg` and `ffprobe` are on your PATH

**Script doesn't appear in Workspace > Scripts > Utility**
- Re-run `./install.sh` and check for errors
- Make sure you're using DaVinci Resolve Studio, not the free version

**"Could not connect to DaVinci Resolve"**
- Make sure Resolve is running before launching the script
- The scripting API requires DaVinci Resolve Studio (paid version)

**Cuts are the wrong length / timeline duration doesn't match**
- When adding footage to a timeline, Resolve may ask to change the project frame rate. Say **Yes** — the project frame rate should match your source footage
