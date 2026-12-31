"""Authentic SAO Login UI, pop-out GUI virtual keyboard, and Link Start animation.

Uses `SAO_Login_Tech-Circle_v1.000.png` and `SAOWelcomeTT-Bold.ttf` copied into
`hud_client/assets/`. Supports hand-pinch cursor, mouse click, and physical keys.
"""

from __future__ import annotations

import math
from enum import Enum, auto
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen, QPixmap

EXPECTED_USERNAME = "Syorin"
EXPECTED_PASSWORD = "pwd"

# Authentic SAO login palette
COL_LOGIN_BLUE = QColor(0, 130, 198, 240)
COL_LOGIN_BORDER = QColor(150, 165, 178, 235)
COL_FIELD_BG = QColor(255, 255, 255, 250)
COL_FIELD_TEXT = QColor(36, 42, 50, 255)
COL_AMBER = QColor(237, 166, 0, 252)
COL_WHITE = QColor(255, 255, 255, 255)
COL_KEY_BG = QColor(246, 248, 251, 244)
COL_KEY_SPECIAL = QColor(220, 228, 238, 244)
COL_KEY_ENTER = QColor(0, 152, 224, 248)
COL_KEY_TEXT = QColor(45, 52, 60, 255)
COL_ERROR = QColor(255, 224, 128, 255)

_KB_ROWS: tuple[tuple[str, ...], ...] = (
    ("1", "2", "3", "4", "5", "6", "7", "8", "9", "0"),
    ("q", "w", "e", "r", "t", "y", "u", "i", "o", "p"),
    ("a", "s", "d", "f", "g", "h", "j", "k", "l", "BKSP"),
    ("SHIFT", "z", "x", "c", "v", "b", "n", "m", "CLR", "ENTER"),
)


class LoginPhase(Enum):
    LOGIN = auto()
    LINK_ANIM = auto()
    AUTHENTICATED = auto()


