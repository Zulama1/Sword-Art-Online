"""Milestone 6 combat entities: holdable Elucidator sword & SAO Fish enemy.

Uses the pre-rendered transparent sprites generated from the uploaded GLB models
in `hud_client/assets/entities/`.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap

COL_SLASH_CYAN = QColor(120, 230, 255, 195)
COL_SLASH_WHITE = QColor(255, 255, 255, 220)
COL_HP_BEZEL = QColor(36, 40, 44, 240)
COL_HP_GREEN = QColor(118, 192, 30, 245)
COL_HP_YELLOW = QColor(238, 186, 12, 245)
COL_HP_RED = QColor(220, 46, 62, 245)
COL_DAMAGE = QColor(255, 230, 110, 255)


def _wrap_angle_delta(target: float, current: float) -> float:
    return ((target - current + math.pi) % (2.0 * math.pi)) - math.pi


def _point_to_segment_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    abx = bx - ax
    aby = by - ay
    denom = abx * abx + aby * aby
    if denom <= 1e-6:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * abx + (py - ay) * aby) / denom))
    return math.hypot(px - (ax + t * abx), py - (ay + t * aby))


@dataclass(slots=True)
class FloatingText:
    x: float
    y: float
    text: str
    age: float = 0.0
    duration: float = 0.85


class SwordEntity:
    """Elucidator sword anchored at the hand/cursor, rotating to index-finger angle."""

    ATTACK_POWER = 100
    LENGTH = 260.0
    WIDTH = 102.0

    def __init__(self, assets_dir: Path) -> None:
        sprite_path = assets_dir / "entities" / "elucidator.png"
        self._sprite = QPixmap(str(sprite_path)) if sprite_path.is_file() else QPixmap()
        self.equipped = False
        self.x = 420.0
        self.y = 460.0
        self.angle_rad = -math.pi * 0.5  # pointing up
        self._target_angle_rad = self.angle_rad
        self.swing_speed = 0.0
        self._trail: deque[tuple[float, float, float]] = deque(maxlen=10)

    def set_pose(self, x: float, y: float, target_angle_rad: float) -> None:
        self.x = x
        self.y = y
        self._target_angle_rad = target_angle_rad

    def tick(self, dt: float, now_s: float) -> None:
        if not self.equipped:
            self._trail.clear()
            return
        delta = _wrap_angle_delta(self._target_angle_rad, self.angle_rad)
        step = delta * (1.0 - math.exp(-24.0 * dt))
        self.angle_rad += step
        self.swing_speed = abs(step) / max(dt, 1e-4)

        tip_x, tip_y = self.tip_position()
        if self.swing_speed > 1.8:
            self._trail.append((tip_x, tip_y, now_s))
        while self._trail and (now_s - self._trail[0][2]) > 0.16:
            self._trail.popleft()

    def tip_position(self) -> tuple[float, float]:
        return (
            self.x + math.cos(self.angle_rad) * (self.LENGTH * 0.86),
            self.y + math.sin(self.angle_rad) * (self.LENGTH * 0.86),
        )

    def blade_segment(self) -> tuple[float, float, float, float]:
        hx = self.x + math.cos(self.angle_rad) * 28.0
        hy = self.y + math.sin(self.angle_rad) * 28.0
        tx, ty = self.tip_position()
        return hx, hy, tx, ty

    def paint(self, p: QPainter, now_s: float) -> None:
        if not self.equipped:
            return

        # Glowing slash arc trail
        if len(self._trail) >= 2:
            pts = list(self._trail)
            for i in range(1, len(pts)):
                x0, y0, t0 = pts[i - 1]
                x1, y1, t1 = pts[i]
                life = max(0.0, 1.0 - (now_s - t1) / 0.16)
                p.setPen(QPen(QColor(120, 230, 255, int(life * 190)), 14.0 * life, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(x0, y0), QPointF(x1, y1))
                p.setPen(QPen(QColor(255, 255, 255, int(life * 220)), 5.0 * life, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(x0, y0), QPointF(x1, y1))

        # Sprite faces UP (-pi/2 rad) by default, so rotate by angle_rad + pi/2
        p.save()
        p.translate(self.x, self.y)
        p.rotate(math.degrees(self.angle_rad + math.pi * 0.5))
        if not self._sprite.isNull():
            # Anchor at the sword hilt (~82% down the sprite)
            draw_rect = QRectF(-self.WIDTH * 0.5, -self.LENGTH * 0.82, self.WIDTH, self.LENGTH)
            p.drawPixmap(draw_rect, self._sprite, QRectF(self._sprite.rect()))
        p.restore()


class FishEnemy:
    """SAO Fish enemy with idle swim animation, 200 HP bar, and hit feedback."""

    MAX_HP = 200
    RADIUS = 72.0
    HIT_COOLDOWN_S = 0.35
    RESPAWN_S = 2.0

    def __init__(self, assets_dir: Path) -> None:
        sprite_path = assets_dir / "entities" / "fish.png"
        self._sprite = QPixmap(str(sprite_path)) if sprite_path.is_file() else QPixmap()
        self.hp = float(self.MAX_HP)
        self._hp_display = float(self.MAX_HP)
        self._base_x = 920.0
        self._base_y = 390.0
        self.x = self._base_x
        self.y = self._base_y
        self._swim_t = 0.0
        self._flash_t = 0.0
        self._knock_x = 0.0
        self._last_hit_s = -1e9
        self._dead_t = 0.0
        self._alive = True
        self._popups: list[FloatingText] = []

    def set_home(self, x: float, y: float) -> None:
        self._base_x = x
        self._base_y = y

    def tick(self, dt: float) -> None:
        self._swim_t += dt
        if self._flash_t > 0.0:
            self._flash_t = max(0.0, self._flash_t - dt)
        self._knock_x *= math.exp(-10.0 * dt)
        self._hp_display += (self.hp - self._hp_display) * (1.0 - math.exp(-12.0 * dt))

        if self._alive:
            # Gentle idle swimming motion
            self.x = self._base_x + math.sin(self._swim_t * 1.1) * 26.0 + self._knock_x
            self.y = self._base_y + math.sin(self._swim_t * 2.2) * 18.0
        else:
            self._dead_t += dt
            if self._dead_t >= self.RESPAWN_S:
                self._alive = True
                self.hp = float(self.MAX_HP)
                self._hp_display = float(self.MAX_HP)
                self._dead_t = 0.0
                self._knock_x = 0.0

        for pop in self._popups:
            pop.age += dt
            pop.y -= 48.0 * dt
        self._popups = [pop for pop in self._popups if pop.age < pop.duration]

    def check_sword_hit(self, sword: SwordEntity, now_s: float) -> bool:
        if not self._alive or not sword.equipped:
            return False
        if (now_s - self._last_hit_s) < self.HIT_COOLDOWN_S:
            return False
        hx, hy, tx, ty = sword.blade_segment()
        dist = _point_to_segment_dist(self.x, self.y, hx, hy, tx, ty)
        if dist <= self.RADIUS:
            self._last_hit_s = now_s
            self.hp = max(0.0, self.hp - SwordEntity.ATTACK_POWER)
            self._flash_t = 0.16
            self._knock_x = 34.0
            self._popups.append(FloatingText(self.x, self.y - 60.0, f"-{SwordEntity.ATTACK_POWER}"))
            if self.hp <= 0.0:
                self._alive = False
                self._dead_t = 0.0
            return True
        return False

    def paint(self, p: QPainter, font_sm: QFont, font_dmg: QFont) -> None:
        if self._alive:
            w = 210.0 * (1.0 + 0.03 * math.sin(self._swim_t * 5.2))
            h = 146.0
            pitch = math.sin(self._swim_t * 2.2) * 5.5

            p.save()
            p.translate(self.x, self.y)
            p.rotate(pitch)
            if not self._sprite.isNull():
                p.drawPixmap(QRectF(-w * 0.5, -h * 0.5, w, h), self._sprite, QRectF(self._sprite.rect()))
            if self._flash_t > 0.0:
                p.setBrush(QColor(255, 255, 255, int((self._flash_t / 0.16) * 185)))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(0, 0), w * 0.36, h * 0.34)
            p.restore()

            # Enemy HP bar floating directly above the fish
            bw, bh = 152.0, 12.0
            bx, by = self.x - bw * 0.5, self.y - 96.0
            ratio = max(0.0, min(1.0, self._hp_display / self.MAX_HP))
            bar_col = COL_HP_GREEN if ratio > 0.5 else (COL_HP_YELLOW if ratio > 0.2 else COL_HP_RED)

            p.setFont(font_sm)
            p.setPen(QColor(0, 0, 0, 170))
            p.drawText(QPointF(bx + 1, by - 5), "Floor 22 Fish")
            p.setPen(QColor(255, 255, 255, 245))
            p.drawText(QPointF(bx, by - 6), "Floor 22 Fish")

            p.setBrush(QColor(34, 38, 44, 195))
            p.setPen(QPen(COL_HP_BEZEL, 2.0))
            p.drawRect(QRectF(bx, by, bw, bh))
            if ratio > 0.0:
                p.fillRect(QRectF(bx + 2, by + 2, (bw - 4) * ratio, bh - 4), bar_col)

            p.setPen(QColor(255, 255, 255, 235))
            p.drawText(
                QRectF(bx, by + bh + 2, bw, 18),
                Qt.AlignmentFlag.AlignCenter,
                f"{int(round(self.hp))} / {self.MAX_HP}",
            )
        else:
            p.setFont(font_sm)
            rem = max(0.0, self.RESPAWN_S - self._dead_t)
            p.setPen(QColor(235, 245, 255, 180))
            p.drawText(
                QRectF(self._base_x - 80, self._base_y - 16, 160, 32),
                Qt.AlignmentFlag.AlignCenter,
                f"Respawning ({rem:.1f}s)",
            )

        # Floating damage popups
        p.setFont(font_dmg)
        for pop in self._popups:
            alpha = int(max(0.0, 1.0 - pop.age / pop.duration) * 255)
            p.setPen(QColor(0, 0, 0, alpha))
            p.drawText(QPointF(pop.x - 22 + 2, pop.y + 2), pop.text)
            p.setPen(QColor(COL_DAMAGE.red(), COL_DAMAGE.green(), COL_DAMAGE.blue(), alpha))
            p.drawText(QPointF(pop.x - 22, pop.y), pop.text)
