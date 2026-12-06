"""
Ashfall Interceptor — Pure Python 2.5D Chase-Perspective Combat Racing & Shooting
Requirements: pip install pygame
Run: python highway_gunner.py
"""

from __future__ import annotations

import math
import random
import sys
from dataclasses import dataclass, field
from typing import List, Tuple

import pygame

# ---------------------------------------------------------------------------
# Configuration & 2.5D Projection Constants
# ---------------------------------------------------------------------------
SCREEN_W, SCREEN_H = 1280, 760
FPS = 60
SEG_LEN_M = 6.0
VISIBLE_SEGS = 90
CAMERA_H = 2.65
CAMERA_DEPTH = 0.86
ROAD_HALF_W_M = 8.4
FINISH_DISTANCE_M = 6000.0
BOSS_TRIGGER_M = 5000.0

COL_SKY_TOP = (7, 13, 31)
COL_SKY_HORIZON = (14, 165, 233)
COL_SUN = (224, 242, 254)
COL_MESA = (13, 28, 61)
COL_GROUND_A = (14, 23, 42)
COL_GROUND_B = (10, 17, 32)
COL_SHOULDER_A = (30, 41, 59)
COL_SHOULDER_B = (23, 33, 48)
COL_ASPHALT_A = (27, 34, 48)
COL_ASPHALT_B = (21, 27, 38)
COL_PLAYER = (226, 232, 240)
COL_HUD = (241, 245, 249)
COL_ACCENT = (56, 189, 248)


def track_curve(world_m: float) -> float:
    return math.sin(world_m * 0.0042) * 0.0115 + math.sin(world_m * 0.0017 + 1.2) * 0.0075


def track_elevation(world_m: float) -> float:
    return math.sin(world_m * 0.0065) * 4.4 + math.cos(world_m * 0.0029) * 2.8


def lane_to_road_x(lane_idx: int) -> float:
    return -0.75 + max(0, min(3, lane_idx)) * 0.5


@dataclass
class Segment:
    index: int
    z: float
    sx: float
    sy: float
    sw: float
    scale: float
    clip_y: float
    alt: bool


@dataclass
class Projectile:
    road_x: float
    road_z: float
    height_y: float
    vx: float
    vz: float
    damage: int
    from_player: bool
    piercing: bool = False
    color: Tuple[int, int, int] = (253, 224, 71)
    alive: bool = True


@dataclass
class Particle:
    road_x: float
    road_z: float
    height_y: float
    vx: float
    vz: float
    vy: float
    life: float
    max_life: float
    size: float
    color: Tuple[int, int, int]


@dataclass
class Enemy:
    kind: str
    road_x: float
    road_z: float
    height_y: float
    vy: float
    half_w: float
    half_z: float
    hp: int
    max_hp: int
    target_kmh: float
    vx: float = 0.0
    telegraph_timer: float = 0.0
    telegraph_dir: int = 0
    fire_cd: float = 1.4
    hit_flash: float = 0.0
    ko_timer: float = 0.0
    ko_spin: float = 0.0
    alive: bool = True


@dataclass
class Pickup:
    kind: str
    road_x: float
    road_z: float
    bob: float = 0.0
    alive: bool = True


@dataclass
class Mine:
    road_x: float
    road_z: float
    pulse: float = 0.0
    alive: bool = True


@dataclass
class GameWorld:
    state: str = "title"
    road_x: float = 0.0
    vx: float = 0.0
    bank: float = 0.0
    speed_kmh: float = 220.0
    nitro: float = 100.0
    armor: int = 100
    max_armor: int = 100
    invuln: float = 0.0
    weapon: int = 1
    fire_cd: float = 0.0
    rail_cd: float = 0.0
    overdrive: float = 0.0
    distance_m: float = 0.0
    attract_m: float = 0.0
    parallax: float = 0.0
    score: int = 0
    best_score: int = 0
    kills: int = 0
    combo: int = 1
    combo_timer: float = 0.0
    hitstop: float = 0.0
    trauma: float = 0.0
    spawn_timer: float = 1.3
    pickup_timer: float = 4.5
    boss_spawned: bool = False
    boss_defeated: bool = False
    enemies: List[Enemy] = field(default_factory=list)
    projectiles: List[Projectile] = field(default_factory=list)
    particles: List[Particle] = field(default_factory=list)
    pickups: List[Pickup] = field(default_factory=list)
    mines: List[Mine] = field(default_factory=list)