class SaoLoginOverlay:
    """Self-contained stateful renderer + input controller for Milestone 4."""

    ANIM_DURATION_S = 2.3

    def __init__(self, assets_dir: Path, *, skip_login: bool = False) -> None:
        self.phase = LoginPhase.AUTHENTICATED if skip_login else LoginPhase.LOGIN
        self.username = ""
        self.password = ""
        self.active_field: str | None = "username"  # None | "username" | "password"
        self.keyboard_open = False
        self.shift_active = True  # Helpful default since "Syorin" starts uppercase
        self.error_text = ""

        self._kb_anim = 0.0
        self._shake_t = 0.0
        self._blink_t = 0.0
        self._link_t = 0.0
        self._tech_circle = QPixmap()
        self._load_assets(assets_dir)

    def _load_assets(self, assets_dir: Path) -> None:
        circle_path = assets_dir / "login" / "SAO_Login_Tech-Circle_v1.000.png"
        if circle_path.is_file():
            self._tech_circle = QPixmap(str(circle_path))

        reg_path = assets_dir / "fonts" / "SAOUITT-Regular.ttf"
        bold_path = assets_dir / "fonts" / "SAOUITT-Bold.ttf"
        welcome_path = assets_dir / "fonts" / "SAOWelcomeTT-Bold.ttf"

        reg_fam = self._add_font(reg_path, "Segoe UI")
        bold_fam = self._add_font(bold_path, "Segoe UI")
        welcome_fam = self._add_font(welcome_path, bold_fam)

        self._font_title = QFont(bold_fam, 30)
        self._font_label = QFont(reg_fam, 15)
        self._font_field = QFont(bold_fam, 16)
        self._font_key = QFont(bold_fam, 14)
        self._font_welcome = QFont(welcome_fam, 34)
        self._font_sub = QFont(bold_fam, 16)

    @staticmethod
    def _add_font(path: Path, fallback: str) -> str:
        if path.is_file():
            fid = QFontDatabase.addApplicationFont(str(path))
            fams = QFontDatabase.applicationFontFamilies(fid)
            if fams:
                return fams[0]
        return fallback

    def tick(self, dt: float) -> bool:
        """Advance animations. Returns True on the frame login finishes."""
        self._blink_t += dt
        if self._shake_t > 0.0:
            self._shake_t = max(0.0, self._shake_t - dt)

        kb_target = 1.0 if (self.phase is LoginPhase.LOGIN and self.keyboard_open) else 0.0
        self._kb_anim += (kb_target - self._kb_anim) * (1.0 - math.exp(-15.0 * dt))

        if self.phase is LoginPhase.LINK_ANIM:
            self._link_t += dt
            if self._link_t >= self.ANIM_DURATION_S:
                self.phase = LoginPhase.AUTHENTICATED
                return True
        return False

    def handle_action(self, action: str) -> bool:
        """Handle a click/pinch action emitted from hit_rects. Returns True if consumed."""
        if self.phase is not LoginPhase.LOGIN:
            return False

        if action == "login_field_user":
            self.active_field = "username"
            self.keyboard_open = True
            self.error_text = ""
            return True
        if action == "login_field_pass":
            self.active_field = "password"
            self.keyboard_open = True
            self.error_text = ""
            return True
        if action == "login_submit":
            self.submit()
            return True
        if action == "kb_close":
            self.keyboard_open = False
            return True
        if action.startswith("key:"):
            key = action[4:]
            self._press_virtual_key(key)
            return True
        return False

    def handle_physical_key(self, key: int, text: str) -> bool:
        """Support physical keyboard typing alongside the pop-out GUI keyboard."""
        if self.phase is not LoginPhase.LOGIN:
            return False

        if key == Qt.Key.Key_Tab:
            self.active_field = "password" if self.active_field == "username" else "username"
            self.keyboard_open = True
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.active_field == "username" and self.username and not self.password:
                self.active_field = "password"
                self.keyboard_open = True
            else:
                self.submit()
            return True
        if key == Qt.Key.Key_Backspace:
            self._backspace()
            return True
        if text and text.isprintable() and key != Qt.Key.Key_Escape:
            if self.active_field is None:
                self.active_field = "username"
            self.keyboard_open = True
            self._append_char(text)
            return True
        return False

    def _press_virtual_key(self, key: str) -> None:
        self.error_text = ""
        if key == "SHIFT":
            self.shift_active = not self.shift_active
        elif key == "BKSP":
            self._backspace()
        elif key == "CLR":
            if self.active_field == "username":
                self.username = ""
            elif self.active_field == "password":
                self.password = ""
        elif key == "ENTER":
            if self.active_field == "username" and not self.password:
                self.active_field = "password"
            else:
                self.submit()
        else:
            ch = key.upper() if (self.shift_active and key.isalpha()) else key
            self._append_char(ch)
            if self.shift_active and key.isalpha():
                self.shift_active = False

    def _append_char(self, ch: str) -> None:
        if self.active_field == "username":
            if len(self.username) < 20:
                self.username += ch
        elif self.active_field == "password":
            if len(self.password) < 24:
                self.password += ch

    def _backspace(self) -> None:
        if self.active_field == "username":
            self.username = self.username[:-1]
        elif self.active_field == "password":
            self.password = self.password[:-1]

    def submit(self) -> bool:
        if self.username == EXPECTED_USERNAME and self.password == EXPECTED_PASSWORD:
            self.error_text = ""
            self.keyboard_open = False
            self.phase = LoginPhase.LINK_ANIM
            self._link_t = 0.0
            return True
        self.error_text = "Invalid account or password"
        self._shake_t = 0.35
        return False

    # ── Painting ───────────────────────────────────────────────────────────

    def paint(
        self,
        p: QPainter,
        width: float,
        height: float,
        hover_action: str | None,
        hit_rects: list[tuple[QRectF, str]],
    ) -> None:
        if self.phase is LoginPhase.LOGIN:
            self._paint_login_screen(p, width, height, hover_action, hit_rects)
        elif self.phase is LoginPhase.LINK_ANIM:
            self._paint_link_animation(p, width, height)

    def _paint_login_screen(
        self,
        p: QPainter,
        width: float,
        height: float,
        hover_action: str | None,
        hit_rects: list[tuple[QRectF, str]],
    ) -> None:
        cx = width * 0.5
        # Lift login box smoothly when GUI keyboard slides open
        cy = height * (0.48 - 0.17 * self._kb_anim)
        shake_x = math.sin(self._shake_t * 50.0) * 10.0 * (self._shake_t / 0.35) if self._shake_t > 0 else 0.0

        card = QRectF(cx - 275 + shake_x, cy - 118, 550, 236)

        # Soft drop shadow + authentic SAO blue rounded login card
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 95))
        p.drawRoundedRect(card.translated(0, 6), 16, 16)

        p.setBrush(COL_LOGIN_BLUE)
        p.setPen(QPen(COL_LOGIN_BORDER, 3.0))
        p.drawRoundedRect(card, 16, 16)

        # Title "Log in_::"
        p.setFont(self._font_title)
        p.setPen(COL_WHITE)
        p.drawText(
            QRectF(card.x() + 28, card.y() + 24, 195, 62),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            "Log in_::",
        )

        # Fields
        fx = card.x() + 236
        fw = 282.0
        user_rect = QRectF(fx, card.y() + 50, fw, 38)
        pass_rect = QRectF(fx, card.y() + 120, fw, 38)

        p.setFont(self._font_label)
        p.setPen(COL_WHITE)
        p.drawText(QPointF(fx, card.y() + 42), ":account")
        p.drawText(QPointF(fx, card.y() + 112), ":password")

        caret = "_" if int(self._blink_t * 2.2) % 2 == 0 else ""
        self._draw_input_box(
            p,
            user_rect,
            self.username + (caret if self.active_field == "username" else ""),
            active=self.active_field == "username",
            hovered=hover_action == "login_field_user",
        )
        masked = "*" * len(self.password)
        self._draw_input_box(
            p,
            pass_rect,
            masked + (caret if self.active_field == "password" else ""),
            active=self.active_field == "password",
            hovered=hover_action == "login_field_pass",
        )
        hit_rects.append((user_rect, "login_field_user"))
        hit_rects.append((pass_rect, "login_field_pass"))

        # Error text
        if self.error_text:
            p.setFont(self._font_label)
            p.setPen(COL_ERROR)
            p.drawText(
                QRectF(card.x() + 24, card.bottom() - 56, 260, 32),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self.error_text,
            )

        # LINK START submit button
        submit_rect = QRectF(fx + fw - 138, card.bottom() - 58, 138, 38)
        hovered = hover_action == "login_submit"
        p.setBrush(COL_AMBER if hovered else QColor(255, 255, 255, 240))
        p.setPen(QPen(COL_WHITE, 1.5))
        p.drawRoundedRect(submit_rect, 6, 6)
        p.setFont(self._font_key)
        p.setPen(COL_WHITE if hovered else COL_LOGIN_BLUE)
        p.drawText(submit_rect, Qt.AlignmentFlag.AlignCenter, "LINK START")
        hit_rects.append((submit_rect, "login_submit"))

        # Hint when keyboard is collapsed
        if not self.keyboard_open:
            p.setFont(self._font_label)
            p.setPen(QColor(235, 245, 255, 210))
            p.drawText(
                QRectF(0, card.bottom() + 18, width, 28),
                Qt.AlignmentFlag.AlignCenter,
                "Click or pinch :account / :password to open the keyboard",
            )

        # Slide-up pop-out GUI keyboard
        if self._kb_anim > 0.03:
            self._paint_virtual_keyboard(p, width, height, hover_action, hit_rects)

    def _draw_input_box(
        self,
        p: QPainter,
        rect: QRectF,
        text: str,
        *,
        active: bool,
        hovered: bool,
    ) -> None:
        p.setBrush(COL_FIELD_BG)
        if active or hovered:
            p.setPen(QPen(COL_AMBER, 3.0))
        else:
            p.setPen(QPen(QColor(200, 215, 228, 220), 1.0))
        p.drawRoundedRect(rect, 4, 4)

        p.setFont(self._font_field)
        p.setPen(COL_FIELD_TEXT)
        p.drawText(
            rect.adjusted(10, 0, -10, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            text,
        )

    def _paint_virtual_keyboard(
        self,
        p: QPainter,
        width: float,
        height: float,
        hover_action: str | None,
        hit_rects: list[tuple[QRectF, str]],
    ) -> None:
        kb_w = 780.0
        kb_h = 264.0
        kb_x = (width - kb_w) * 0.5
        rest_y = height - kb_h - 32.0
        kb_y = rest_y + (1.0 - self._kb_anim) * 140.0

        p.save()
        p.setOpacity(max(0.0, min(1.0, self._kb_anim)))

        panel = QRectF(kb_x, kb_y, kb_w, kb_h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 95))
        p.drawRoundedRect(panel.translated(0, 5), 12, 12)

        p.setBrush(QColor(18, 30, 44, 232))
        p.setPen(QPen(QColor(0, 178, 238, 210), 2.0))
        p.drawRoundedRect(panel, 12, 12)

        # Tiny Hide button in top-right corner
        hide_rect = QRectF(panel.right() - 88, panel.y() + 6, 76, 22)
        p.setBrush(COL_AMBER if hover_action == "kb_close" else QColor(255, 255, 255, 38))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(hide_rect, 4, 4)
        p.setFont(QFont(self._font_label.family(), 11))
        p.setPen(COL_WHITE)
        p.drawText(hide_rect, Qt.AlignmentFlag.AlignCenter, "HIDE")
        hit_rects.append((hide_rect, "kb_close"))

        gap = 8.0
        pad_x = 16.0
        start_y = kb_y + 34.0
        row_h = 48.0

        for r_idx, row in enumerate(_KB_ROWS):
            total_w = kb_w - 2 * pad_x
            key_w = (total_w - gap * (len(row) - 1)) / len(row)
            y = start_y + r_idx * (row_h + gap)
            for c_idx, key in enumerate(row):
                x = kb_x + pad_x + c_idx * (key_w + gap)
                kr = QRectF(x, y, key_w, row_h)
                act = f"key:{key}"
                hovered = hover_action == act

                if key == "ENTER":
                    bg = COL_AMBER if hovered else COL_KEY_ENTER
                    fg = COL_WHITE
                elif key == "SHIFT":
                    bg = COL_AMBER if (hovered or self.shift_active) else COL_KEY_SPECIAL
                    fg = COL_WHITE if (hovered or self.shift_active) else COL_KEY_TEXT
                elif key in ("BKSP", "CLR"):
                    bg = COL_AMBER if hovered else COL_KEY_SPECIAL
                    fg = COL_WHITE if hovered else COL_KEY_TEXT
                else:
                    bg = COL_AMBER if hovered else COL_KEY_BG
                    fg = COL_WHITE if hovered else COL_KEY_TEXT

                p.setBrush(bg)
                p.setPen(QPen(QColor(175, 188, 202, 180), 1.0))
                p.drawRoundedRect(kr, 6, 6)

                disp = key.upper() if (self.shift_active and len(key) == 1 and key.isalpha()) else key
                p.setFont(self._font_key)
                p.setPen(fg)
                p.drawText(kr, Qt.AlignmentFlag.AlignCenter, disp)
                hit_rects.append((kr, act))

        p.restore()

    def _paint_link_animation(self, p: QPainter, width: float, height: float) -> None:
        t = min(1.0, self._link_t / self.ANIM_DURATION_S)
        cx = width * 0.5
        cy = height * 0.5

        # Deep dive vignette backdrop
        bg_alpha = int(min(220, 140 + 80 * math.sin(t * math.pi)))
        p.fillRect(QRectF(0, 0, width, height), QColor(10, 22, 38, bg_alpha))

        # Expanding concentric speed rings
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(4):
            phase = (t * 2.4 + i * 0.25) % 1.0
            rad = 90.0 + phase * max(width, height) * 0.6
            alpha = int((1.0 - phase) * 190)
            p.setPen(QPen(QColor(60, 210, 255, alpha), 3.0))
            p.drawEllipse(QPointF(cx, cy), rad, rad)

        # Rotating SAO_Login_Tech-Circle
        if not self._tech_circle.isNull():
            p.save()
            p.translate(cx, cy)
            scale = 0.35 + t * 1.15
            p.rotate(t * 260.0)
            p.setOpacity(max(0.0, min(1.0, math.sin(t * math.pi) * 1.25)))
            sz = min(width, height) * 0.85 * scale
            p.drawPixmap(QRectF(-sz * 0.5, -sz * 0.5, sz, sz), self._tech_circle, QRectF(self._tech_circle.rect()))
            p.restore()

        # Welcome text
        text_alpha = int(max(0.0, min(1.0, math.sin(t * math.pi) * 1.4)) * 255)
        p.setFont(self._font_welcome)
        p.setPen(QColor(255, 255, 255, text_alpha))
        p.drawText(
            QRectF(0, cy - 36, width, 64),
            Qt.AlignmentFlag.AlignCenter,
            "LINK START",
        )
        p.setFont(self._font_sub)
        p.setPen(QColor(135, 225, 255, text_alpha))
        p.drawText(
            QRectF(0, cy + 32, width, 36),
            Qt.AlignmentFlag.AlignCenter,
            f"Welcome, {self.username}",
        )

        # Smooth white flash handoff at the end of the dive
        if t > 0.72:
            flash = (t - 0.72) / 0.28
            p.fillRect(QRectF(0, 0, width, height), QColor(255, 255, 255, int(flash * 235)))
