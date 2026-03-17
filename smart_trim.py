#!/usr/bin/env python3
"""
Smart Trim — Silence Detection & Removal for DaVinci Resolve

Analyzes audio from timeline clips, detects silent segments,
and rebuilds the timeline with only the non-silent portions.

Run from: Workspace → Scripts → Utility → smart_trim in DaVinci Resolve Studio
"""

import sys
import os
import subprocess
import shutil
import tempfile


# ---------------------------------------------------------------------------
# Environment setup
# ---------------------------------------------------------------------------

def find_binary(name):
    """Find a binary by checking PATH first, then common macOS locations."""
    path = shutil.which(name)
    if path:
        return path
    for directory in ["/usr/local/bin", "/opt/homebrew/bin", "/usr/bin"]:
        candidate = os.path.join(directory, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


FFMPEG_PATH = find_binary("ffmpeg")
FFPROBE_PATH = find_binary("ffprobe")

# Resolve scripting API setup
RESOLVE_SCRIPT_API = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
RESOLVE_SCRIPT_LIB = "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"

_resolve_api_modules = os.path.join(RESOLVE_SCRIPT_API, "Modules")
if not os.path.isdir(_resolve_api_modules):
    print("[Smart Trim] DaVinci Resolve scripting API not found.")
    print(f"  Expected: {_resolve_api_modules}")
    print("  Is DaVinci Resolve Studio installed?")

sys.path.append(_resolve_api_modules)
os.environ["RESOLVE_SCRIPT_API"] = RESOLVE_SCRIPT_API
os.environ["RESOLVE_SCRIPT_LIB"] = RESOLVE_SCRIPT_LIB

import DaVinciResolveScript as dvr_script


def connect_resolve():
    """Connect to running Resolve instance and return core objects."""
    resolve = dvr_script.scriptapp("Resolve")
    if not resolve:
        return None, None, None, None, None
    fusion = resolve.Fusion()
    pm = resolve.GetProjectManager()
    project = pm.GetCurrentProject()
    media_pool = project.GetMediaPool() if project else None
    return resolve, fusion, pm, project, media_pool


def get_clip_info(project):
    """Get the first clip's source file path and frame info."""
    timeline = project.GetCurrentTimeline()
    if not timeline:
        return None, "No timeline is currently active."

    clips = timeline.GetItemListInTrack("video", 1)
    if not clips:
        return None, "No clips on video track 1."

    clip = clips[0]
    mpi = clip.GetMediaPoolItem()
    if not mpi:
        return None, f"Clip '{clip.GetName()}' has no media pool item."

    file_path = mpi.GetClipProperty("File Path")
    clip_props = mpi.GetClipProperty()
    source_fps_str = clip_props.get("FPS", "")

    try:
        source_fps = float(source_fps_str)
    except (TypeError, ValueError):
        source_fps = 24.0

    # Get source frame count
    source_frames_str = clip_props.get("Frames", "")
    try:
        source_frames = int(source_frames_str)
    except (TypeError, ValueError):
        source_frames = 0

    timeline_fps_str = timeline.GetSetting("timelineFrameRate")
    try:
        timeline_fps = float(timeline_fps_str)
    except (TypeError, ValueError):
        timeline_fps = 24.0

    left_offset = clip.GetLeftOffset()
    clip_start = clip.GetStart()
    clip_end = clip.GetEnd()
    clip_duration = clip_end - clip_start  # in timeline frames

    info = {
        "file_path": file_path,
        "clip": clip,
        "mpi": mpi,
        "clip_name": clip.GetName(),
        "source_fps": source_fps,
        "source_frames": source_frames,
        "timeline_fps": timeline_fps,
        "left_offset": left_offset,
        "clip_start": clip_start,
        "clip_end": clip_end,
        "clip_duration_frames": clip_duration,
        "clip_duration_seconds": clip_duration / timeline_fps,
    }
    return info, None


def get_duration_ms(video_path):
    """Get total duration of media file in milliseconds using ffprobe."""
    if not FFPROBE_PATH:
        return 0
    cmd = [
        FFPROBE_PATH,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        video_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return 0
    try:
        return int(float(result.stdout.strip()) * 1000)
    except (ValueError, AttributeError):
        return 0


def detect_silence(video_path, silence_thresh_db=-40, min_silence_ms=500, min_keep_ms=300):
    """
    Detect non-silent segments using ffmpeg's silencedetect filter.
    Returns list of (start_ms, end_ms) tuples for segments to KEEP.
    No Python audio libraries needed — pure ffmpeg.

    min_keep_ms: Any "keep" segment shorter than this is treated as noise
                 and absorbed into the surrounding silence.
    """
    import re

    total_duration_ms = get_duration_ms(video_path)
    if total_duration_ms == 0:
        return [], 0

    if not FFMPEG_PATH:
        return [], 0

    # Use ffmpeg silencedetect filter — outputs silence_start/silence_end to stderr
    cmd = [
        FFMPEG_PATH,
        "-i", video_path,
        "-af", f"silencedetect=noise={silence_thresh_db}dB:d={min_silence_ms / 1000.0}",
        "-f", "null",
        "-",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)

    # Parse silence_start and silence_end from stderr
    silence_starts = []
    silence_ends = []
    for line in result.stderr.split("\n"):
        match_start = re.search(r"silence_start:\s*([\d.]+)", line)
        match_end = re.search(r"silence_end:\s*([\d.]+)", line)
        if match_start:
            silence_starts.append(float(match_start.group(1)) * 1000)  # to ms
        if match_end:
            silence_ends.append(float(match_end.group(1)) * 1000)

    # Build silent ranges
    silent_ranges = []
    for i in range(len(silence_starts)):
        s_start = silence_starts[i]
        s_end = silence_ends[i] if i < len(silence_ends) else total_duration_ms
        silent_ranges.append((s_start, s_end))

    # If no silence found, keep everything
    if not silent_ranges:
        return [(0, total_duration_ms)], total_duration_ms

    # Invert silent ranges to get "keep" ranges
    keep_ranges = []
    prev_end = 0
    for s_start, s_end in silent_ranges:
        if s_start > prev_end:
            keep_ranges.append((prev_end, s_start))
        prev_end = s_end
    if prev_end < total_duration_ms:
        keep_ranges.append((prev_end, total_duration_ms))

    if not keep_ranges:
        return [], total_duration_ms

    # Filter out tiny "keep" segments (noise blips between silences).
    # Any segment shorter than min_keep_ms is not real speech — drop it
    # so the surrounding silences merge into one continuous gap.
    if min_keep_ms > 0:
        filtered = []
        for start_ms, end_ms in keep_ranges:
            if (end_ms - start_ms) >= min_keep_ms:
                filtered.append((start_ms, end_ms))
        keep_ranges = filtered if filtered else keep_ranges  # don't drop everything

    # Add padding (100ms) around each segment to avoid cutting words
    padding_ms = 100
    padded = []
    for start_ms, end_ms in keep_ranges:
        padded_start = max(0, start_ms - padding_ms)
        padded_end = min(total_duration_ms, end_ms + padding_ms)
        padded.append((padded_start, padded_end))

    # Merge overlapping segments after padding
    merged = [padded[0]]
    for start_ms, end_ms in padded[1:]:
        prev_start, prev_end = merged[-1]
        if start_ms <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end_ms))
        else:
            merged.append((start_ms, end_ms))

    return merged, total_duration_ms


