# Augma HUD 

Low-latency AR hand-gesture HUD inspired by *Sword Art Online: Ordinal Scale*.

## Architecture

* **`protocol/schema.md`** — Fixed 72-byte little-endian binary UDP protocol (`127.0.0.1:9000`).
* **`vision_service/`** — Python 3.11+ computer vision & gesture engine managed with `uv`:
  * Dedicated camera producer thread (`CAP_DSHOW` + `MJPG` + atomic latest-frame slot).
  * MediaPipe `HandLandmarker` (`RunningMode.LIVE_STREAM`).
  * 1€ (One Euro) adaptive low-pass filter on index fingertip coordinates.
  * Scale-invariant gesture FSM (palm-size normalization, pinch hysteresis, dwell-to-confirm, debounced swipes).
  * Zero-allocation `struct.Struct` UDP publisher + `perf_counter_ns` latency profiler.
* **`hud_client/`** — Godot 4 renderer (Milestone 3).

## Quick Start (Windows)

```powershell
cd vision_service
uv sync --extra dev
uv run pytest
```

Download the MediaPipe Tasks model before running with a live webcam:

```powershell
mkdir models -Force
Invoke-WebRequest `
  -Uri "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task" `
  -OutFile "models\hand_landmarker.task"
```

Run the vision service:

```powershell
uv run augma-vision
uv run augma-vision --debug   # Opens optional OpenCV telemetry overlay
```

## Run the Native Python SAO HUD (No Godot Required)

Single command — launches both the webcam vision service and the authentic SAO swipe-down menu overlay:

```powershell
cd vision_service
uv run augma-hud --with-vision
```

Useful flags:
* `uv run augma-hud --opaque` — standalone dark backdrop window (easy preview with keyboard/mouse, no camera required)
* `uv run augma-hud --with-vision --debug-vision` — also opens the OpenCV landmark/telemetry window

## Run the Godot 4 HUD Client (`hud_client/`)

Open `hud_client/project.godot` in **Godot 4.3+** and press **F5** (or run from CLI if `godot4` is on `PATH`):

```powershell
godot4 --path hud_client
```

Keyboard fallbacks for testing without a webcam:
* `Enter` / `Space` — Toggle main menu (`SWIPE_DOWN`)
* `Left` / `Right` — Cycle equipment slots (`SWIPE_LEFT` / `SWIPE_RIGHT`)
* `Esc` — Close menu / quit
