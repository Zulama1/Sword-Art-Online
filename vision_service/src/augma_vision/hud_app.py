"""Native Python (PySide6) Sword Art Online HUD overlay.

Includes:
- Milestone 4: Authentic SAO Login UI, pop-out GUI keyboard, Link Start animation
- Milestone 5: Top-left stepped-bevel HP & Energy bars with player name (`Syorin`)
- Milestone 6: Friends list, top-right blank minimap, expandable blank Map,
  Elucidator equip side confirm (`O`/`X`), index-finger-angled sword swing,
  and idle-animated Floor 22 Fish enemy (`200 HP`, `100` ATK slash test)

Run:
    uv run augma-hud --with-vision
    uv run augma-hud --opaque --skip-login
"""

from __future__ import annotations

import argparse
import math
import socket
import sys
import threading
import time
from enum import Enum, auto
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QKeyEvent,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QApplication, QWidget

from augma_vision.config import load_config
from augma_vision.entities import FishEnemy, SwordEntity
from augma_vision.gestures import GestureEvent
from augma_vision.login_ui import LoginPhase, SaoLoginOverlay
from augma_vision.status_bars import SaoStatusBars
from augma_vision.transport import (
    FLAG_HAND_PRESENT,
    FLAG_PINCH_ACTIVE,
    HudPacket,
    decode_angle_rad,
    unpack_packet,
)

# Resolve assets directory relative to repository root: <repo>/hud_client/assets
_ASSETS_DIR = Path(__file__).resolve().parents[3] / "hud_client" / "assets"

# Authentic SAO Aincrad palette (matches `SAO_UI_v1.100_[sample].png`)
COL_CARD_BG = QColor(245, 247, 250, 238)
COL_CARD_FOOTER = QColor(212, 217, 222, 238)
COL_ALERT_HEADER = QColor(232, 235, 237, 246)
COL_ALERT_BODY = QColor(207, 210, 214, 246)
COL_ALERT_FOOTER = QColor(250, 250, 252, 246)
COL_AMBER = QColor(237, 166, 0, 248)
COL_TEXT = QColor(71, 77, 82, 255)
COL_TEXT_MUTED = QColor(135, 140, 148, 255)
COL_WHITE = QColor(255, 255, 255, 255)
COL_BORDER = QColor(190, 195, 204, 215)
COL_SHADOW = QColor(0, 0, 0, 62)
COL_CRIMSON = QColor(219, 51, 92, 255)

EQUIPMENT_SLOTS: tuple[tuple[str, str, str, bool], ...] = (
    (
        "Elucidator",
        "One-Handed Straight Sword.png",
        "One-Handed Straight Sword — ATK 100. Ready to equip.",
        True,
    ),
    (
        "Dark Repulser",
        "Dual Blades.png",
        "Dual Blades — model not uploaded yet.",
        False,
    ),
    (
        "Lambent Light",
        "Parrying.png",
        "Rapier — model not uploaded yet.",
        False,
    ),
    (
        "Blue Rose Sword",
        "Blade Throwing.png",
        "Integrity Sword — model not uploaded yet.",
        False,
    ),
    (
        "Night Sky Blade",
        "Battle Healing.png",
        "Black Blade — model not uploaded yet.",
        False,
    ),
)

FRIENDS_LIST: tuple[tuple[str, str, str, bool], ...] = (
    ("Asuna", "LV. 94", "Floor 22 - Forest Cabin", True),
    ("Klein", "LV. 88", "Floor 50 - Algade", True),
    ("Agil", "LV. 80", "Floor 50 - Dicey Cafe", True),
    ("Lisbeth", "LV. 79", "Floor 48 - Lindarth", False),
    ("Silica", "LV. 62", "Floor 35 - Mishe", False),
)


class MenuState(Enum):
    CLOSED = auto()
    MAIN = auto()
    EQUIPMENT = auto()
    FRIENDS = auto()
    MAP = auto()
    SETTINGS = auto()
    LOGOUT = auto()


def _load_pixmap(rel_path: str) -> QPixmap:
    p = _ASSETS_DIR / rel_path
    if not p.is_file():
        return QPixmap()
    return QPixmap(str(p))


