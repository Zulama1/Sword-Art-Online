# Development Logs — Augma HUD (*Sword Art Online* AR)

## Prototype 1 (`First prototype`)

### Milestone 1 — Vision Service Core & Low-Latency Pipeline
* Initialized `vision_service/` with `uv` (`mediapipe`, `opencv-python`, `numpy`, `pydantic`, `pyyaml`, `pytest`).
* Defined the fixed **72-byte little-endian binary UDP protocol** (`127.0.0.1:9000`, magic `AUGM`) in `protocol/schema.md`.
* Implemented lock-free **Camera Producer** thread (`camera.py`) with atomic latest-frame slot (no FIFO lag buildup).
* Integrated **MediaPipe `HandLandmarker`** (`LIVE_STREAM` async mode) with `hand_landmarker.task` and LiteRT XNNPACK CPU acceleration.
* Added **1€ (One Euro) adaptive low-pass filter** (`filters.py`) for jitter-free fingertip cursor tracking.
* Built high-resolution **`perf_counter_ns` latency profiler** (`profiler.py`) and optional `--debug` OpenCV telemetry overlay (`debug_view.py`).
* Benchmarked and tuned webcam capture:
  * Fixed DirectShow manual exposure bottleneck (`16.6 FPS` → **`29.4–30.0 FPS`** using `MSMF` + `auto_exposure=0.75`, bright `luma=122.7`, steady-state **`~11–12 ms`** capture-to-UDP latency).
  * Fixed OpenCV 5.1 double-drawn text glitch by switching debug metrics to single-pass black text with `Hand: YES/NO`, `2F: YES/NO`, and velocity readouts.

### Milestone 2 — Scale-Invariant Gesture FSM & Tests
* Added palm-normalized feature extraction (`features.py`) and Schmitt-trigger hysteresis FSM (`recognizer.py`).
* Replaced full-hand vertical triggers with the **classic SAO two-finger gesture** (index + middle extended together, ring + pinky closed):
  * `SWIPE_DOWN` → Open menu
  * `SWIPE_UP` → Close menu
* Added horizontal swipes (`SWIPE_LEFT` / `SWIPE_RIGHT`) for equipment cycling and pinch hysteresis (`PINCH_DOWN` / `PINCH_UP`).
* Fixed stale wrist-velocity bug across >250 ms gaps.
* Added `pytest` suites (`test_filters.py`, `test_gestures.py`, `test_protocol.py`) — all passing.

### Milestone 3 — Authentic SAO UI & Native Python HUD Runner
* Copied authentic `SAO_` fonts and icons from `/assets/` (excluding `ALO_` and `GGO_`) into `hud_client/assets/`.
* Scaffolded the **Godot 4** client (`hud_client/`): `project.godot`, GLSL shaders (`augma_glow.gdshader`, `radial_progress.gdshader`), `udp_receiver.gd`, `menu_fsm.gd`, scenes, and controllers.
* Built a **native Python (PySide6) HUD runner** (`uv run augma-hud --with-vision`) reusing the same `SAO_` assets and 72-byte UDP stream — no Godot install required.
* Generalized local paths in `README.md` and `hud_app.py`, cleaned `.gitignore`, and pushed to GitHub (`Zulama1/Sword-Art-Online`, SHA-256 object format).

---

## Prototype 2 (`Prototype 2`)

### Milestone 4 — SAO Login Menu, GUI Keyboard & Link Start Animation
* Copied `SAO_Login_Tech-Circle_v1.000.png`, `SAO_Login_UI_Transparent.png`, and `SAOWelcomeTT-Bold.ttf` into `hud_client/assets/`.
* Built `login_ui.py` featuring:
  * Authentic blue **`Log in_::`** window with `:account` and `:password` fields, blinking caret, amber active border, masked password input, and shake-on-error feedback.
  * **Pop-out GUI Virtual Keyboard** (`0–9`, `Q–P`, `A–L`, `Z–M`, `SHIFT`, `BKSP`, `CLR`, `ENTER`, `HIDE`) usable via **hand pinch, mouse click, and physical keyboard**.
  * Demo credentials configured in `login_ui.py` (`Syorin` / `password123`).
  * **`LINK START` transition animation** (~2.3 s): expanding speed rings, rotating tech circle, welcome text, and white flash handoff into the HUD.
* Added `--skip-login` CLI flag for fast dev testing.

### Milestone 5 — Top-Left Stepped-Bevel HP & Energy Bars
* Built `status_bars.py` modeled after `SAO_Life_Gauge/sample.png`:
  * **`Syorin`** nameplate on top in `SAOUITT-Bold.ttf` with `LV. 1` badge.
  * Stepped diagonal **HP bar** (`1000 / 1000`) with dark outer bezel, white inner rim, glossy tip sheen, trailing damage drain bar, and dynamic **Green → Yellow → Red** color shifting.
  * Angled cyan **Energy bar** (`100 / 100`) with passive regen (`+8/s`).
  * Dev test hotkeys: `H` (damage), `J` (heal), `E` (spend energy).

### Milestone 6 — Social, Map, Holdable Elucidator & Fish Combat
* Pre-rendered transparent 60 FPS sprites directly from the uploaded `.glb` models using an orthographic textured `numpy` + `PIL` rasterizer:
  * `hud_client/assets/entities/elucidator.png`
  * `hud_client/assets/entities/fish.png`
* Added **`index_angle_rad`** to `features.py`, quantized at `0.01°` precision into the existing `uint16` header field at offset `6` (keeping the exact **72-byte** UDP packet — updated `udp_sender.py`, `main.py`, and `protocol/schema.md`).
* Added **Friends List** panel (`Asuna`, `Klein`, `Agil`, `Lisbeth`, `Silica`) with online status indicators, levels, and locations.
* Added a **top-right circular blank minimap** and selectable **full blank Area Map** panel with `N/E/S/W` compass labels.
* Built `entities.py`:
  * **Elucidator** (`ATK 100`) selectable from Equipment with an authentic **`O` / `X` side confirmation card**; rotates in real time to match the player's **index-finger pointing angle** with glowing cyan/white slash arc trails.
  * **Floor 22 Fish** enemy (`200 HP`) with smooth idle swimming animation, floating HP bar, hit flash, knockback recoil, `-100` floating damage popups, `0.35 s` hit cooldown, and `2.0 s` respawn.

### Prototype 2 UI Refinements
* Added **`EQUIP` ↔ `UNEQUIP` toggle** directly inside the Equipment panel once a weapon is equipped.
* Redesigned the main menu to be **circles-first** with **dynamic vertical submenu alignment** and an amber pointer arrow tracking the selected circle.
* Restored the **left Player / Equipment card** showing the player silhouette, name, and equipped weapon status.
* Replaced Circle 0's person icon with a **ringed sword icon** (`Equipment.png` / `Equipment_on.png`).
* **Removed long-pinch Log Out** — logging out now happens strictly through the **Config/Settings circle → `Log Out` → `O` confirmation**.
* Verified all unit tests (`13 passed`) and offscreen Qt checks for login, status bars, combat, and menu transitions.