def compute_segments(world_m: float, player_x: float) -> List[Segment]:
    base_idx = int(world_m // SEG_LEN_M)
    sub = world_m - base_idx * SEG_LEN_M
    sub_pct = sub / SEG_LEN_M
    base_elev = track_elevation(world_m)
    horizon_y = SCREEN_H * 0.41
    near_z = 1.6
    segs: List[Segment] = []
    x_accum = 0.0
    dx = 0.0
    clip_y = float(SCREEN_H)

    for i in range(VISIBLE_SEGS):
        if i == 0:
            dz = near_z
            idx = base_idx
            elev = base_elev
        elif i == 1:
            first_frac = 1.0 - sub_pct
            first_len = first_frac * SEG_LEN_M
            dz = near_z + first_len
            idx = base_idx + 1
            elev = track_elevation(idx * SEG_LEN_M)
            dx += track_curve(base_idx * SEG_LEN_M) * first_len
            x_accum += dx * first_frac
        else:
            dz = near_z + (i - sub_pct) * SEG_LEN_M
            idx = base_idx + i
            elev = track_elevation(idx * SEG_LEN_M)
            dx += track_curve((idx - 1) * SEG_LEN_M) * SEG_LEN_M
            x_accum += dx

        scale = CAMERA_DEPTH / dz
        rel_x = -player_x * ROAD_HALF_W_M + x_accum
        rel_y = elev - (base_elev + CAMERA_H)
        sx = SCREEN_W * 0.5 + scale * rel_x * (SCREEN_W * 0.5)
        sy = horizon_y - scale * rel_y * (SCREEN_H * 0.52)
        sw = scale * ROAD_HALF_W_M * (SCREEN_W * 0.5)
        segs.append(Segment(idx, dz, sx, sy, sw, scale, clip_y, ((idx - 1) // 3) % 2 == 0))
        if sy < clip_y:
            clip_y = sy
    return segs


def project_point(segs: List[Segment], rx: float, rz: float, hy: float):
    if len(segs) < 2 or rz <= 1.2 or rz >= VISIBLE_SEGS * SEG_LEN_M:
        return None
    lo = 0
    for i in range(len(segs) - 1):
        if segs[i + 1].z >= rz:
            lo = i
            break
        lo = i
    s0, s1 = segs[lo], segs[min(len(segs) - 1, lo + 1)]
    t = max(0.0, min(1.0, (rz - s0.z) / max(0.001, s1.z - s0.z)))
    cx = s0.sx + (s1.sx - s0.sx) * t
    ry = s0.sy + (s1.sy - s0.sy) * t
    rw = s0.sw + (s1.sw - s0.sw) * t
    sc = s0.scale + (s1.scale - s0.scale) * t
    sx = cx + rx * rw
    sy = ry - sc * hy * (SCREEN_H * 0.52)
    if sy > s0.clip_y + 4:
        return None
    return sx, sy, ry, sc


def spawn_burst(world: GameWorld, rx: float, rz: float, hy: float, count: int, color: Tuple[int, int, int]) -> None:
    for _ in range(count):
        world.particles.append(
            Particle(
                rx, rz, hy,
                random.uniform(-1.6, 1.6),
                random.uniform(-18, 18),
                random.uniform(1.5, 6.0),
                life := random.uniform(0.2, 0.5),
                life,
                random.uniform(3.0, 6.0),
                color,
            )
        )


def reset_world(world: GameWorld, play: bool = True) -> None:
    best = world.best_score
    world.__init__()
    world.best_score = best
    world.state = "playing" if play else "title"


def damage_player(world: GameWorld, amount: int) -> None:
    if world.invuln > 0 or world.state != "playing":
        return
    world.armor = max(0, world.armor - amount)
    world.invuln = 0.7
    world.combo = 1
    world.trauma = min(1.0, world.trauma + 0.55)
    world.hitstop = 0.04
    spawn_burst(world, world.road_x, 5.0, 0.5, 14, (249, 115, 22))
    if world.armor <= 0:
        world.best_score = max(world.best_score, world.score)
        world.state = "gameover"


def update_world(world: GameWorld, dt: float, keys, mouse_pos, mouse_down: bool) -> None:
    if world.state == "title":
        world.attract_m = (world.attract_m + 70.0 * dt) % 100000.0
        t = pygame.time.get_ticks() * 0.0011
        world.road_x = math.sin(t) * 0.45
        world.bank = math.cos(t) * 0.08
        world.parallax -= track_curve(world.attract_m) * 4000.0 * dt
        return
    if world.state != "playing":
        return

    world.trauma = max(0.0, world.trauma - 1.9 * dt)
    for pt in world.particles:
        pt.road_x += pt.vx * dt
        pt.road_z += pt.vz * dt
        pt.height_y = max(0.0, pt.height_y + pt.vy * dt)
        pt.vy -= 14.0 * dt
        pt.life -= dt
    world.particles = [p for p in world.particles if p.life > 0]

    if world.hitstop > 0:
        world.hitstop = max(0.0, world.hitstop - dt)
        return

    world.fire_cd = max(0.0, world.fire_cd - dt)
    world.rail_cd = max(0.0, world.rail_cd - dt)
    world.invuln = max(0.0, world.invuln - dt)
    world.overdrive = max(0.0, world.overdrive - dt)
    if world.combo_timer > 0:
        world.combo_timer -= dt
        if world.combo_timer <= 0:
            world.combo = 1

    steer = (-1.0 if (keys[pygame.K_a] or keys[pygame.K_LEFT]) else 0.0) + (
        1.0 if (keys[pygame.K_d] or keys[pygame.K_RIGHT]) else 0.0
    )
    boosting = (keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]) and world.nitro > 4.0
    if boosting:
        world.nitro = max(0.0, world.nitro - 26.0 * dt)
        target_kmh = 420.0
    else:
        world.nitro = min(100.0, world.nitro + 10.0 * dt)
        target_kmh = 315.0 if (keys[pygame.K_w] or keys[pygame.K_UP]) else (130.0 if (keys[pygame.K_s] or keys[pygame.K_DOWN]) else 220.0)

    world.speed_kmh += (target_kmh - world.speed_kmh) * min(1.0, 5.5 * dt)
    centrifugal = -track_curve(world.distance_m) * (world.speed_kmh / 240.0) * 14.0
    world.vx += (steer * 1.48 + centrifugal - world.vx) * min(1.0, 11.0 * dt)
    world.bank += (steer * 0.14 - world.bank) * min(1.0, 12.0 * dt)
    world.road_x = max(-0.94, min(0.94, world.road_x + world.vx * dt))
    world.distance_m = min(FINISH_DISTANCE_M, world.distance_m + world.speed_kmh * 0.27778 * dt)
    world.parallax -= track_curve(world.distance_m) * world.speed_kmh * 18.0 * dt

    aim_off = max(-0.9, min(0.9, (mouse_pos[0] - SCREEN_W * 0.5) / (SCREEN_W * 0.34))) if mouse_down else 0.0
    if (keys[pygame.K_SPACE] or mouse_down) and world.fire_cd <= 0:
        dmg_mult = 2 if world.overdrive > 0 else 1
        if world.weapon == 1:
            world.fire_cd = 0.1
            for bx in (-0.04, 0.04):
                world.projectiles.append(Projectile(world.road_x + bx, 6.0, 0.58, aim_off * 1.45, 240.0, 14 * dmg_mult, True))
        else:
            world.fire_cd = 0.25
            for sp in (-0.36, 0.0, 0.36):
                world.projectiles.append(Projectile(world.road_x, 6.0, 0.56, aim_off * 1.3 + sp, 200.0, 15 * dmg_mult, True, color=(251, 146, 60)))

    if keys[pygame.K_q] and world.rail_cd <= 0:
        world.rail_cd = 4.5
        world.trauma = min(1.0, world.trauma + 0.44)
        world.projectiles.append(Projectile(world.road_x, 6.0, 0.6, aim_off * 2.2, 360.0, 115, True, True, (56, 189, 248)))
        spawn_burst(world, world.road_x, 8.0, 0.7, 10, (56, 189, 248))

    if world.distance_m >= BOSS_TRIGGER_M and not world.boss_spawned:
        world.boss_spawned = True
        world.enemies.append(Enemy("boss", 0.0, 210.0, 0.0, 0.0, 0.36, 9.0, 920, 920, 220.0, vx=0.38))

    world.spawn_timer -= dt
    if world.spawn_timer <= 0 and not world.boss_spawned and len(world.enemies) < 6:
        progress = world.distance_m / FINISH_DISTANCE_M
        kind = random.choice(["bruiser", "bruiser", "viper", "bastion"])
        rx = lane_to_road_x(random.randint(0, 3))
        if kind == "bruiser":
            world.enemies.append(Enemy("bruiser", rx, 240.0, 0.0, 0.0, 0.15, 4.5, 45, 45, 165.0))
        elif kind == "viper":
            world.enemies.append(Enemy("viper", rx, 240.0, 0.0, 0.0, 0.11, 3.6, 30, 30, 195.0, vx=0.45 if rx < 0 else -0.45))
        else:
            world.enemies.append(Enemy("bastion", rx, 240.0, 0.0, 0.0, 0.22, 6.5, 95, 95, 135.0))
        world.spawn_timer = max(0.8, 1.9 - progress * 0.85)

    world.pickup_timer -= dt
    if world.pickup_timer <= 0:
        world.pickup_timer = random.uniform(6.0, 9.5)
        world.pickups.append(Pickup(random.choice(["repair", "nitro", "overdrive"]), lane_to_road_x(random.randint(0, 3)), 250.0))

    # Enemies
    attackers = 0
    for e in world.enemies:
        if e.ko_timer > 0:
            e.ko_timer -= dt
            e.road_z -= 26.0 * dt
            e.height_y = max(0.0, e.height_y + e.vy * dt)
            e.vy -= 18.0 * dt
            e.ko_spin += 9.0 * dt
            if e.ko_timer <= 0:
                e.alive = False
            continue
        e.hit_flash = max(0.0, e.hit_flash - dt)
        if e.kind == "boss":
            e.road_z += (105.0 - e.road_z) * min(1.0, 1.8 * dt)
            e.road_x += e.vx * dt
            if abs(e.road_x) > 0.52:
                e.vx *= -1
        else:
            e.road_z += (e.target_kmh - world.speed_kmh) * 0.27778 * dt
            if e.kind == "viper":
                e.road_x += e.vx * dt
                if abs(e.road_x) > 0.82:
                    e.vx *= -1
            elif e.kind == "bruiser":
                if e.telegraph_timer > 0:
                    e.telegraph_timer -= dt
                    if e.telegraph_timer <= 0:
                        e.vx = e.telegraph_dir * 1.1
                else:
                    e.road_x += e.vx * dt
                    e.vx *= max(0.0, 1.0 - 3.5 * dt)
                    if 18 < e.road_z < 90 and abs(e.road_x - world.road_x) > 0.18 and random.random() < 1.2 * dt:
                        e.telegraph_timer = 0.45
                        e.telegraph_dir = 1 if world.road_x > e.road_x else -1

        e.road_x = max(-0.88, min(0.88, e.road_x))
        e.fire_cd -= dt
        if e.fire_cd <= 0 and attackers < 3 and 24 < e.road_z < 190:
            attackers += 1
            if e.kind == "viper":
                e.fire_cd = 1.7
                world.projectiles.append(Projectile(e.road_x, e.road_z - 3, 0.45, max(-0.9, min(0.9, (world.road_x - e.road_x) / max(0.4, e.road_z / 110.0))), -115.0, 14, False, color=(248, 113, 113)))
            elif e.kind == "bastion":
                e.fire_cd = 2.4
                world.mines.append(Mine(e.road_x, max(12.0, e.road_z - 5)))
            elif e.kind == "boss":
                e.fire_cd = 1.2
                for sp in (-0.38, 0.0, 0.38):
                    world.projectiles.append(Projectile(e.road_x, e.road_z - 6, 0.65, sp, -125.0, 16, False, color=(239, 68, 68)))
            else:
                e.fire_cd = 2.0

        if -4 <= e.road_z <= 7 and abs(e.road_x - world.road_x) < e.half_w + 0.14:
            damage_player(world, 16)
            e.road_z = 14.0
        if e.road_z < -12 or e.road_z > VISIBLE_SEGS * SEG_LEN_M + 80:
            e.alive = False

    # Projectiles
    for p in world.projectiles:
        p.road_x += p.vx * dt
        p.road_z += p.vz * dt
        if p.road_z < -4 or p.road_z > VISIBLE_SEGS * SEG_LEN_M or abs(p.road_x) > 1.6:
            p.alive = False
            continue
        if p.from_player:
            for e in world.enemies:
                if not e.alive or e.ko_timer > 0:
                    continue
                if abs(p.road_x - e.road_x) <= e.half_w + 0.08 and abs(p.road_z - e.road_z) <= e.half_z + 5.0:
                    if not p.piercing:
                        p.alive = False
                    e.hp -= p.damage
                    e.hit_flash = 0.06
                    spawn_burst(world, e.road_x, e.road_z - 2, 0.5, 4, (253, 224, 71))
                    if e.hp <= 0:
                        e.ko_timer = 0.5
                        e.vy = 6.2
                        world.kills += 1
                        world.combo = min(8, world.combo + 1)
                        world.combo_timer = 3.5
                        world.score += (1400 if e.kind == "boss" else 160) * world.combo
                        world.hitstop = 0.04
                        world.trauma = min(1.0, world.trauma + (0.7 if e.kind == "boss" else 0.28))
                        spawn_burst(world, e.road_x, e.road_z, 0.7, 20, (251, 146, 60))
                        if e.kind == "boss":
                            world.boss_defeated = True
                    break
        elif -2 <= p.road_z <= 6.5 and abs(p.road_x - world.road_x) <= 0.22:
            p.alive = False
            damage_player(world, p.damage)

    # Mines & Pickups
    mps = world.speed_kmh * 0.27778
    for m in world.mines:
        m.road_z -= mps * dt
        m.pulse += dt * 7.0
        if -2.5 <= m.road_z <= 6.0 and abs(m.road_x - world.road_x) <= 0.26:
            m.alive = False
            damage_player(world, 20)
        elif m.road_z < -10:
            m.alive = False

    for pk in world.pickups:
        pk.road_z -= (mps - 28.0) * dt
        pk.bob += dt * 5.0
        if -3.0 <= pk.road_z <= 6.5 and abs(pk.road_x - world.road_x) <= 0.28:
            pk.alive = False
            if pk.kind == "repair":
                world.armor = min(world.max_armor, world.armor + 30)
            elif pk.kind == "nitro":
                world.nitro = min(100.0, world.nitro + 50.0)
            else:
                world.overdrive = 6.0
        elif pk.road_z < -10:
            pk.alive = False

    world.enemies = [e for e in world.enemies if e.alive]
    world.projectiles = [p for p in world.projectiles if p.alive]
    world.mines = [m for m in world.mines if m.alive]
    world.pickups = [pk for pk in world.pickups if pk.alive]

    if world.distance_m >= FINISH_DISTANCE_M and (not world.boss_spawned or world.boss_defeated):
        world.score += world.armor * 15
        world.best_score = max(world.best_score, world.score)
        world.state = "victory"


def draw_trap(screen, x1, y1, w1, x2, y2, w2, col):
    pygame.draw.polygon(screen, col, [(x1 - w1, y1 + 1), (x2 - w2, y2), (x2 + w2, y2), (x1 + w1, y1 + 1)])


def draw_world(screen: pygame.Surface, world: GameWorld, fonts: dict) -> None:
    cur_m = world.attract_m if world.state == "title" else world.distance_m
    segs = compute_segments(cur_m, world.road_x)
    horizon_y = int(min(SCREEN_H * 0.45, max(SCREEN_H * 0.32, segs[-1].sy)))

    # 1. Sky + Sun + Parallax Mesas
    screen.fill(COL_SKY_TOP)
    pygame.draw.rect(screen, COL_SKY_HORIZON, (0, horizon_y // 2, SCREEN_W, horizon_y - horizon_y // 2 + 6))
    sun_x = int(SCREEN_W * 0.58 + (world.parallax * 0.15) % 120)
    pygame.draw.circle(screen, COL_SUN, (sun_x, horizon_y - 55), 54)
    shift = int(world.parallax * 0.4) % 360 - 360
    pts = [(-40, horizon_y)]
    for x in range(shift, SCREEN_W + 360, 120):
        pts.extend([(x + 25, horizon_y - 38), (x + 85, horizon_y - 34), (x + 120, horizon_y - 10)])
    pts.append((SCREEN_W + 40, horizon_y))
    pygame.draw.polygon(screen, COL_MESA, pts)
    pygame.draw.rect(screen, COL_GROUND_B, (0, horizon_y, SCREEN_W, SCREEN_H - horizon_y))

    # 2. 2.5D Road Segments
    for i in range(len(segs) - 1, 0, -1):
        far, near = segs[i], segs[i - 1]
        if far.sy >= near.sy or far.sy > near.clip_y + 2:
            continue
        y1 = min(near.sy, near.clip_y)
        y2 = far.sy
        if y2 >= y1:
            continue
        pygame.draw.rect(screen, COL_GROUND_A if far.alt else COL_GROUND_B, (0, int(y2), SCREEN_W, int(y1 - y2 + 2)))
        draw_trap(screen, near.sx, y1, near.sw * 1.24, far.sx, y2, far.sw * 1.24, COL_SHOULDER_A if far.alt else COL_SHOULDER_B)
        draw_trap(screen, near.sx, y1, near.sw * 1.07, far.sx, y2, far.sw * 1.07, (239, 68, 68) if far.alt else (248, 250, 252))
        draw_trap(screen, near.sx, y1, near.sw, far.sx, y2, far.sw, COL_ASPHALT_A if far.alt else COL_ASPHALT_B)
        if far.alt:
            for div in (-0.5, 0.0, 0.5):
                draw_trap(screen, near.sx + div * near.sw, y1, max(1.5, near.sw * 0.012), far.sx + div * far.sw, y2, max(1.0, far.sw * 0.012), (203, 213, 225))

    # 3. Depth-sorted 2.5D Enemies, Pickups, Mines, Projectiles, Particles
    draw_items = []
    for e in world.enemies:
        p = project_point(segs, e.road_x, e.road_z, e.height_y)
        if p:
            sx, sy, _, sc = p
            w = sc * SCREEN_W * (1.55 if e.kind == "boss" else (0.88 if e.kind == "bastion" else (0.46 if e.kind == "viper" else 0.66)))
            h = w * 0.72
            col = (255, 255, 255) if e.hit_flash > 0 else {"bruiser": (220, 38, 38), "viper": (124, 58, 237), "bastion": (71, 85, 105), "boss": (136, 19, 55)}[e.kind]
            draw_items.append((e.road_z, lambda sx=sx, sy=sy, w=w, h=h, col=col: pygame.draw.rect(screen, col, (int(sx - w / 2), int(sy - h), int(max(4, w)), int(max(4, h))), border_radius=4)))

    for pk in world.pickups:
        p = project_point(segs, pk.road_x, pk.road_z, 0.3 + math.sin(pk.bob) * 0.14)
        if p:
            sx, sy, _, sc = p
            r = int(max(4, sc * SCREEN_W * 0.19))
            col = (34, 197, 94) if pk.kind == "repair" else ((56, 189, 248) if pk.kind == "nitro" else (245, 158, 11))
            draw_items.append((pk.road_z, lambda sx=sx, sy=sy, r=r, col=col: pygame.draw.circle(screen, col, (int(sx), int(sy)), r)))

    for m in world.mines:
        p = project_point(segs, m.road_x, m.road_z, 0.0)
        if p:
            sx, sy, _, sc = p
            r = int(max(3, sc * SCREEN_W * 0.2))
            draw_items.append((m.road_z, lambda sx=sx, sy=sy, r=r: pygame.draw.circle(screen, (244, 63, 94), (int(sx), int(sy)), r)))

    for pr in world.projectiles:
        p = project_point(segs, pr.road_x, pr.road_z, pr.height_y)
        if p:
            sx, sy, _, sc = p
            r = int(max(2, sc * SCREEN_W * (0.12 if pr.piercing else 0.06)))
            draw_items.append((pr.road_z, lambda sx=sx, sy=sy, r=r, col=pr.color: pygame.draw.circle(screen, col, (int(sx), int(sy)), r)))

    for pt in world.particles:
        p = project_point(segs, pt.road_x, pt.road_z, pt.height_y)
        if p:
            sx, sy, _, sc = p
            r = int(max(1, pt.size * sc * SCREEN_W * 0.015 * (pt.life / pt.max_life)))
            draw_items.append((pt.road_z, lambda sx=sx, sy=sy, r=r, col=pt.color: pygame.draw.circle(screen, col, (int(sx), int(sy)), r)))

    draw_items.sort(key=lambda item: item[0], reverse=True)
    for _, fn in draw_items:
        fn()

    # 4. Foreground Chase-Cam Player Car
    px, py = SCREEN_W // 2, int(SCREEN_H * 0.84)
    cw, ch = 136, 72
    pygame.draw.polygon(screen, COL_PLAYER, [(px - cw // 2, py), (px - int(cw * 0.43), py - ch // 2), (px + int(cw * 0.43), py - ch // 2), (px + cw // 2, py)])
    pygame.draw.polygon(screen, (2, 132, 199), [(px - int(cw * 0.34), py - ch // 2), (px - int(cw * 0.22), py - ch), (px + int(cw * 0.22), py - ch), (px + int(cw * 0.34), py - ch // 2)])
    pygame.draw.rect(screen, (15, 23, 42), (px - int(cw * 0.46), py - int(ch * 0.54), int(cw * 0.92), 8))

    # 5. HUD
    if world.state == "playing":
        t1 = fonts["hud"].render(f"ARMOR {world.armor:03d}   NITRO {int(world.nitro):03d}%   {int(world.speed_kmh)} KM/H", True, COL_HUD)
        t2 = fonts["hud"].render(f"DIST {int(world.distance_m)}/{int(FINISH_DISTANCE_M)}m   SCORE {world.score}   x{world.combo}", True, COL_ACCENT)
        screen.blit(t1, (24, 20))
        screen.blit(t2, (SCREEN_W - t2.get_width() - 24, 20))
    elif world.state == "title":
        lbl = fonts["title"].render("ASHFALL INTERCEPTOR 2.5D", True, COL_HUD)
        sub = fonts["hud"].render("ENTER / SPACE Start   |   WASD Steer · Space/Click Shoot · Shift Boost · Q Rail", True, COL_ACCENT)
        screen.blit(lbl, (SCREEN_W // 2 - lbl.get_width() // 2, 76))
        screen.blit(sub, (SCREEN_W // 2 - sub.get_width() // 2, 152))
    else:
        heading = "RACE COMPLETE" if world.state == "victory" else ("PAUSED" if world.state == "paused" else "ARMOR BREACHED")
        lbl = fonts["title"].render(heading, True, COL_HUD)
        sub = fonts["hud"].render(f"SCORE {world.score}   BEST {world.best_score}   |   ENTER to Continue", True, COL_ACCENT)
        screen.blit(lbl, (SCREEN_W // 2 - lbl.get_width() // 2, SCREEN_H // 2 - 50))
        screen.blit(sub, (SCREEN_W // 2 - sub.get_width() // 2, SCREEN_H // 2 + 22))


def main() -> None:
    pygame.init()
    screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
    pygame.display.set_caption("Ashfall Interceptor — 2.5D Combat Racing")
    clock = pygame.time.Clock()
    fonts = {"title": pygame.font.SysFont("arial", 54, bold=True), "hud": pygame.font.SysFont("consolas", 22, bold=True)}
    world = GameWorld()

    while True:
        dt = min(clock.tick(FPS) / 1000.0, 0.05)
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                pygame.quit()
                sys.exit(0)
            if ev.type == pygame.KEYDOWN:
                if world.state == "title" and ev.key in (pygame.K_RETURN, pygame.K_SPACE):
                    reset_world(world, True)
                elif world.state == "playing":
                    if ev.key in (pygame.K_ESCAPE, pygame.K_p):
                        world.state = "paused"
                    elif ev.key == pygame.K_1:
                        world.weapon = 1
                    elif ev.key == pygame.K_2:
                        world.weapon = 2
                    elif ev.key == pygame.K_r:
                        reset_world(world, True)
                elif world.state == "paused":
                    if ev.key in (pygame.K_ESCAPE, pygame.K_p, pygame.K_RETURN):
                        world.state = "playing"
                    elif ev.key == pygame.K_r:
                        reset_world(world, True)
                elif world.state in ("victory", "gameover") and ev.key in (pygame.K_RETURN, pygame.K_r):
                    reset_world(world, True)

        update_world(world, dt, pygame.key.get_pressed(), pygame.mouse.get_pos(), pygame.mouse.get_pressed()[0])
        draw_world(screen, world, fonts)
        pygame.display.flip()


if __name__ == "__main__":
    main()