class SaoHudWindow(QWidget):
    """Frameless, transparent, 60 Hz SAO HUD overlay with entities and combat."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 9000,
        opaque: bool = False,
        skip_login: bool = False,
        width: int = 1280,
        height: int = 720,
    ) -> None:
        super().__init__()
        self._opaque = opaque
        self._host = host
        self._port = port
        self._player_name = "Syorin"

        self.setWindowTitle("SAO Augma HUD (Python)")
        self.resize(width, height)
        self.setMouseTracking(True)
        if opaque:
            self.setWindowFlags(Qt.WindowType.Window)
        else:
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
            )
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._load_fonts()
        self._load_icons()
        self._login = SaoLoginOverlay(_ASSETS_DIR, skip_login=skip_login)
        self._status_bars = SaoStatusBars(_ASSETS_DIR)
        self._sword = SwordEntity(_ASSETS_DIR)
        self._fish = FishEnemy(_ASSETS_DIR)
        self._fish.set_home(width * 0.74, height * 0.56)

        # Non-blocking UDP socket
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((host, port))
        self._sock.setblocking(False)

        # HUD state
        self._state = MenuState.MAIN if (opaque and skip_login) else MenuState.CLOSED
        self._active_ring: int | None = None  # None = circles only; 0..4 opens its aligned submenu
        self._submenu_y: float | None = None
        self._equip_idx = 0
        self._equip_confirm_open = False
        self._anim = 1.0 if self._state != MenuState.CLOSED else 0.0
        self._last_pkt: HudPacket | None = None
        self._pkts_received = 0
        self._cursor_x = width * 0.5
        self._cursor_y = height * 0.5
        self._target_x = self._cursor_x
        self._target_y = self._cursor_y
        self._index_angle_rad = -math.pi * 0.5
        self._hand_present = False
        self._pinch_active = False
        self._dwell_progress = 0.0
        self._last_tick = time.perf_counter()

        # Clickable hit-rects rebuilt every frame
        self._hit_rects: list[tuple[QRectF, str]] = []
        self._hover_action: str | None = None

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)  # ~60 Hz

    def _load_fonts(self) -> None:
        reg_path = _ASSETS_DIR / "fonts" / "SAOUITT-Regular.ttf"
        bold_path = _ASSETS_DIR / "fonts" / "SAOUITT-Bold.ttf"
        reg_family = "Segoe UI"
        bold_family = "Segoe UI"
        if reg_path.is_file():
            fid = QFontDatabase.addApplicationFont(str(reg_path))
            fams = QFontDatabase.applicationFontFamilies(fid)
            if fams:
                reg_family = fams[0]
        if bold_path.is_file():
            fid = QFontDatabase.addApplicationFont(str(bold_path))
            fams = QFontDatabase.applicationFontFamilies(fid)
            if fams:
                bold_family = fams[0]
        self._font_xs = QFont(reg_family, 10)
        self._font_sm = QFont(reg_family, 12)
        self._font_md = QFont(bold_family, 16)
        self._font_lg = QFont(bold_family, 22)
        self._font_title = QFont(bold_family, 18)
        self._font_dmg = QFont(bold_family, 24)

    def _load_icons(self) -> None:
        self._ring_icons = [
            (_load_pixmap("icons/menu/Equipment.png"), _load_pixmap("icons/menu/Equipment_on.png")),
            (_load_pixmap("icons/ringed/Ringed Men.png"), _load_pixmap("icons/ringed/Ringed Men_on.png")),
            (_load_pixmap("icons/ringed/Ringed Message.png"), _load_pixmap("icons/ringed/Ringed Message.png")),
            (_load_pixmap("icons/ringed/Ringed Location.png"), _load_pixmap("icons/ringed/Ringed Location_on.png")),
            (_load_pixmap("icons/ringed/Ringed Config.png"), _load_pixmap("icons/ringed/Ringed Config_on.png")),
        ]
        self._menu_icons = {
            "equip": (_load_pixmap("icons/menu/Equipment.png"), _load_pixmap("icons/menu/Equipment_on.png")),
            "friends": (_load_pixmap("icons/menu/Friend.png"), _load_pixmap("icons/menu/Friend_on.png")),
            "map": (_load_pixmap("icons/menu/Field Map & Position Check.png"), _load_pixmap("icons/menu/Field Map & Position Check_on.png")),
            "settings": (_load_pixmap("icons/menu/Option.png"), _load_pixmap("icons/menu/Option_on.png")),
            "logout": (_load_pixmap("icons/menu/Logout.png"), _load_pixmap("icons/menu/Logout_on.png")),
        }
        self._yes_icon = (_load_pixmap("icons/buttons/Yes.png"), _load_pixmap("icons/buttons/Yes_on.png"))
        self._no_icon = (_load_pixmap("icons/buttons/No.png"), _load_pixmap("icons/buttons/No_on.png"))
        self._silhouette = _load_pixmap("icons/SAO_Man.png")
        self._equip_icons = [_load_pixmap(f"icons/skills/{icon}") for _, icon, _, _ in EQUIPMENT_SLOTS]

    def _poll_udp(self) -> None:
        while True:
            try:
                data, _ = self._sock.recvfrom(256)
            except BlockingIOError:
                break
            except OSError:
                break
            try:
                pkt = unpack_packet(data)
            except ValueError:
                continue

            self._last_pkt = pkt
            self._pkts_received += 1
            self._hand_present = bool(pkt.flags & FLAG_HAND_PRESENT)
            self._pinch_active = bool(pkt.flags & FLAG_PINCH_ACTIVE)
            self._dwell_progress = pkt.dwell_progress

            if self._hand_present:
                self._target_x = max(0.0, min(1.0, pkt.cursor_x)) * self.width()
                self._target_y = max(0.0, min(1.0, pkt.cursor_y)) * self.height()
                self._index_angle_rad = decode_angle_rad(pkt.reserved)

            ev = GestureEvent(pkt.event_code)
            if ev is not GestureEvent.NONE:
                self._handle_gesture(ev)

    def _handle_gesture(self, ev: GestureEvent) -> None:
        if self._login.phase is not LoginPhase.AUTHENTICATED:
            if ev is GestureEvent.PINCH_DOWN and self._hover_action:
                self._login.handle_action(self._hover_action)
            return

        if ev is GestureEvent.SWIPE_DOWN:
            if self._state is MenuState.CLOSED:
                self._state = MenuState.MAIN
                self._active_ring = None
        elif ev is GestureEvent.SWIPE_UP:
            if self._state is not MenuState.CLOSED:
                self._state = MenuState.CLOSED
                self._active_ring = None
                self._equip_confirm_open = False
        elif ev is GestureEvent.SWIPE_LEFT:
            if self._state in (MenuState.MAIN, MenuState.EQUIPMENT):
                self._state = MenuState.EQUIPMENT
                self._equip_idx = (self._equip_idx - 1) % len(EQUIPMENT_SLOTS)
                self._equip_confirm_open = False
        elif ev is GestureEvent.SWIPE_RIGHT:
            if self._state in (MenuState.MAIN, MenuState.EQUIPMENT):
                self._state = MenuState.EQUIPMENT
                self._equip_idx = (self._equip_idx + 1) % len(EQUIPMENT_SLOTS)
                self._equip_confirm_open = False
        elif ev is GestureEvent.PINCH_DOWN:
            if self._hover_action:
                self._trigger_action(self._hover_action)

    def _trigger_action(self, action: str) -> None:
        if self._login.handle_action(action):
            return
        if action.startswith("ring:"):
            idx = int(action[5:])
            self._active_ring = None if self._active_ring == idx else idx
            return
        if action == "equip":
            self._state = MenuState.EQUIPMENT
            self._equip_confirm_open = False
        elif action == "friends":
            self._state = MenuState.FRIENDS
        elif action == "map":
            self._state = MenuState.MAP
        elif action == "settings":
            self._state = MenuState.SETTINGS
        elif action == "logout":
            self._state = MenuState.LOGOUT
        elif action == "prev":
            self._equip_idx = (self._equip_idx - 1) % len(EQUIPMENT_SLOTS)
            self._equip_confirm_open = False
        elif action == "next":
            self._equip_idx = (self._equip_idx + 1) % len(EQUIPMENT_SLOTS)
            self._equip_confirm_open = False
        elif action == "equip_select":
            if EQUIPMENT_SLOTS[self._equip_idx][3]:
                if self._sword.equipped:
                    self._sword.equipped = False
                else:
                    self._equip_confirm_open = True
        elif action == "equip_confirm_yes":
            self._sword.equipped = True
            self._equip_confirm_open = False
            self._state = MenuState.CLOSED
            self._active_ring = None
        elif action == "equip_confirm_no":
            self._equip_confirm_open = False
        elif action == "unequip":
            self._sword.equipped = False
        elif action == "back":
            self._equip_confirm_open = False
            self._state = MenuState.MAIN
        elif action == "yes":
            QApplication.quit()
        elif action == "no":
            self._state = MenuState.MAIN

    def _tick(self) -> None:
        now = time.perf_counter()
        dt = max(0.001, min(0.05, now - self._last_tick))
        self._last_tick = now

        self._poll_udp()

        if self._login.tick(dt):
            self._player_name = self._login.username or self._player_name
            self._state = MenuState.MAIN if self._opaque else MenuState.CLOSED

        if self._login.phase is LoginPhase.AUTHENTICATED:
            self._status_bars.tick(dt)
            self._fish.set_home(self.width() * 0.74, self.height() * 0.56)
            self._fish.tick(dt)

            # Sword follows cursor and points along index finger angle
            self._sword.set_pose(self._cursor_x, self._cursor_y, self._index_angle_rad)
            self._sword.tick(dt, now)

            if self._state is MenuState.CLOSED and self._sword.equipped:
                self._fish.check_sword_hit(self._sword, now)

        # Exponential smoothing for cursor reticle
        alpha = 1.0 - math.exp(-26.0 * dt)
        self._cursor_x += (self._target_x - self._cursor_x) * alpha
        self._cursor_y += (self._target_y - self._cursor_y) * alpha

        # Swipe-down animation progress
        target_anim = 0.0 if self._state is MenuState.CLOSED else 1.0
        self._anim += (target_anim - self._anim) * (1.0 - math.exp(-14.0 * dt))

        # Update hover action
        pt = QPointF(self._cursor_x, self._cursor_y)
        self._hover_action = None
        for rect, act in self._hit_rects:
            if rect.contains(pt):
                self._hover_action = act
                break

        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        if self._login.phase is LoginPhase.LOGIN:
            if key == Qt.Key.Key_Escape:
                QApplication.quit()
                return
            self._login.handle_physical_key(key, event.text())
            return
        if self._login.phase is LoginPhase.LINK_ANIM:
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._state = MenuState.MAIN if self._state is MenuState.CLOSED else MenuState.CLOSED
            self._equip_confirm_open = False
        elif key == Qt.Key.Key_Left:
            self._handle_gesture(GestureEvent.SWIPE_LEFT)
        elif key == Qt.Key.Key_Right:
            self._handle_gesture(GestureEvent.SWIPE_RIGHT)
        elif key == Qt.Key.Key_H:
            self._status_bars.damage(150)
        elif key == Qt.Key.Key_J:
            self._status_bars.heal(200)
        elif key == Qt.Key.Key_E:
            self._status_bars.spend_energy(25)
        elif key == Qt.Key.Key_U:
            self._sword.equipped = False
        elif key == Qt.Key.Key_Escape:
            if self._state is MenuState.CLOSED:
                QApplication.quit()
            else:
                self._equip_confirm_open = False
                self._state = MenuState.CLOSED

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._hand_present:
            nx = event.position().x()
            ny = event.position().y()
            dx = nx - self._target_x
            dy = ny - self._target_y
            if self._sword.equipped and math.hypot(dx, dy) > 1.5:
                self._index_angle_rad = math.atan2(dy, dx)
            self._target_x = nx
            self._target_y = ny
            self._cursor_x = nx
            self._cursor_y = ny

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._hover_action:
            self._trigger_action(self._hover_action)

    # ── Rendering ──────────────────────────────────────────────────────────

    @staticmethod
    def _draw_shadow_rect(p: QPainter, rect: QRectF, fill: QColor, border: QColor | None = None) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(COL_SHADOW)
        p.drawRect(rect.translated(0, 4))
        p.setBrush(fill)
        if border is not None:
            p.setPen(QPen(border, 1.0))
        p.drawRect(rect)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        if self._opaque:
            p.fillRect(self.rect(), QColor(24, 28, 36, 255))

        self._hit_rects.clear()

        if self._login.phase is not LoginPhase.AUTHENTICATED:
            self._login.paint(p, float(self.width()), float(self.height()), self._hover_action, self._hit_rects)
            if self._hand_present:
                self._paint_cursor(p)
            return

        # Floor 22 Fish enemy (background gameplay entity)
        self._fish.paint(p, self._font_sm, self._font_dmg)

        # Equipped Elucidator sword following index finger angle
        self._sword.paint(p, time.perf_counter())

        # Top-left SAO HP & Energy gauges with player name on top
        self._status_bars.paint(p, self._player_name)
        if self._sword.equipped:
            p.setFont(self._font_xs)
            p.setPen(QColor(0, 0, 0, 160))
            p.drawText(QPointF(25, 130), "Equipped: Elucidator  (ATK 100)  |  U: Unequip")
            p.setPen(QColor(150, 232, 255, 245))
            p.drawText(QPointF(24, 129), "Equipped: Elucidator  (ATK 100)  |  U: Unequip")

        # Top-right blank SAO minimap
        self._paint_minimap(p)

        # Subtle bottom-left diagnostic status badge
        p.setFont(self._font_sm)
        infer_txt = f"{self._last_pkt.infer_latency_us / 1000.0:.1f} ms" if self._last_pkt else "waiting"
        status = f"SAO AR HUD  |  {self._state.name}  |  UDP :{self._port}  ({infer_txt}, pkts={self._pkts_received})"
        by = float(self.height()) - 18.0
        p.setPen(QColor(0, 0, 0, 150))
        p.drawText(QPointF(19, by + 1), status)
        p.setPen(COL_WHITE)
        p.drawText(QPointF(18, by), status)

        if self._anim > 0.02:
            p.save()
            p.setOpacity(max(0.0, min(1.0, self._anim)))
            slide_y = (1.0 - self._anim) * -28.0
            p.translate(0.0, slide_y)

            cx = self.width() * 0.5
            cy = self.height() * 0.5
            if self._state is MenuState.MAIN:
                self._paint_main_menu(p, cx, cy)
            elif self._state is MenuState.EQUIPMENT:
                self._paint_equipment(p, cx, cy)
            elif self._state is MenuState.FRIENDS:
                self._paint_friends(p, cx, cy)
            elif self._state is MenuState.MAP:
                self._paint_full_map(p, cx, cy)
            elif self._state is MenuState.SETTINGS:
                self._paint_settings(p, cx, cy)
            elif self._state is MenuState.LOGOUT:
                self._paint_logout(p, cx, cy)
            p.restore()

        # Cursor reticle (shown when hand is tracked)
        if self._hand_present:
            self._paint_cursor(p)

    def _paint_minimap(self, p: QPainter) -> None:
        size = 128.0
        mx = self.width() - size - 22.0
        my = 20.0
        rect = QRectF(mx, my, size, size)
        c = rect.center()

        # Clickable to open full blank map
        self._hit_rects.append((rect, "map"))

        # Circular frosted radar backdrop
        p.setBrush(QColor(0, 0, 0, 75))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(rect.translated(0, 3))

        p.setBrush(QColor(235, 240, 246, 175))
        p.setPen(QPen(QColor(52, 58, 66, 230), 3.0))
        p.drawEllipse(rect)

        # Subtle inner ring + crosshair grid (blank area map)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(95, 108, 122, 95), 1.0))
        p.drawEllipse(rect.adjusted(26, 26, -26, -26))
        p.drawLine(QPointF(c.x(), my + 12), QPointF(c.x(), rect.bottom() - 12))
        p.drawLine(QPointF(mx + 12, c.y()), QPointF(rect.right() - 12, c.y()))

        # Player marker arrow at center
        arrow = QPolygonF([
            QPointF(c.x(), c.y() - 9),
            QPointF(c.x() + 6, c.y() + 7),
            QPointF(c.x(), c.y() + 3),
            QPointF(c.x() - 6, c.y() + 7),
        ])
        p.setBrush(COL_AMBER)
        p.setPen(QPen(QColor(38, 42, 46, 220), 1.0))
        p.drawPolygon(arrow)

        p.setFont(self._font_xs)
        p.setPen(COL_TEXT)
        p.drawText(QRectF(c.x() - 10, my + 2, 20, 14), Qt.AlignmentFlag.AlignCenter, "N")

    def _paint_main_menu(self, p: QPainter, cx: float, cy: float) -> None:
        # Authentic SAO layout:
        # Left Player silhouette card (shows equipped weapon)
        # Center vertical column of 5 ringed icons (Circle 0 uses sword icon)
        # Right slide-out submenu appears dynamically beside the selected circle
        ring_groups: tuple[tuple[tuple[str, str], ...], ...] = (
            (("equip", "Equipment"),),
            (("friends", "Friends"),),
            (("noop", "Messages (Empty)"),),
            (("map", "Map"),),
            (("settings", "Settings"), ("logout", "Log Out")),
        )

        # Left Player / Equipment Card
        card = QRectF(cx - 340.0, cy - 185.0, 230.0, 370.0)
        self._draw_shadow_rect(p, card, COL_CARD_BG, COL_BORDER)
        p.setFont(self._font_title)
        p.setPen(COL_TEXT)
        p.drawText(QRectF(card.x(), card.y() + 12, card.width(), 34), Qt.AlignmentFlag.AlignCenter, self._player_name)
        p.fillRect(QRectF(card.x() + 20, card.y() + 48, card.width() - 40, 2), COL_TEXT)

        if not self._silhouette.isNull():
            p.setOpacity(p.opacity() * 0.85)
            p.drawPixmap(QRectF(card.x() + 55, card.y() + 64, 120, 195), self._silhouette, QRectF(self._silhouette.rect()))
            p.setOpacity(min(1.0, self._anim))

        footer = QRectF(card.x(), card.y() + 278.0, card.width(), 92.0)
        p.fillRect(footer, COL_CARD_FOOTER)
        p.setFont(self._font_sm)
        p.setPen(COL_TEXT)
        eq_line = "Elucidator (ATK 100)" if self._sword.equipped else "None Equipped"
        p.drawText(
            footer.adjusted(12, 8, -12, -8),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            f"Weapon:\n{eq_line}",
        )

        # Vertical ringed icon column
        col_x = cx - 72.0
        spacing = 74.0
        start_y = cy - (spacing * (len(self._ring_icons) - 1) + 60.0) * 0.5

        active_center_y = cy
        for i, (off_pm, on_pm) in enumerate(self._ring_icons):
            r = QRectF(col_x, start_y + i * spacing, 60, 60)
            act = f"ring:{i}"
            is_active = self._active_ring == i
            is_hovered = self._hover_action == act
            pm = on_pm if (is_active or is_hovered) else off_pm
            if i == 0:
                # Render sword icon cleanly inside a matching circular ring
                ring_col = COL_AMBER if (is_active or is_hovered) else QColor(246, 248, 251, 242)
                border_col = COL_AMBER if (is_active or is_hovered) else QColor(120, 126, 134, 210)
                p.setBrush(ring_col)
                p.setPen(QPen(border_col, 2.5))
                p.drawEllipse(r.adjusted(2, 2, -2, -2))
                if not pm.isNull():
                    p.drawPixmap(r.adjusted(12, 12, -12, -12), pm, QRectF(pm.rect()))
            elif not pm.isNull():
                p.drawPixmap(r, pm, QRectF(pm.rect()))
            self._hit_rects.append((r, act))
            if is_active:
                active_center_y = r.center().y()

        # Slide-out submenu strip aligned dynamically to the selected circle
        if self._active_ring is not None:
            items = ring_groups[self._active_ring]
            row_h = 54.0
            menu_h = row_h * len(items) + 16.0
            target_y = active_center_y - menu_h * 0.5
            # Clamp cleanly inside viewport
            target_y = max(24.0, min(self.height() - menu_h - 24.0, target_y))
            if self._submenu_y is None:
                self._submenu_y = target_y
            else:
                self._submenu_y += (target_y - self._submenu_y) * 0.35

            menu_x = col_x + 86.0
            menu_rect = QRectF(menu_x, self._submenu_y, 268.0, menu_h)

            # Iconic SAO amber pointer triangle connecting active circle to submenu
            tri = QPolygonF([
                QPointF(menu_x - 14.0, active_center_y),
                QPointF(menu_x, active_center_y - 10.0),
                QPointF(menu_x, active_center_y + 10.0),
            ])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(COL_AMBER)
            p.drawPolygon(tri)

            self._draw_shadow_rect(p, menu_rect, COL_CARD_BG, COL_BORDER)
            for i, (act, label) in enumerate(items):
                rr = QRectF(menu_rect.x(), menu_rect.y() + 8 + i * row_h, menu_rect.width(), row_h)
                hovered = act != "noop" and self._hover_action == act
                p.fillRect(rr, COL_AMBER if hovered else QColor(247, 248, 250, 240))
                if act in self._menu_icons:
                    off_pm, on_pm = self._menu_icons[act]
                    pm = on_pm if hovered else off_pm
                    if not pm.isNull():
                        p.drawPixmap(QRectF(rr.x() + 18, rr.y() + 10, 34, 34), pm, QRectF(pm.rect()))
                p.setFont(self._font_md)
                p.setPen(COL_WHITE if hovered else (COL_TEXT_MUTED if act == "noop" else COL_TEXT))
                text_x = rr.x() + (66 if act in self._menu_icons else 22)
                p.drawText(
                    QRectF(text_x, rr.y(), rr.right() - text_x - 12, rr.height()),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    label,
                )
                if act != "noop":
                    self._hit_rects.append((rr, act))
        else:
            self._submenu_y = None

    def _paint_equipment(self, p: QPainter, cx: float, cy: float) -> None:
        name, _, desc, available = EQUIPMENT_SLOTS[self._equip_idx]
        # Shift left slightly when side O/X confirmation card is open
        offset_x = -125.0 if self._equip_confirm_open else 0.0
        top = QRectF(cx - 210 + offset_x, cy - 195, 420, 195)
        self._draw_shadow_rect(p, top, COL_CARD_BG, COL_BORDER)
        p.fillRect(QRectF(top.x(), top.bottom() - 4, top.width(), 4), COL_AMBER)

        p.setFont(self._font_sm)
        p.setPen(COL_TEXT_MUTED)
        p.drawText(QRectF(top.x(), top.y() + 14, top.width(), 24), Qt.AlignmentFlag.AlignCenter, "EQUIPMENT")

        pm = self._equip_icons[self._equip_idx]
        if not pm.isNull():
            p.drawPixmap(QRectF(top.center().x() - 38, top.y() + 46, 76, 76), pm, QRectF(pm.rect()))

        p.setFont(self._font_lg)
        p.setPen(COL_TEXT)
        p.drawText(QRectF(top.x(), top.y() + 132, top.width(), 46), Qt.AlignmentFlag.AlignCenter, name)

        footer = QRectF(top.x(), top.bottom(), top.width(), 205)
        self._draw_shadow_rect(p, footer, COL_CARD_FOOTER, COL_BORDER)
        p.setFont(self._font_sm)
        p.setPen(COL_TEXT)
        p.drawText(
            QRectF(footer.x() + 22, footer.y() + 12, footer.width() - 44, 44),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            desc,
        )

        self._paint_button(p, QRectF(top.x() + 20, footer.y() + 58, 180, 40), "< PREV", "prev")
        self._paint_button(p, QRectF(top.x() + 220, footer.y() + 58, 180, 40), "NEXT >", "next")

        if not available:
            sel_label = "LOCKED"
        elif self._sword.equipped:
            sel_label = "UNEQUIP"
        else:
            sel_label = "EQUIP (O/X)"
        self._paint_button(p, QRectF(top.x() + 20, footer.y() + 106, 380, 40), sel_label, "equip_select")
        self._paint_button(p, QRectF(top.x() + 20, footer.y() + 154, 380, 38), "BACK", "back")

        # Side O / X confirmation card (authentic SAO Alert style)
        if self._equip_confirm_open:
            sc_x = top.right() + 24.0
            sc_w = 240.0
            header = QRectF(sc_x, cy - 115, sc_w, 56)
            body = QRectF(sc_x, header.bottom(), sc_w, 66)
            btns = QRectF(sc_x, body.bottom(), sc_w, 108)
            self._draw_shadow_rect(p, header, COL_ALERT_HEADER, COL_BORDER)
            self._draw_shadow_rect(p, body, COL_ALERT_BODY, COL_BORDER)
            self._draw_shadow_rect(p, btns, COL_ALERT_FOOTER, COL_BORDER)

            p.setFont(self._font_title)
            p.setPen(COL_TEXT)
            p.drawText(header, Qt.AlignmentFlag.AlignCenter, "Equip?")
            p.setFont(self._font_sm)
            p.drawText(body, Qt.AlignmentFlag.AlignCenter, f"{name}\nATK 100")

            yes_r = QRectF(sc_x + 30, btns.center().y() - 34, 68, 68)
            no_r = QRectF(sc_x + 142, btns.center().y() - 34, 68, 68)
            yes_pm = self._yes_icon[1] if self._hover_action == "equip_confirm_yes" else self._yes_icon[0]
            no_pm = self._no_icon[1] if self._hover_action == "equip_confirm_no" else self._no_icon[0]
            if not yes_pm.isNull():
                p.drawPixmap(yes_r, yes_pm, QRectF(yes_pm.rect()))
            if not no_pm.isNull():
                p.drawPixmap(no_r, no_pm, QRectF(no_pm.rect()))
            self._hit_rects.append((yes_r, "equip_confirm_yes"))
            self._hit_rects.append((no_r, "equip_confirm_no"))

    def _paint_friends(self, p: QPainter, cx: float, cy: float) -> None:
        card = QRectF(cx - 245, cy - 200, 490, 400)
        self._draw_shadow_rect(p, card, COL_CARD_BG, COL_BORDER)
        p.fillRect(QRectF(card.x(), card.y(), card.width(), 4), COL_AMBER)

        p.setFont(self._font_title)
        p.setPen(COL_TEXT)
        p.drawText(QRectF(card.x(), card.y() + 14, card.width(), 34), Qt.AlignmentFlag.AlignCenter, "FRIENDS LIST")

        row_y = card.y() + 62
        row_h = 52.0
        for name, lv, loc, online in FRIENDS_LIST:
            rr = QRectF(card.x() + 20, row_y, card.width() - 40, row_h - 6)
            p.fillRect(rr, QColor(235, 239, 244, 240))
            p.setPen(QPen(COL_BORDER, 1.0))
            p.drawRect(rr)

            dot_col = QColor(88, 196, 48) if online else QColor(150, 155, 162)
            p.setBrush(dot_col)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(rr.x() + 20, rr.center().y()), 6, 6)

            p.setFont(self._font_md)
            p.setPen(COL_TEXT)
            p.drawText(QPointF(rr.x() + 38, rr.center().y() + 6), name)

            p.setFont(self._font_xs)
            p.setPen(COL_TEXT_MUTED)
            p.drawText(
                QRectF(rr.x() + 150, rr.y(), rr.width() - 166, rr.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                f"{lv}  •  {loc}",
            )
            row_y += row_h

        self._paint_button(p, QRectF(cx - 200, card.bottom() - 56, 400, 40), "BACK", "back")

    def _paint_full_map(self, p: QPainter, cx: float, cy: float) -> None:
        card = QRectF(cx - 330, cy - 230, 660, 460)
        self._draw_shadow_rect(p, card, COL_CARD_BG, COL_BORDER)
        p.fillRect(QRectF(card.x(), card.y(), card.width(), 4), COL_AMBER)

        p.setFont(self._font_title)
        p.setPen(COL_TEXT)
        p.drawText(QRectF(card.x(), card.y() + 12, card.width(), 34), Qt.AlignmentFlag.AlignCenter, "AREA MAP")

        canvas = QRectF(card.x() + 24, card.y() + 56, card.width() - 48, card.height() - 126)
        p.fillRect(canvas, QColor(222, 228, 236, 240))
        p.setPen(QPen(QColor(180, 190, 204, 150), 1.0))
        step = 42.0
        x = canvas.x() + step
        while x < canvas.right():
            p.drawLine(QPointF(x, canvas.y()), QPointF(x, canvas.bottom()))
            x += step
        y = canvas.y() + step
        while y < canvas.bottom():
            p.drawLine(QPointF(canvas.x(), y), QPointF(canvas.right(), y))
            y += step

        # Compass labels & player marker
        p.setFont(self._font_sm)
        p.setPen(COL_TEXT_MUTED)
        p.drawText(QRectF(canvas.center().x() - 16, canvas.y() + 6, 32, 20), Qt.AlignmentFlag.AlignCenter, "N")
        p.drawText(QRectF(canvas.center().x() - 16, canvas.bottom() - 26, 32, 20), Qt.AlignmentFlag.AlignCenter, "S")
        p.drawText(QRectF(canvas.x() + 8, canvas.center().y() - 10, 20, 20), Qt.AlignmentFlag.AlignCenter, "W")
        p.drawText(QRectF(canvas.right() - 28, canvas.center().y() - 10, 20, 20), Qt.AlignmentFlag.AlignCenter, "E")
        p.drawText(canvas, Qt.AlignmentFlag.AlignCenter, "(No map data loaded)")

        # Player dot
        p.setBrush(COL_AMBER)
        p.setPen(QPen(COL_TEXT, 1.5))
        p.drawEllipse(canvas.center(), 7, 7)

        self._paint_button(p, QRectF(cx - 200, card.bottom() - 56, 400, 40), "BACK", "back")

    def _paint_settings(self, p: QPainter, cx: float, cy: float) -> None:
        card = QRectF(cx - 210, cy - 140, 420, 280)
        self._draw_shadow_rect(p, card, COL_CARD_BG, COL_BORDER)
        p.fillRect(QRectF(card.x(), card.y(), card.width(), 4), COL_AMBER)

        p.setFont(self._font_title)
        p.setPen(COL_TEXT)
        p.drawText(QRectF(card.x(), card.y() + 20, card.width(), 36), Qt.AlignmentFlag.AlignCenter, "SETTINGS")

        p.setFont(self._font_sm)
        p.drawText(QPointF(card.x() + 30, card.y() + 88), "Cursor Smoothing:  1€ Filter (min_cutoff=1.4, beta=0.08)")
        p.drawText(QPointF(card.x() + 30, card.y() + 124), "Pinch Ratio:  Engage 0.32  /  Release 0.45")
        p.drawText(QPointF(card.x() + 30, card.y() + 160), "Menu Toggle:  2-Finger Down (Open) / Up (Close)")

        self._paint_button(p, QRectF(cx - 180, card.bottom() - 62, 360, 42), "BACK", "back")

    def _paint_logout(self, p: QPainter, cx: float, cy: float) -> None:
        header = QRectF(cx - 220, cy - 175, 440, 74)
        body = QRectF(cx - 220, header.bottom(), 440, 154)
        footer = QRectF(cx - 220, body.bottom(), 440, 122)

        self._draw_shadow_rect(p, header, COL_ALERT_HEADER, COL_BORDER)
        self._draw_shadow_rect(p, body, COL_ALERT_BODY, COL_BORDER)
        self._draw_shadow_rect(p, footer, COL_ALERT_FOOTER, COL_BORDER)

        p.setFont(self._font_lg)
        p.setPen(COL_TEXT)
        p.drawText(header, Qt.AlignmentFlag.AlignCenter, "Alert")

        p.setFont(self._font_md)
        p.setPen(COL_TEXT)
        p.drawText(body, Qt.AlignmentFlag.AlignCenter, "Log Out of Augma HUD?\nPress O to confirm or X to cancel.")

        yes_rect = QRectF(cx - 138, footer.center().y() - 38, 76, 76)
        no_rect = QRectF(cx + 62, footer.center().y() - 38, 76, 76)
        yes_pm = self._yes_icon[1] if self._hover_action == "yes" else self._yes_icon[0]
        no_pm = self._no_icon[1] if self._hover_action == "no" else self._no_icon[0]
        if not yes_pm.isNull():
            p.drawPixmap(yes_rect, yes_pm, QRectF(yes_pm.rect()))
        if not no_pm.isNull():
            p.drawPixmap(no_rect, no_pm, QRectF(no_pm.rect()))
        self._hit_rects.append((yes_rect, "yes"))
        self._hit_rects.append((no_rect, "no"))

    def _paint_button(self, p: QPainter, rect: QRectF, label: str, action: str) -> None:
        hovered = self._hover_action == action
        p.fillRect(rect, COL_AMBER if hovered else QColor(247, 248, 250, 245))
        p.setPen(QPen(COL_BORDER, 1.0))
        p.drawRect(rect)
        p.setFont(self._font_md)
        p.setPen(COL_WHITE if hovered else COL_TEXT)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        self._hit_rects.append((rect, action))

    def _paint_cursor(self, p: QPainter) -> None:
        r = 10.0 if not self._pinch_active else 7.0
        col = COL_AMBER if self._pinch_active else COL_WHITE
        pt = QPointF(self._cursor_x, self._cursor_y)
        p.setBrush(col)
        p.setPen(QPen(QColor(0, 0, 0, 140), 1.5))
        p.drawEllipse(pt, r, r)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._sock.close()
        super().closeEvent(event)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Native Python SAO swipe-down HUD overlay")
    parser.add_argument("--config", type=Path, default=Path("config/default.yaml"))
    parser.add_argument("--opaque", action="store_true", help="Use dark backdrop instead of transparent overlay")
    parser.add_argument("--skip-login", action="store_true", help="Skip the login screen and launch directly into the HUD")
    parser.add_argument("--with-vision", action="store_true", help="Run the webcam vision service in the background")
    parser.add_argument("--debug-vision", action="store_true", help="Show OpenCV debug window when using --with-vision")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    cfg = load_config(args.config if args.config.exists() else None)

    if args.with_vision:
        from augma_vision.main import run as run_vision

        t = threading.Thread(
            target=run_vision,
            kwargs={"config": cfg, "debug": args.debug_vision},
            name="augma-vision-bg",
            daemon=True,
        )
        t.start()

    app = QApplication(sys.argv[:1])
    win = SaoHudWindow(
        host=cfg.transport.host,
        port=cfg.transport.port,
        opaque=args.opaque,
        skip_login=args.skip_login,
    )
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
