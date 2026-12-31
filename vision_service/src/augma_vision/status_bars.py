"""Authentic Sword Art Online stepped-bevel HP and Energy HUD bars.

Inspired by `assets/SAO_Life_Gauge/sample.png`:
- Top-left player nameplate (`Syorin`) using `SAOUITT-Bold.ttf`
- Stepped diagonal HP bar shifting Green -> Yellow -> Red with trailing drain bar
- Angled cyan Energy bar tucked cleanly underneath
"""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen, QPolygonF

COL_BEZEL = QColor(38, 41, 45, 240)
COL_RIM = QColor(240, 244, 248, 220)
COL_TRACK = QColor(42, 46, 52, 165)
COL_WHITE = QColor(255, 255, 255, 255)
COL_SHADOW = QColor(0, 0, 0, 155)

COL_HP_GREEN = QColor(118, 192, 30, 245)
COL_HP_YELLOW = QColor(238, 186, 12, 245)
COL_HP_RED = QColor(220, 46, 62, 245)
COL_HP_TRAIL = QColor(255, 235, 195, 185)

COL_ENERGY = QColor(34, 190, 245, 240)
COL_ENERGY_TRAIL = QColor(180, 240, 255, 165)


class SaoStatusBars:
    """Draws and animates the player's top-left HP and Energy gauges."""

    def __init__(
        self,
        assets_dir: Path,
        *,
        max_hp: float = 1000.0,
        max_energy: float = 100.0,
    ) -> None:
        self.max_hp = max_hp
        self.hp = max_hp
        self._hp_display = max_hp
        self._hp_trail = max_hp

        self.max_energy = max_energy
        self.energy = max_energy
        self._en_display = max_energy
        self._en_trail = max_energy
        self.level = 1

        bold_fam = self._load_font(assets_dir / "fonts" / "SAOUITT-Bold.ttf", "Segoe UI")
        reg_fam = self._load_font(assets_dir / "fonts" / "SAOUITT-Regular.ttf", "Segoe UI")
        self._font_name = QFont(bold_fam, 20)
        self._font_num = QFont(reg_fam, 11)

    @staticmethod
    def _load_font(path: Path, fallback: str) -> str:
        if path.is_file():
            fid = QFontDatabase.addApplicationFont(str(path))
            fams = QFontDatabase.applicationFontFamilies(fid)
            if fams:
                return fams[0]
        return fallback

    def damage(self, amount: float) -> None:
        self.hp = max(0.0, self.hp - max(0.0, amount))

    def heal(self, amount: float) -> None:
        self.hp = min(self.max_hp, self.hp + max(0.0, amount))

    def spend_energy(self, amount: float) -> bool:
        if self.energy < amount:
            return False
        self.energy = max(0.0, self.energy - amount)
        return True

    def tick(self, dt: float) -> None:
        # Smooth primary bar interpolation
        fast = 1.0 - math.exp(-16.0 * dt)
        slow = 1.0 - math.exp(-3.2 * dt)
        self._hp_display += (self.hp - self._hp_display) * fast
        if self._hp_trail > self._hp_display:
            self._hp_trail += (self._hp_display - self._hp_trail) * slow
        else:
            self._hp_trail = self._hp_display

        # Gentle passive energy regeneration
        self.energy = min(self.max_energy, self.energy + 8.0 * dt)
        self._en_display += (self.energy - self._en_display) * fast
        if self._en_trail > self._en_display:
            self._en_trail += (self._en_display - self._en_trail) * slow
        else:
            self._en_trail = self._en_display

    @staticmethod
    def _hp_color(ratio: float) -> QColor:
        if ratio > 0.50:
            return COL_HP_GREEN
        if ratio > 0.20:
            return COL_HP_YELLOW
        return COL_HP_RED

    @staticmethod
    def _hp_polygon(x: float, y: float, w: float, h: float) -> QPolygonF:
        """Classic SAO stepped bevel gauge silhouette (thick left, slim right tail)."""
        notch_x = x + w * 0.58
        notch_dx = 16.0
        tail_h = h * 0.56
        slant = 14.0
        return QPolygonF([
            QPointF(x, y),
            QPointF(x + w, y),
            QPointF(x + w - slant, y + tail_h),
            QPointF(notch_x + notch_dx, y + tail_h),
            QPointF(notch_x, y + h),
            QPointF(x, y + h),
        ])

    @staticmethod
    def _energy_polygon(x: float, y: float, w: float, h: float) -> QPolygonF:
        """Matching angled parallelogram energy bar directly under HP."""
        slant = 10.0
        return QPolygonF([
            QPointF(x, y),
            QPointF(x + w, y),
            QPointF(x + w - slant, y + h),
            QPointF(x, y + h),
        ])

    def _draw_clipped_bar(
        self,
        p: QPainter,
        poly: QPolygonF,
        x: float,
        y: float,
        w: float,
        h: float,
        ratio: float,
        trail_ratio: float,
        fill_color: QColor,
        trail_color: QColor,
    ) -> None:
        # Outer dark bezel + subtle drop shadow
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 85))
        p.drawPolygon(poly.translated(0, 2.5))

        p.setBrush(COL_TRACK)
        p.setPen(QPen(COL_BEZEL, 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin))
        p.drawPolygon(poly)

        # Clip fill inside the stepped silhouette
        p.save()
        from PySide6.QtGui import QPainterPath

        clip = QPainterPath()
        clip.addPolygon(poly)
        p.setClipPath(clip)

        inner_w = max(0.0, w - 4.0)
        if trail_ratio > ratio + 0.002:
            p.fillRect(QRectF(x + 2, y + 2, inner_w * trail_ratio, h - 4), trail_color)

        fill_w = inner_w * max(0.0, min(1.0, ratio))
        if fill_w > 0.0:
            p.fillRect(QRectF(x + 2, y + 2, fill_w, h - 4), fill_color)
            # Glossy top highlight strip
            p.fillRect(QRectF(x + 2, y + 2, fill_w, max(2.0, (h - 4) * 0.28)), QColor(255, 255, 255, 65))
            # Iconic diagonal sheen near the leading tip
            if fill_w > 22.0:
                tx = x + fill_w - 16.0
                sheen = QPolygonF([
                    QPointF(tx, y),
                    QPointF(tx + 9.0, y),
                    QPointF(tx + 2.0, y + h),
                    QPointF(tx - 7.0, y + h),
                ])
                p.setBrush(QColor(255, 255, 255, 85))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawPolygon(sheen)

        p.restore()

        # Crisp white inner rim
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(COL_RIM, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin))
        p.drawPolygon(poly)

    def paint(self, p: QPainter, player_name: str, *, origin_x: float = 24.0, origin_y: float = 18.0) -> None:
        # 1. Player Nameplate on top
        p.setFont(self._font_name)
        name_text = player_name or "Syorin"
        p.setPen(COL_SHADOW)
        p.drawText(QPointF(origin_x + 2, origin_y + 24), name_text)
        p.setPen(COL_WHITE)
        p.drawText(QPointF(origin_x, origin_y + 22), name_text)

        # Level tag beside name
        p.setFont(self._font_num)
        lv_text = f"LV. {self.level}"
        p.setPen(COL_SHADOW)
        p.drawText(QPointF(origin_x + 301, origin_y + 23), lv_text)
        p.setPen(QColor(235, 240, 245, 235))
        p.drawText(QPointF(origin_x + 300, origin_y + 22), lv_text)

        # 2. Stepped HP bar
        hp_y = origin_y + 32.0
        hp_w = 340.0
        hp_h = 26.0
        hp_ratio = self._hp_display / self.max_hp
        hp_trail = self._hp_trail / self.max_hp
        self._draw_clipped_bar(
            p,
            self._hp_polygon(origin_x, hp_y, hp_w, hp_h),
            origin_x,
            hp_y,
            hp_w,
            hp_h,
            hp_ratio,
            hp_trail,
            self._hp_color(hp_ratio),
            COL_HP_TRAIL,
        )

        # 3. Energy bar directly underneath
        en_y = hp_y + hp_h + 7.0
        en_w = 192.0
        en_h = 13.0
        en_ratio = self._en_display / self.max_energy
        en_trail = self._en_trail / self.max_energy
        self._draw_clipped_bar(
            p,
            self._energy_polygon(origin_x, en_y, en_w, en_h),
            origin_x,
            en_y,
            en_w,
            en_h,
            en_ratio,
            en_trail,
            COL_ENERGY,
            COL_ENERGY_TRAIL,
        )

        # 4. Crisp numeric readouts
        p.setFont(self._font_num)
        stats_text = f"HP {int(round(self.hp))}/{int(self.max_hp)}    EN {int(round(self.energy))}/{int(self.max_energy)}"
        stats_y = en_y + en_h + 15.0
        p.setPen(COL_SHADOW)
        p.drawText(QPointF(origin_x + 1, stats_y + 1), stats_text)
        p.setPen(COL_WHITE)
        p.drawText(QPointF(origin_x, stats_y), stats_text)