def format_time(ms):
    """Format milliseconds as M:SS.s"""
    total_seconds = ms / 1000.0
    minutes = int(total_seconds // 60)
    seconds = total_seconds % 60
    return f"{minutes}:{seconds:05.2f}"


def ms_to_source_frames(ms, source_fps):
    """Convert milliseconds to source media frame number."""
    return int((ms / 1000.0) * source_fps)


# ---------------------------------------------------------------------------
# State: store detected segments between Detect and Apply steps
# ---------------------------------------------------------------------------
detected_segments = {
    "keep_ranges_ms": [],
    "total_duration_ms": 0,
    "clip_info": None,
    "ready": False,
}


def do_detect_silence(project, silence_thresh_db, min_silence_ms, min_keep_ms):
    """Full silence detection pipeline. Returns status text."""
    global detected_segments
    detected_segments["ready"] = False

    # Get clip info
    info, err = get_clip_info(project)
    if err:
        return err

    file_path = info["file_path"]
    lines = [
        f"Source: {info['clip_name']}",
        f"File: {file_path}",
        f"Duration: {info['clip_duration_seconds']:.1f}s ({info['clip_duration_frames']} frames @ {info['timeline_fps']}fps)",
        f"Source FPS: {info['source_fps']}",
        "",
        "Analyzing audio for silence...",
        f"  Silence threshold: {silence_thresh_db} dB",
        f"  Min silence length: {min_silence_ms} ms",
        f"  Min keep duration: {min_keep_ms} ms",
        "",
    ]

    # Detect silence directly from video file (ffmpeg handles audio extraction)
    keep_ranges, total_ms = detect_silence(file_path, silence_thresh_db, min_silence_ms, min_keep_ms)

    if not keep_ranges:
        lines.append("No non-silent segments detected! Try adjusting the threshold.")
        return "\n".join(lines)

    # Calculate stats
    keep_total_ms = sum(end - start for start, end in keep_ranges)
    removed_ms = total_ms - keep_total_ms
    pct_removed = (removed_ms / total_ms * 100) if total_ms > 0 else 0

    lines.append(f"Found {len(keep_ranges)} segments to keep:")
    lines.append("")
    for i, (start_ms, end_ms) in enumerate(keep_ranges, 1):
        dur = end_ms - start_ms
        lines.append(f"  {i:3d}. {format_time(start_ms)} → {format_time(end_ms)}  ({dur/1000:.1f}s)")

    lines.append("")
    lines.append(f"Original duration: {format_time(total_ms)}")
    lines.append(f"After cutting:     {format_time(keep_total_ms)}")
    lines.append(f"Time saved:        {format_time(removed_ms)} ({pct_removed:.1f}%)")
    lines.append("")
    lines.append("Click 'Apply Cuts' to create the edited timeline.")

    # Store for apply step
    detected_segments["keep_ranges_ms"] = keep_ranges
    detected_segments["total_duration_ms"] = total_ms
    detected_segments["clip_info"] = info
    detected_segments["ready"] = True

    return "\n".join(lines)


def do_preview_markers(project):
    """Place markers on the timeline showing where silence will be cut.
    Red markers = silent gaps that would be removed.
    Green markers = boundaries of kept segments.
    """
    global detected_segments

    if not detected_segments["ready"]:
        return "No silence detection results. Click 'Detect Silence' first."

    timeline = project.GetCurrentTimeline()
    if not timeline:
        return "No timeline is currently active."

    info = detected_segments["clip_info"]
    keep_ranges = detected_segments["keep_ranges_ms"]
    total_ms = detected_segments["total_duration_ms"]
    timeline_fps = info["timeline_fps"]

    # First, clear any existing autocut preview markers
    markers = timeline.GetMarkers()
    if markers:
        for frame_id, m_info in markers.items():
            if m_info.get("customData") == "autocut_preview":
                timeline.DeleteMarkerAtFrame(frame_id)

    # Build silent ranges from keep ranges (the gaps between kept segments)
    silent_ranges = []
    prev_end = 0
    for start_ms, end_ms in keep_ranges:
        if start_ms > prev_end:
            silent_ranges.append((prev_end, start_ms))
        prev_end = end_ms
    if prev_end < total_ms:
        silent_ranges.append((prev_end, total_ms))

    # Place red markers at each silent gap
    marker_count = 0
    for i, (s_start_ms, s_end_ms) in enumerate(silent_ranges, 1):
        # Convert ms to timeline frames (relative to timeline start, so frame 0)
        frame_start = int((s_start_ms / 1000.0) * timeline_fps)
        duration_ms = s_end_ms - s_start_ms
        duration_frames = max(1, int((duration_ms / 1000.0) * timeline_fps))

        timeline.AddMarker(
            frame_start,
            "Red",
            f"Silent gap {i}",
            f"{duration_ms/1000:.1f}s silence",
            duration_frames,
            "autocut_preview",
        )
        marker_count += 1

    total_silence_ms = sum(end - start for start, end in silent_ranges)
    lines = [
        f"Placed {marker_count} red markers on silent gaps.",
        f"Total silence: {format_time(total_silence_ms)}",
        "",
        "Red markers show sections that would be REMOVED.",
        "Scroll through your timeline to review them.",
        "",
        "Adjust threshold/min silence and re-detect if needed.",
        "Click 'Clear Preview' to remove markers.",
        "Click 'Apply Cuts' when you're happy with the selection.",
    ]
    return "\n".join(lines)


def do_clear_preview(project):
    """Remove all autocut preview markers."""
    timeline = project.GetCurrentTimeline()
    if not timeline:
        return "No timeline is currently active."

    markers = timeline.GetMarkers()
    if not markers:
        return "No markers found."

    removed = 0
    for frame_id, m_info in markers.items():
        if m_info.get("customData") == "autocut_preview":
            timeline.DeleteMarkerAtFrame(frame_id)
            removed += 1

    return f"Removed {removed} preview marker(s)."


def do_apply_cuts(project, media_pool):
    """Build a new timeline from the detected keep segments."""
    global detected_segments

    if not detected_segments["ready"]:
        return "No silence detection results. Click 'Detect Silence' first."

    info = detected_segments["clip_info"]
    keep_ranges = detected_segments["keep_ranges_ms"]
    mpi = info["mpi"]
    source_fps = info["source_fps"]
    left_offset = info["left_offset"]

    # Create new timeline
    timeline = project.GetCurrentTimeline()
    orig_name = timeline.GetName() if timeline else "Timeline"
    import time
    new_name = f"{orig_name}_autocut_{int(time.time()) % 10000}"
    new_timeline = media_pool.CreateEmptyTimeline(new_name)
    if not new_timeline:
        return f"Failed to create timeline '{new_name}'."

    project.SetCurrentTimeline(new_timeline)

    # Append each keep segment
    success_count = 0
    fail_count = 0
    lines = [
        f"Created timeline: {new_name}",
        f"Appending {len(keep_ranges)} segments...",
        "",
    ]

    for i, (start_ms, end_ms) in enumerate(keep_ranges, 1):
        # Convert ms to source frames and add left_offset
        src_start = left_offset + ms_to_source_frames(start_ms, source_fps)
        src_end = left_offset + ms_to_source_frames(end_ms, source_fps)

        seg = {
            "mediaPoolItem": mpi,
            "startFrame": src_start,
            "endFrame": src_end,
        }
        result = media_pool.AppendToTimeline([seg])
        if result:
            success_count += 1
        else:
            fail_count += 1
            lines.append(f"  FAIL segment {i}: {format_time(start_ms)} → {format_time(end_ms)}")

    lines.append(f"Appended {success_count}/{len(keep_ranges)} segments.")
    if fail_count:
        lines.append(f"  ({fail_count} segments failed)")

    # Stats
    keep_total_ms = sum(end - start for start, end in keep_ranges)
    total_ms = detected_segments["total_duration_ms"]
    removed_ms = total_ms - keep_total_ms

    lines.append("")
    lines.append(f"Original: {format_time(total_ms)}")
    lines.append(f"New:      {format_time(keep_total_ms)}")
    lines.append(f"Saved:    {format_time(removed_ms)}")
    lines.append("")
    lines.append("Review the new timeline. Your original timeline is untouched.")

    detected_segments["ready"] = False
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

def main():
    resolve, fusion, pm, project, media_pool = connect_resolve()
    if not resolve:
        print("[Smart Trim] Could not connect to DaVinci Resolve. Is it running?")
        return

    # Check ffmpeg availability
    ffmpeg_ok = FFMPEG_PATH and FFPROBE_PATH
    if not ffmpeg_ok:
        missing = []
        if not FFMPEG_PATH:
            missing.append("ffmpeg")
        if not FFPROBE_PATH:
            missing.append("ffprobe")
        ffmpeg_warning = f"{', '.join(missing)} not found. Install with: brew install ffmpeg"
    else:
        ffmpeg_warning = None

    ui = fusion.UIManager
    dispatcher = bmd.UIDispatcher(ui)

    window = dispatcher.AddWindow(
        {
            "ID": "AutoCutWin",
            "WindowTitle": "Smart Trim — Silence Removal",
            "Geometry": [200, 100, 550, 750],
        },
        ui.VGroup([
            ui.Label({
                "ID": "HeaderLabel",
                "Text": "Smart Trim — Silence Removal",
                "Weight": 0,
                "StyleSheet": "font-size: 14px; font-weight: bold; padding: 6px;",
            }),
            ui.Label({
                "ID": "StatusLabel",
                "Text": "Connected to Resolve.",
                "Weight": 0,
                "StyleSheet": "color: #4CAF50; padding: 4px;",
            }),

            # Settings
            ui.HGroup({"Weight": 0}, [
                ui.Label({"Text": "Silence Threshold (dB):", "Weight": 0}),
                ui.SpinBox({
                    "ID": "ThresholdSpin",
                    "Value": -40,
                    "Minimum": -80,
                    "Maximum": -10,
                    "SingleStep": 5,
                }),
                ui.Label({"Text": "  Min Silence (ms):", "Weight": 0}),
                ui.SpinBox({
                    "ID": "MinSilenceSpin",
                    "Value": 500,
                    "Minimum": 100,
                    "Maximum": 5000,
                    "SingleStep": 100,
                }),
            ]),
            ui.HGroup({"Weight": 0}, [
                ui.Label({"Text": "Min Keep Duration (ms):", "Weight": 0}),
                ui.SpinBox({
                    "ID": "MinKeepSpin",
                    "Value": 300,
                    "Minimum": 0,
                    "Maximum": 2000,
                    "SingleStep": 50,
                }),
                ui.Label({
                    "Text": "  (noise blips shorter than this get merged into silence)",
                    "Weight": 1,
                    "StyleSheet": "color: #888; font-size: 10px;",
                }),
            ]),

            # Action buttons
            ui.HGroup({"Weight": 0}, [
                ui.Button({
                    "ID": "DetectBtn",
                    "Text": "Detect Silence",
                    "StyleSheet": "font-weight: bold; padding: 8px;",
                }),
            ]),
            ui.HGroup({"Weight": 0}, [
                ui.Button({
                    "ID": "PreviewBtn",
                    "Text": "Preview Markers",
                    "StyleSheet": "padding: 8px;",
                }),
                ui.Button({
                    "ID": "ClearPreviewBtn",
                    "Text": "Clear Preview",
                    "StyleSheet": "padding: 8px;",
                }),
                ui.Button({
                    "ID": "ApplyBtn",
                    "Text": "Apply Cuts",
                    "StyleSheet": "font-weight: bold; padding: 8px;",
                }),
            ]),

            # Output
            ui.TextEdit({
                "ID": "OutputText",
                "ReadOnly": True,
                "PlaceholderText": "Click 'Detect Silence' to analyze the first clip on your timeline...",
                "StyleSheet": "font-family: monospace; font-size: 11px;",
            }),
        ]),
    )

    items = window.GetItems()

    if ffmpeg_warning:
        items["StatusLabel"].Text = ffmpeg_warning
        items["StatusLabel"].StyleSheet = "color: #f44336; padding: 4px;"

    def set_status(msg, error=False):
        color = "#f44336" if error else "#4CAF50"
        items["StatusLabel"].Text = msg
        items["StatusLabel"].StyleSheet = f"color: {color}; padding: 4px;"

    def set_output(text):
        items["OutputText"].PlainText = text

    def on_detect(ev):
        set_status("Analyzing audio... (this may take a moment)")
        set_output("Working...")
        try:
            thresh = items["ThresholdSpin"].Value
            min_silence = items["MinSilenceSpin"].Value
            min_keep = items["MinKeepSpin"].Value
            result = do_detect_silence(project, thresh, min_silence, min_keep)
            set_output(result)
            if detected_segments["ready"]:
                set_status(f"Found {len(detected_segments['keep_ranges_ms'])} segments. Review and click 'Apply Cuts'.")
            else:
                set_status("Detection complete — check results.", error=True)
        except Exception as e:
            set_status(f"Error: {e}", error=True)
            set_output(f"ERROR: {e}")

    def on_preview(ev):
        set_status("Placing preview markers...")
        try:
            result = do_preview_markers(project)
            set_output(result)
            set_status("Preview markers placed. Check your timeline.")
        except Exception as e:
            set_status(f"Error: {e}", error=True)
            set_output(f"ERROR: {e}")

    def on_clear_preview(ev):
        try:
            result = do_clear_preview(project)
            set_output(result)
            set_status("Preview cleared.")
        except Exception as e:
            set_status(f"Error: {e}", error=True)
            set_output(f"ERROR: {e}")

    def on_apply(ev):
        set_status("Building new timeline...")
        try:
            result = do_apply_cuts(project, media_pool)
            set_output(result)
            set_status("Done! Review the new timeline.")
        except Exception as e:
            set_status(f"Error: {e}", error=True)
            set_output(f"ERROR: {e}")

    def on_close(ev):
        dispatcher.ExitLoop()

    window.On.AutoCutWin.Close = on_close
    window.On.DetectBtn.Clicked = on_detect
    window.On.PreviewBtn.Clicked = on_preview
    window.On.ClearPreviewBtn.Clicked = on_clear_preview
    window.On.ApplyBtn.Clicked = on_apply

    window.Show()
    dispatcher.RunLoop()
    window.Hide()


if __name__ == "__main__":
    main()
else:
    main()
