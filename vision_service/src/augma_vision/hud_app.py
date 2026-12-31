"""Native Python (PySide6) Sword Art Online swipe-down HUD overlay.

Listens to the 72-byte UDP stream on 127.0.0.1:9000 and renders the authentic
SAO Aincrad menu using the copied `SAO_` fonts and icons from `hud_client/assets/`.

Run:
    uv run augma-hud                 # Transparent overlay listening on UDP :9000
    uv run augma-hud --with-vision   # Launches camera + vision service in-process
    uv run augma-hud --opaque        # Solid dark backdrop for easy desktop testing

Keyboard fallbacks:
    Enter / Space : Toggle menu (SWIPE_DOWN)
    Left / Right  : Cycle equipment slots (SWIPE_LEFT / SWIPE_RIGHT)
    Esc           : Close menu / quit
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
)
from PySide6.QtWidgets import QApplication, QWidget

from augma_vision.config import load_config
from augma_vision.gestures import GestureEvent
from augma_vision.transport import (
    FLAG_HAND_PRESENT,
    FLAG_PINCH_ACTIVE,
    HudPacket,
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
COL_AMBER_DARK = QColor(209, 138, 0, 255)
COL_TEXT = QColor(71, 77, 82, 255)
COL_TEXT_MUTED = QColor(135, 140, 148, 255)
COL_WHITE = QColor(255, 255, 255, 255)
COL_BORDER = QColor(190, 195, 204, 215)
COL_SHADOW = QColor(0, 0, 0, 62)
COL_CRIMSON = QColor(219, 51, 92, 255)

EQUIPMENT_SLOTS: tuple[tuple[str, str, str], ...] = (
    (
        "Elucidator",
        "One-Handed Straight Sword.png",
        "One-Handed Straight Sword — balanced attack speed & guard.",
    ),
    (
        "Dark Repulser",
        "Dual Blades.png",
        "Dual Blades — extra skill bonus, high combo velocity.",
    ),
    (
        "Lambent Light",
        "Parrying.png",
        "Parrying — enhanced deflection window and counter rate.",
    ),
    (
        "Blue Rose Sword",
        "Blade Throwing.png",
        "Blade Throwing — rapid mid-range projectile blades.",
    ),
    (
        "Night Sky Blade",
        "Battle Healing.png",
        "Battle Healing — passive HP recovery boost over time.",
    ),
)


class MenuState(Enum):
    CLOSED = auto()
    MAIN = auto()
    EQUIPMENT = auto()
    SETTINGS = auto()
    LOGOUT = auto()


def _load_pixmap(rel_path: str) -> QPixmap:
    p = _ASSETS_DIR / rel_path
    if not p.is_file():
        return QPixmap()
    return QPixmap(str(p))


class SaoHudWindow(QWidget):
    """Frameless, transparent, 60 Hz SAO swipe-down HUD overlay."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 9000,
        opaque: bool = False,
        width: int = 1280,
        height: int = 720,
    ) -> None:
        super().__init__()
        self._opaque = opaque
        self._host = host
        self._port = port

        self.setWindowTitle("SAO Augma HUD (Python)")
        self.resize(width, height)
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

        # Non-blocking UDP socket
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((host, port))
        self._sock.setblocking(False)

        # HUD state
        self._state = MenuState.MAIN if opaque else MenuState.CLOSED
        self._equip_idx = 0
        self._anim = 1.0 if self._state != MenuState.CLOSED else 0.0
        self._last_pkt: HudPacket | None = None
        self._pkts_received = 0
        self._cursor_x = width * 0.5
        self._cursor_y = height * 0.5
        self._target_x = self._cursor_x
        self._target_y = self._cursor_y
        self._hand_present = False
        self._pinch_active = False
        self._dwell_progress = 0.0
        self._last_tick = time.perf_counter()

        # Clickable hit-rects rebuilt every frame: list[(QRectF, action_name)]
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
        self._font_sm = QFont(reg_family, 12)
        self._font_md = QFont(bold_family, 16)
        self._font_lg = QFont(bold_family, 22)
        self._font_title = QFont(bold_family, 18)

    def _load_icons(self) -> None:
        self._ring_icons = [
            (_load_pixmap("icons/ringed/Ringed Man.png"), _load_pixmap("icons/ringed/Ringed Man_on.png")),
            (_load_pixmap("icons/ringed/Ringed Men.png"), _load_pixmap("icons/ringed/Ringed Men.png")),
            (_load_pixmap("icons/ringed/Ringed Message.png"), _load_pixmap("icons/ringed/Ringed Message.png")),
            (_load_pixmap("icons/ringed/Ringed Location.png"), _load_pixmap("icons/ringed/Ringed Location.png")),
            (_load_pixmap("icons/ringed/Ringed Config.png"), _load_pixmap("icons/ringed/Ringed Config_on.png")),
        ]
        self._menu_icons = {
            "equip": (_load_pixmap("icons/menu/Equipment.png"), _load_pixmap("icons/menu/Equipment_on.png")),
            "settings": (_load_pixmap("icons/menu/Option.png"), _load_pixmap("icons/menu/Option_on.png")),
            "logout": (_load_pixmap("icons/menu/Logout.png"), _load_pixmap("icons/menu/Logout_on.png")),
        }
        self._yes_icon = (_load_pixmap("icons/buttons/Yes.png"), _load_pixmap("icons/buttons/Yes_on.png"))
        self._no_icon = (_load_pixmap("icons/buttons/No.png"), _load_pixmap("icons/buttons/No_on.png"))
        self._silhouette = _load_pixmap("icons/SAO_Man.png")
        self._equip_icons = [_load_pixmap(f"icons/skills/{icon}") for _, icon, _ in EQUIPMENT_SLOTS]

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

            ev = GestureEvent(pkt.event_code)
            if ev is not GestureEvent.NONE:
                self._handle_gesture(ev)

    def _handle_gesture(self, ev: GestureEvent) -> None:
        if ev is GestureEvent.SWIPE_DOWN:
            if self._state is MenuState.CLOSED:
                self._state = MenuState.MAIN
        elif ev is GestureEvent.SWIPE_UP:
            if self._state is not MenuState.CLOSED:
                self._state = MenuState.CLOSED
        elif ev is GestureEvent.SWIPE_LEFT:
            if self._state in (MenuState.MAIN, MenuState.EQUIPMENT):
                self._state = MenuState.EQUIPMENT
                self._equip_idx = (self._equip_idx - 1) % len(EQUIPMENT_SLOTS)
        elif ev is GestureEvent.SWIPE_RIGHT:
            if self._state in (MenuState.MAIN, MenuState.EQUIPMENT):
                self._state = MenuState.EQUIPMENT
                self._equip_idx = (self._equip_idx + 1) % len(EQUIPMENT_SLOTS)
        elif ev is GestureEvent.PINCH_DOWN:
            if self._hover_action:
                self._trigger_action(self._hover_action)
        elif ev is GestureEvent.LOGOUT_CONFIRM:
            if self._state is MenuState.LOGOUT:
                QApplication.quit()
            elif self._state is not MenuState.CLOSED:
                self._state = MenuState.LOGOUT

    def _trigger_action(self, action: str) -> None:
        if action == "equip":
            self._state = MenuState.EQUIPMENT
        elif action == "settings":
            self._state = MenuState.SETTINGS
        elif action == "logout":
            self._state = MenuState.LOGOUT
        elif action == "prev":
            self._equip_idx = (self._equip_idx - 1) % len(EQUIPMENT_SLOTS)
        elif action == "next":
            self._equip_idx = (self._equip_idx + 1) % len(EQUIPMENT_SLOTS)
        elif action == "back":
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
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._handle_gesture(GestureEvent.SWIPE_DOWN)
        elif key == Qt.Key.Key_Left:
            self._handle_gesture(GestureEvent.SWIPE_LEFT)
        elif key == Qt.Key.Key_Right:
            self._handle_gesture(GestureEvent.SWIPE_RIGHT)
        elif key == Qt.Key.Key_Escape:
            if self._state is MenuState.CLOSED:
                QApplication.quit()
            else:
                self._state = MenuState.CLOSED

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._hand_present:
            self._target_x = event.position().x()
            self._target_y = event.position().y()
            self._cursor_x = self._target_x
            self._cursor_y = self._target_y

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

        # Subtle top-left status badge
        p.setFont(self._font_sm)
        infer_txt = f"{self._last_pkt.infer_latency_us / 1000.0:.1f} ms" if self._last_pkt else "waiting"
        status = f"SAO AR HUD  |  {self._state.name}  |  UDP :{self._port}  ({infer_txt}, pkts={self._pkts_received})"
        p.setPen(QColor(0, 0, 0, 150))
        p.drawText(QPointF(19, 27), status)
        p.setPen(COL_WHITE)
        p.drawText(QPointF(18, 26), status)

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
            elif self._state is MenuState.SETTINGS:
                self._paint_settings(p, cx, cy)
            elif self._state is MenuState.LOGOUT:
                self._paint_logout(p, cx, cy)
            p.restore()

        # Cursor reticle (shown when hand is tracked)
        if self._hand_present:
            self._paint_cursor(p)

    def _paint_main_menu(self, p: QPainter, cx: float, cy: float) -> None:
        # Left Player Card
        card = QRectF(cx - 330, cy - 175, 235, 340)
        self._draw_shadow_rect(p, card, COL_CARD_BG, COL_BORDER)

        p.setFont(self._font_title)
        p.setPen(COL_TEXT)
        p.drawText(QRectF(card.x(), card.y() + 12, card.width(), 34), Qt.AlignmentFlag.AlignCenter, "PLAYER")
        p.fillRect(QRectF(card.x() + 22, card.y() + 50, card.width() - 44, 2), COL_TEXT)

        if not self._silhouette.isNull():
            p.setOpacity(p.opacity() * 0.85)
            p.drawPixmap(QRectF(card.x() + 58, card.y() + 66, 120, 175), self._silhouette, QRectF(self._silhouette.rect()))
            p.setOpacity(min(1.0, self._anim))

        footer = QRectF(card.x(), card.y() + 255, card.width(), 85)
        p.fillRect(footer, COL_CARD_FOOTER)
        p.setFont(self._font_sm)
        p.setPen(COL_TEXT)
        p.drawText(
            footer.adjusted(14, 10, -14, -10),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            "Swipe Down to toggle.\nPinch to select item.",
        )

        # Center vertical ringed icon column (5 icons from SAO_Icons_v3.300)
        col_x = cx - 64
        start_y = cy - 176
        for i, (off_pm, on_pm) in enumerate(self._ring_icons):
            r = QRectF(col_x, start_y + i * 72, 60, 60)
            use_on = i == 0 or (i == 4 and self._hover_action == "settings")
            pm = on_pm if use_on else off_pm
            if not pm.isNull():
                p.drawPixmap(r, pm, QRectF(pm.rect()))
            if i == 0:
                self._hit_rects.append((r, "equip"))
            elif i == 4:
                self._hit_rects.append((r, "settings"))

        # Right slide-out submenu strip (matches SAO_UI_v1.100)
        menu_rect = QRectF(cx + 24, cy - 92, 285, 184)
        self._draw_shadow_rect(p, menu_rect, COL_CARD_BG, COL_BORDER)
        items = (("equip", "Equipment"), ("settings", "Settings"), ("logout", "Log Out"))
        row_h = 56.0
        for i, (act, label) in enumerate(items):
            rr = QRectF(menu_rect.x(), menu_rect.y() + 8 + i * row_h, menu_rect.width(), row_h)
            hovered = self._hover_action == act
            p.fillRect(rr, COL_AMBER if hovered else QColor(247, 248, 250, 240))
            off_pm, on_pm = self._menu_icons[act]
            pm = on_pm if hovered else off_pm
            if not pm.isNull():
                p.drawPixmap(QRectF(rr.x() + 18, rr.y() + 10, 36, 36), pm, QRectF(pm.rect()))
            p.setFont(self._font_md)
            p.setPen(COL_WHITE if hovered else COL_TEXT)
            p.drawText(
                QRectF(rr.x() + 68, rr.y(), rr.width() - 80, rr.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                label,
            )
            self._hit_rects.append((rr, act))

    def _paint_equipment(self, p: QPainter, cx: float, cy: float) -> None:
        name, _, desc = EQUIPMENT_SLOTS[self._equip_idx]
        top = QRectF(cx - 210, cy - 185, 420, 195)
        self._draw_shadow_rect(p, top, COL_CARD_BG, COL_BORDER)
        p.fillRect(QRectF(top.x(), top.bottom() - 4, top.width(), 4), COL_AMBER)

        p.setFont(self._font_sm)
        p.setPen(COL_TEXT_MUTED)
        p.drawText(QRectF(top.x(), top.y() + 14, top.width(), 24), Qt.AlignmentFlag.AlignCenter, "EQUIPMENT")

        pm = self._equip_icons[self._equip_idx]
        if not pm.isNull():
            p.drawPixmap(QRectF(cx - 38, top.y() + 46, 76, 76), pm, QRectF(pm.rect()))

        p.setFont(self._font_lg)
        p.setPen(COL_TEXT)
        p.drawText(QRectF(top.x(), top.y() + 132, top.width(), 46), Qt.AlignmentFlag.AlignCenter, name)

        footer = QRectF(top.x(), top.bottom(), top.width(), 175)
        self._draw_shadow_rect(p, footer, COL_CARD_FOOTER, COL_BORDER)
        p.setFont(self._font_sm)
        p.setPen(COL_TEXT)
        p.drawText(
            QRectF(footer.x() + 22, footer.y() + 14, footer.width() - 44, 48),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            desc,
        )

        self._paint_button(p, QRectF(cx - 190, footer.y() + 68, 175, 42), "< PREV", "prev")
        self._paint_button(p, QRectF(cx + 15, footer.y() + 68, 175, 42), "NEXT >", "next")
        self._paint_button(p, QRectF(cx - 190, footer.y() + 120, 380, 40), "BACK", "back")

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
        p.drawText(QPointF(card.x() + 30, card.y() + 160), "Swipe Velocity:  Down 1.4  /  Horizontal 1.5 pw/s")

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

        # Dwell progress ring
        ring_r = QRectF(cx - 56, body.center().y() - 56, 112, 112)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(110, 115, 122, 70), 8.0))
        p.drawEllipse(ring_r)
        if self._dwell_progress > 0.01:
            p.setPen(QPen(COL_AMBER, 8.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(ring_r, 90 * 16, int(-self._dwell_progress * 360 * 16))

        p.setFont(self._font_md)
        p.setPen(COL_TEXT)
        p.drawText(body, Qt.AlignmentFlag.AlignCenter, "Log Out of Augma HUD?\nHold pinch or press O.")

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
        col = COL_CRIMSON if self._dwell_progress > 0.01 else (COL_AMBER if self._pinch_active else COL_WHITE)
        pt = QPointF(self._cursor_x, self._cursor_y)
        p.setBrush(col)
        p.setPen(QPen(QColor(0, 0, 0, 140), 1.5))
        p.drawEllipse(pt, r, r)
        if self._dwell_progress > 0.01:
            rr = QRectF(self._cursor_x - 22, self._cursor_y - 22, 44, 44)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(COL_AMBER, 4.0))
            p.drawArc(rr, 90 * 16, int(-self._dwell_progress * 360 * 16))

    def closeEvent(self, event) -> None:  # noqa: N802
        self._sock.close()
        super().closeEvent(event)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Native Python SAO swipe-down HUD overlay")
    parser.add_argument("--config", type=Path, default=Path("config/default.yaml"))
    parser.add_argument("--opaque", action="store_true", help="Use dark backdrop instead of transparent overlay")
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
    )
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
