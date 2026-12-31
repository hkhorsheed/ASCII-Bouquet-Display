import math
import os
import random
import select
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from queue import Empty, SimpleQueue

# Version 6 - GPIO buttons + Reset, Final Version
YES_GPIO = 17  # BCM 17, physical pin 11
NO_GPIO = 27   # BCM 27, physical pin 13

FPS = 24
SPIN_SPEED = 0.6
BUNNY_DURATION = 7.0
TILT = 0.30
CAM_DIST = 4.0
MESSAGE = "for you ♥"
# “تقبلين تصيرين حبيبتي؟” visual.
QUESTION_BITMAP = (
    "........................................................................................................................................................",
    ".########......######........##......##....######....##......##........######......########....########..##########..########....##########....######...",
    ".########......######........##......##....######....##......##........######......########....########..##########..########....##########....######...",
    ".##......##..##......##......##......##..##......##..##......##......##......##..##..........##..........##..........##......##......##......##......##.",
    ".##......##..##......##......##......##..##......##..##......##......##......##..##..........##..........##..........##......##......##......##......##.",
    ".##......##..##......##........##..##....##......##..##......##......##......##..##..........##..........##..........##......##......##..............##.",
    ".##......##..##......##........##..##....##......##..##......##......##......##..##..........##..........##..........##......##......##..............##.",
    ".##......##..##......##..........##......##......##..##......##......##########..##..........##..........########....########........##............##...",
    ".##......##..##......##..........##......##......##..##......##......##########..##..........##..........########....########........##............##...",
    ".##......##..##......##..........##......##......##..##......##......##......##..##..........##..........##..........##..............##..........##.....",
    ".##......##..##......##..........##......##......##..##......##......##......##..##..........##..........##..........##..............##..........##.....",
    ".##......##..##......##..........##......##......##..##......##......##......##..##..........##..........##..........##..............##.................",
    ".##......##..##......##..........##......##......##..##......##......##......##..##..........##..........##..........##..............##.................",
    ".########......######............##........######......######........##......##....########....########..##########..##..............##..........##.....",
    ".########......######............##........######......######........##......##....########....########..##########..##..............##..........##.....",
    "........................................................................................................................................................",
    "........................................................................................................................................................",
)
NUM_HEARTS = 18

WHITE = [244, 248, 251, 254, 255, 231]
PINK = [125, 162, 168, 205, 211, 218, 225]
RED = [52, 88, 124, 160, 196, 203]
PURPLE = [54, 91, 97, 134, 140, 183]
YELLOW = [136, 178, 214, 220, 226, 229]
ORANGE = [130, 166, 202, 208, 214, 216]
GOLD_CENTER = [94, 136, 178, 214, 220]
DARK_CENTER = [52, 58, 94, 130, 136]
GREENS = [22, 28, 28, 34, 35, 71, 77, 114]
PAPER = [101, 144, 187, 223, 230, 231]
RIBBON = [88, 125, 161, 197, 204, 211]
HEART_COLORS = [161, 197, 204, 205, 211, 218]
MSG_COLORS = [161, 168, 205, 211, 218, 225, 218, 211, 205, 168]
BURST_DURATION = 0.65
FLOWER_INTRO_DURATION = 2.2
CELEBRATION_SCENES = ("flowers", "bunny", "heart")
STATE_PATH = Path(__file__).with_name(".bouquet_state.sqlite6")
ANNIVERSARY = datetime(2026, 12, 16, 14, 37, 43, tzinfo=ZoneInfo("America/Denver"))
SHADE = ".:-=+*%@"
PETAL_SHADE = "+*#%"
RESET = "\033[0m"
PIVOT_Y = 0.2

_L = (-0.45, 0.6, 0.66)
_n = math.sqrt(sum(v * v for v in _L))
LX, LY, LZ = (v / _n for v in _L)

DISC_TYPES = [
    (WHITE, GOLD_CENTER, 13),
    (PINK, GOLD_CENTER, 8),
    (RED, DARK_CENTER, 6),
    (PURPLE, GOLD_CENTER, 7),
    (YELLOW, DARK_CENTER, 12),
    (ORANGE, DARK_CENTER, 9),
]
TULIP_COLORS = [RED, PINK, YELLOW]


def norm(v):
    m = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) or 1.0
    return (v[0] / m, v[1] / m, v[2] / m)


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def basis(axis):
    helper = (0.0, 1.0, 0.0) if abs(axis[1]) < 0.9 else (1.0, 0.0, 0.0)
    u = norm(cross(helper, axis))
    return u, cross(axis, u)


def add(p, d, k):
    return (p[0] + d[0] * k, p[1] + d[1] * k, p[2] + d[2] * k)


def build_scene():
    rnd = random.Random(21)
    pts = []
    neck = (0.0, -0.12, 0.0)

    C, D = (0.0, 0.12, 0.0), 0.64
    N = 10
    golden = math.pi * (3 - math.sqrt(5))
    heads = []
    for i in range(N):
        el = math.radians(88 - 60 * math.sqrt(i / (N - 1)))
        az = i * golden
        d = (math.cos(el) * math.cos(az), math.sin(el), math.cos(el) * math.sin(az))
        pos = add(C, d, D * rnd.uniform(0.92, 1.05))
        heads.append((pos, norm(d)))

    tulip_slots = {3, 8}
    flowers = []
    disc_i = 0
    for idx, (pos, axis) in enumerate(heads):
        base = add(pos, axis, -0.03)
        for j in range(70):
            t = j / 69
            p = (base[0] + (neck[0] - base[0]) * t, base[1] + (neck[1] - base[1]) * t,
                 base[2] + (neck[2] - base[2]) * t)
            pts.append((p[0], p[1], p[2], axis[0], 0.0, axis[2], GREENS, -0.15, True, None))

        if idx in tulip_slots:
            n_t = len([k for k in tulip_slots if k < idx])
            flowers.append((pos, "tulip", TULIP_COLORS[n_t % len(TULIP_COLORS)], None, 0,
                            0.11, rnd.uniform(0, 6.28)))
        else:
            petals, center, n_pet = DISC_TYPES[disc_i % len(DISC_TYPES)]
            disc_i += 1
            flowers.append((pos, "disc", petals, center, n_pet,
                            rnd.uniform(0.12, 0.14), rnd.uniform(0, 6.28)))

    for i in range(8):
        a = (i + 0.4) / 8 * 2 * math.pi
        c, s = math.cos(a), math.sin(a)
        base = (0.26 * c, 0.30, 0.26 * s)
        d = norm((c, 0.15, s))
        side = (-s, 0.0, c)
        n = norm(cross(side, d))
        L, W = 0.30, 0.07
        for ti in range(32):
            t = ti / 31
            for wi in range(-5, 6):
                w = wi / 5
                curl = 0.025 * w * w
                p = (base[0] + d[0] * L * t + side[0] * W * math.sin(math.pi * t) * w + n[0] * curl,
                     base[1] + d[1] * L * t - 0.10 * t * t + n[1] * curl,
                     base[2] + d[2] * L * t + side[2] * W * math.sin(math.pi * t) * w + n[2] * curl)
                rib = -0.25 if wi == 0 else 0.0
                pts.append((p[0], p[1], p[2], n[0], n[1], n[2], GREENS, rib, True, None))

    y0, y1, r0, r1 = -0.20, 0.30, 0.06, 0.36
    k = (r1 - r0) / (y1 - y0)
    rings = 50
    for i in range(rings):
        t = i / (rings - 1)
        r = r0 + (r1 - r0) * t
        count = max(8, int(170 * r))
        for j in range(count):
            ph = (j + rnd.random()) / count * 2 * math.pi
            c, s = math.cos(ph), math.sin(ph)
            y = y0 + (y1 - y0) * t
            if t > 0.9:
                y += 0.03 * math.sin(9 * ph)
            fold = 0.3 * (abs(math.sin(5 * ph)) - 0.6)
            nn = norm((c, -k, s))
            pts.append((r * c, y, r * s, nn[0], nn[1], nn[2], PAPER, fold, False, None))

    for i in range(7):
        a = i / 7 * 2 * math.pi
        sx, sz = 0.025 * math.cos(a), 0.025 * math.sin(a)
        for j in range(40):
            t = j / 39
            pts.append((sx * (1 + 1.2 * t), -0.20 - 0.30 * t, sz * (1 + 1.2 * t),
                        math.cos(a), 0.0, math.sin(a), GREENS, -0.1, True, None))

    by = -0.12
    br = r0 + k * (by - y0) + 0.01
    for j in range(90):
        ph = j / 90 * 2 * math.pi
        for dy in (-0.012, 0.0, 0.012):
            pts.append((br * math.cos(ph), by + dy, br * math.sin(ph),
                        math.cos(ph), 0.0, math.sin(ph), RIBBON, 0.0, False, None))
    knot = (0.0, by, br + 0.01)
    for side in (-1, 1):
        for j in range(70):
            a = j / 70 * 2 * math.pi
            lx = side * (0.07 + 0.07 * math.cos(a))
            ly = 0.04 * math.sin(a) + 0.02 * (0.07 + 0.07 * math.cos(a)) / 0.14
            for fill in (1.0, 0.7):
                pts.append((knot[0] + lx * fill, knot[1] + ly * fill, knot[2] + 0.01,
                            side * 0.3, 0.2, 0.93, RIBBON, 0.1, True, None))
        for j in range(30):
            t = j / 29
            pts.append((knot[0] + side * 0.06 * t, knot[1] - 0.15 * t, knot[2] + 0.015,
                        side * 0.2, 0.0, 0.98, RIBBON, -0.05 + 0.05 * math.sin(t * 9), True, None))
    for dx in (-0.01, 0.0, 0.01):
        pts.append((dx, by, knot[2] + 0.02, 0, 0, 1, RIBBON, 0.2, True, "@"))

    babies = []
    for _ in range(90):
        a = rnd.random() * 2 * math.pi
        el = rnd.uniform(0.3, 1.4)
        rr = rnd.uniform(0.40, 0.58)
        babies.append((rr * math.cos(a) * math.cos(el), C[1] + rr * math.sin(el),
                       rr * math.sin(a) * math.cos(el), rnd.uniform(0, 6.28)))

    sparkles = []
    for _ in range(30):
        a = rnd.random() * 2 * math.pi
        rr = rnd.uniform(0.75, 0.95)
        sparkles.append((rr * math.cos(a), rnd.uniform(-0.3, 1.0), rr * math.sin(a),
                         rnd.uniform(0, 6.28), rnd.uniform(1.5, 4.0)))

    return pts, flowers, babies, sparkles


def update_hearts(hearts, dt):
    while len(hearts) < NUM_HEARTS:
        hearts.append([random.random(), random.random(), random.uniform(0.03, 0.08),
                       random.uniform(0, 6.28), random.choice(HEART_COLORS)])
    for h in hearts:
        h[1] -= h[2] * dt
        if h[1] < 0:
            h[0], h[1], h[4] = random.random(), 1.0, random.choice(HEART_COLORS)


def floating_hearts(hearts, t, cols, rows):
    for x, y, _, phase, color in hearts:
        col = int((x + 0.015 * math.sin(t * 1.2 + phase)) * cols) % cols
        yield col, int(y * rows), "♥", color


def sparkle_style(t, phase, speed):
    twinkle = math.sin(t * speed + phase)
    if twinkle > 0.85:
        return "*", 231
    if twinkle > 0.4:
        return "+", 225
    if twinkle > 0:
        return "·", 218
    return " ", 0


def question_title(cols, rows):
    width = min(cols - 2, max(20, int(cols * 0.84)))
    source_width, source_height = len(QUESTION_BITMAP[0]), len(QUESTION_BITMAP)
    width = min(width, (rows - 6) * 2 * source_width // source_height)
    height = max(2, round(width * source_height / (2 * source_width)))
    dots = (1, 8, 2, 16, 4, 32, 64, 128)
    lines = []
    for row in range(height):
        line = []
        for col in range(width):
            mask = 0
            for i, dot in enumerate(dots):
                x = (col * 2 + i % 2) * source_width // (width * 2)
                y = (row * 4 + i // 2) * source_height // (height * 4)
                if QUESTION_BITMAP[y][x] == "#":
                    mask |= dot
            line.append(chr(0x2800 + mask) if mask else " ")
        lines.append("".join(line))
    return lines


def render_question(sparkles, t, cols, rows, hearts, title, show_no_feedback=False):
    chars = [[" "] * cols for _ in range(rows)]
    colors = [[0] * cols for _ in range(rows)]
    view_rows = rows - 2

    for col, row, ch, color in floating_hearts(hearts, t, cols, view_rows):
        if 0 <= row < view_rows:
            chars[row][col], colors[row][col] = ch, color

    for x, y, _, phase, speed in sparkles:
        col = int((0.5 + 0.5 * x) * cols)
        row = int((1.0 - y) / 1.3 * view_rows)
        ch, color = sparkle_style(t, phase, speed)
        if ch != " " and 0 <= row < view_rows and 0 <= col < cols:
            chars[row][col], colors[row][col] = ch, color

    title_top = max(1, (view_rows - len(title) - 2) // 2)
    choice_row = title_top + len(title) + 1
    for row in range(title_top - 1, choice_row + 2):
        chars[row] = [" "] * cols

    choices = "YES    NO"
    labels = [
        (title_top - 1, "♥", 211),
        (choice_row, choices, 218),
    ]
    labels.extend((title_top + i, line, 225) for i, line in enumerate(title))
    for row, label, color in labels:
        left = (cols - len(label)) // 2
        for col, ch in enumerate(label, left):
            chars[row][col], colors[row][col] = ch, color

    if show_no_feedback:
        label = "wrong choice d:"
        no_center = (cols - len(choices)) // 2 + len(choices) - len("NO") // 2
        left = min(cols - len(label), no_center - len(label) // 2)
        for col, ch in enumerate(label, left):
            chars[choice_row + 1][col], colors[choice_row + 1][col] = ch, 218

    return finish_frame(chars, colors, t, message="")


def build_burst():
    rnd = random.Random(37)
    particles = []
    for i in range(100):
        angle = rnd.uniform(0, math.tau)
        speed = rnd.uniform(0.24, 0.95)
        particles.append((
            math.cos(angle) * speed,
            math.sin(angle) * speed,
            rnd.uniform(0.52, 1.2),
            "*" if i % 3 else "♥",
            rnd.choice(HEART_COLORS),
        ))
    return particles


def render_burst(particles, t, cols, rows):
    chars = [[" "] * cols for _ in range(rows)]
    colors = [[0] * cols for _ in range(rows)]
    view_rows = rows - 2
    progress = t / BURST_DURATION
    distance = 1 - (1 - progress) ** 2
    for dx, dy, lifetime, ch, color in particles:
        col = int(cols * (0.5 + dx * distance))
        row = int(view_rows * (0.5 + dy * distance))
        if progress < lifetime and 0 <= col < cols and 0 <= row < view_rows:
            chars[row][col] = ch if progress < lifetime * 0.8 else "·"
            colors[row][col] = color
    return finish_frame(chars, colors, t, message="")


def render(scene, t, cols, rows, hearts, intro=1.0):
    pts, flowers, babies, sparkles = scene
    chars = [[" "] * cols for _ in range(rows)]
    colors = [[0] * cols for _ in range(rows)]
    zbuf = [[-1e9] * cols for _ in range(rows)]

    view_rows = rows - 2
    scale = max(1.0, min((view_rows - 2) / 1.65, (cols - 2) / 2.7))
    sx_scale = scale * 2.0
    cx = cols / 2
    rise = 1 - (1 - intro) ** 2
    cy = 0.60 * (view_rows - 1) + (1 - rise) * view_rows * 0.36
    reveal_height = -0.22 + 1.32 * min(1.0, intro / 0.8)

    ang = t * SPIN_SPEED
    ca, sa = math.cos(ang), math.sin(ang)
    ct, st = math.cos(TILT), math.sin(TILT)

    def project(x, y, z):
        xr = x * ca - z * sa
        zr = x * sa + z * ca
        yp = y - PIVOT_Y
        yt = yp * ct - zr * st
        zt = yp * st + zr * ct
        f = CAM_DIST / (CAM_DIST - zt)
        return int(cx + xr * f * sx_scale), int(cy - yt * f * scale), zt

    def project_f(x, y, z):
        xr = x * ca - z * sa
        zr = x * sa + z * ca
        yp = y - PIVOT_Y
        yt = yp * ct - zr * st
        zt = yp * st + zr * ct
        f = CAM_DIST / (CAM_DIST - zt)
        return cx + xr * f * sx_scale, cy - yt * f * scale, zt, f

    def plot(col, row, z, ch, color):
        if 0 <= row < view_rows and 0 <= col < cols and z > zbuf[row][col]:
            zbuf[row][col] = z
            chars[row][col] = ch
            colors[row][col] = color

    if intro >= 1.0:
        for col, row, ch, color in floating_hearts(hearts, t, cols, view_rows):
            plot(col, row, -50, ch, color)

    for x, y, z, nx, ny, nz, pal, tone, two_sided, override in pts:
        if y > reveal_height:
            continue
        col, row, zt = project(x, y, z)
        nxr = nx * ca - nz * sa
        nzr = nx * sa + nz * ca
        nyt = ny * ct - nzr * st
        nzt = ny * st + nzr * ct
        dot = nxr * LX + nyt * LY + nzt * LZ
        if two_sided and dot < 0:
            dot = -dot * 0.55
        b = 0.25 + 0.75 * max(0.0, dot) + tone
        b = min(0.999, max(0.0, b))
        if override == "P":
            ch = PETAL_SHADE[int(b * len(PETAL_SHADE))]
        else:
            ch = override or SHADE[int(b * len(SHADE))]
        plot(col, row, zt, ch, pal[int(b * len(pal))])

    for (x, y, z), kind, pal, cpal, n_pet, R, seed in flowers:
        bloom_start = 0.22 + 0.4 * y
        bloom = min(1.0, max(0.0, (intro - bloom_start) / 0.38))
        if bloom == 0:
            continue
        fx, fy, zt, f = project_f(x, y, z)
        radius = R * (1 - (1 - bloom) ** 2)
        rx, ry = radius * f * sx_scale, radius * f * scale
        dim = -0.4 * (1 - min(1.0, max(0.0, (zt + 0.6) / 1.2)))
        rot = seed + ang * 0.7
        for row in range(int(fy - ry) - 1, int(fy + ry) + 2):
            dy = (row + 0.5 - fy) / ry
            for col in range(int(fx - rx) - 1, int(fx + rx) + 2):
                dx = (col + 0.5 - fx) / rx
                if kind == "disc":
                    s = math.sqrt(dx * dx + dy * dy)
                    if s > 1.0:
                        continue
                    if s < 0.3:
                        b = 0.55 - 0.35 * dx - 0.35 * dy + dim
                        b = min(0.999, max(0.0, b))
                        plot(col, row, zt + 0.06, "@" if s < 0.17 else "o", cpal[int(b * len(cpal))])
                        continue
                    ph = math.atan2(dy, dx)
                    reach = 0.32 + 0.68 * abs(math.cos(n_pet * (ph + rot) / 2)) ** 0.7
                    if s > reach:
                        continue
                    edge = -0.22 if s > reach - 0.14 else 0.0
                    b = 0.62 - 0.22 * dx - 0.28 * dy + 0.12 * s + edge + dim
                    b = min(0.999, max(0.0, b))
                    plot(col, row, zt + 0.04 * (1 - s),
                         PETAL_SHADE[int(b * len(PETAL_SHADE))], pal[int(b * len(pal))])
                else:
                    v = (1 - dy) / 2
                    if v < 0 or v > 1:
                        continue
                    hw = 0.62 * math.sin(math.pi * 0.5 * min(1.0, v * 1.5 + 0.05))
                    if hw <= 0 or abs(dx) > hw:
                        continue
                    xn = dx / hw
                    if v > 0.72 + 0.28 * math.cos(1.5 * math.pi * xn) ** 2:
                        continue
                    seam = -0.25 if abs(abs(xn) - 0.33) < 0.12 and v > 0.3 else 0.0
                    b = 0.55 - 0.3 * xn + 0.1 * v + seam + dim
                    b = min(0.999, max(0.0, b))
                    plot(col, row, zt + 0.03,
                         PETAL_SHADE[int(b * len(PETAL_SHADE))], pal[int(b * len(pal))])

    if intro >= 1.0:
        for x, y, z, phase in babies:
            col, row, zt = project(x, y, z)
            star = math.sin(t * 2 + phase) > 0.6
            plot(col, row, zt + 0.02, "*" if star else "·", 231 if star else 255)

        for x, y, z, phase, speed in sparkles:
            col, row, zt = project(x, y, z)
            ch, color = sparkle_style(t, phase, speed)
            if ch != " ":
                plot(col, row, zt, ch, color)

    return finish_frame(chars, colors, t, message=MESSAGE if intro >= 0.85 else "")


BUNNY = (
    "    ###     ###    ",
    "   #####   #####   ",
    "   #####   #####   ",
    "   #####   #####   ",
    "    ####   ####    ",
    "    ###########    ",
    "  ###############  ",
    " ################# ",
    " ####.#######.#### ",
    " ################# ",
    "  #######x#######  ",
    "   #############   ",
    "    OOOOOOOOOOO    ",
    "   OOOOOOOOOOOOO   ",
    "  OOOOOOOOOOOOOOO  ",
    " #OOOOOOOOOOOOOOO# ",
    "  OOOOOOOOOOOOOOO  ",
    "   OOOOOOOOOOOOO   ",
    "    ##### #####    ",
    "    ##### #####    "
)

SMALL_BUNNY = (
    "  ##   ##  ",
    "  ##   ##  ",
    "  #######  ",
    " ######### ",
    " ##.###.## ",
    " ####x#### ",
    "  OOOOOOO  ",
    " #OOOOOOO# ",
    "  ### ###  ",
)
BUNNY_COLORS = {"#": 231, "O": 208, ".": 240, "-": 240, "x": 240}
CLOUDS = (
    (
        (
            "          .---.     ",
            "     .---'     '---.        ",
            "  .-'               '---.   ",
            " (                       )  ",
            "  '---------------------'   ",
        ),
        0, 5, 0.45,
    ),
    (
        (
            "      .--.      ",
            "  .--'    '--.   ",
            " (            )  ",
            "  '----------'   ",
        ),
        0.45, -3, 0.85,
    ),
    (("    .---.     ", " .-'     '-.  ", "(___________) "), 0.9, 4, 0.68),
)
COMPACT_CLOUDS = (
    (("     .--.       ", " .--'    '---.  ", "(_____________) "), 0, 5, 0.45),
    (("   .--.    ", " _(    )_  ", " '------'  "), 0.45, -3, 0.85),
    (("  .--.  ", " (____) "), 0.9, 4, 0.68),
)
MEADOW_GRASS = "___,____.____,___"


def draw_meadow(chars, colors, ground):
    cols = len(chars[0])
    for col in range(cols):
        chars[ground][col] = MEADOW_GRASS[col % len(MEADOW_GRASS)]
        colors[ground][col] = 71

    flowers = ((cols // 6, 229), (cols - 1 - cols // 6, 225))
    for col, color in flowers:
        chars[ground - 2][col] = "*"
        colors[ground - 2][col] = color
        chars[ground - 1][col - 1:col + 2] = ["\\", "|", "/"]
        colors[ground - 1][col - 1:col + 2] = [77, 77, 77]


def render_bunny(t, cols, rows):
    chars = [[" "] * cols for _ in range(rows)]
    colors = [[0] * cols for _ in range(rows)]
    view_rows = rows - 2
    bunny = BUNNY if len(BUNNY) <= view_rows // 3 else SMALL_BUNNY
    top = view_rows - len(bunny)
    left = (cols - len(bunny[0])) // 2
    draw_meadow(chars, colors, view_rows)

    # Keep the large cloud near a third of a typical landscape terminal.
    clouds = CLOUDS if cols >= 64 and top >= 13 else COMPACT_CLOUDS
    for cloud, height, speed, phase in clouds:
        cloud_top = round(height * max(0, top - len(cloud)))
        width = max(map(len, cloud))
        track = cols + width
        cloud_left = int((phase * track + t * speed) % track) - width
        for r, line in enumerate(cloud, cloud_top):
            for c, ch in enumerate(line, cloud_left):
                if ch != " " and 0 <= c < cols:
                    chars[r][c] = ch
                    colors[r][c] = 255

    t %= BUNNY_DURATION
    blinking = 1.2 <= t < 1.4 or 4.6 <= t < 4.8
    ear_twitch = 2.5 <= t < 2.75 or 5.7 <= t < 5.95
    bob = int(3.4 <= t < 3.65)

    for r, line in enumerate(bunny):
        row = top + r - bob
        if not 0 <= row < view_rows:
            continue
        for c, ch in enumerate(line):
            if ch == " ":
                continue
            if ch == "." and blinking:
                ch = "-"
            twitch_offset = int(ear_twitch and r < 2 and c > len(line) // 2)
            col = left + c + twitch_offset
            if 0 <= col < cols:
                chars[row][col] = ch
                colors[row][col] = BUNNY_COLORS[ch]

    return finish_frame(chars, colors, t, message="")


HEART_SPRITE = (
    "  #######   #######  ",
    " ######### ######### ",
    "#####################",
    " ################### ",
    "   ###############   ",
    "     ###########     ",
    "       #######       ",
    "         ###         ",
    "          #          ",
)


def has_accepted(path):
    if not path.exists():
        return False
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS answer (id INTEGER PRIMARY KEY, accepted_at TEXT NOT NULL)"
        )
        return connection.execute("SELECT 1 FROM answer WHERE id = 1").fetchone() is not None


def record_yes(accepted_at, path):
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS answer (id INTEGER PRIMARY KEY, accepted_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT OR IGNORE INTO answer VALUES (1, ?)", (accepted_at.isoformat(),)
        )
        saved_at, = connection.execute("SELECT accepted_at FROM answer WHERE id = 1").fetchone()
    return datetime.fromisoformat(saved_at)


def render_heart(t, cols, rows, accepted_at, now):
    chars = [[" "] * cols for _ in range(rows)]
    colors = [[0] * cols for _ in range(rows)]
    heart_area = rows - 5
    height = min(len(HEART_SPRITE), heart_area)
    top = (heart_area - height) // 2
    angle = t * 1.6
    turn = math.cos(angle)
    width = max(3, round(min(cols - 2, 27) * (0.16 + 0.84 * abs(turn))))
    left = (cols - width) // 2

    for r in range(height):
        line = HEART_SPRITE[r * (len(HEART_SPRITE) - 1) // (height - 1)]
        for c in range(width):
            source_col = round(c * (len(line) - 1) / (width - 1))
            if turn < 0:
                source_col = len(line) - 1 - source_col
            if line[source_col] == "#":
                shade = round((len(HEART_COLORS) - 1) * (0.25 + 0.75 * (1 - c / width)))
                chars[top + r][left + c] = "♥"
                colors[top + r][left + c] = HEART_COLORS[shade]

    seconds = max(0, int(now.timestamp() - accepted_at.timestamp()))
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    labels = (
        ("Person1 ♥ Person2", 225),
        (accepted_at.strftime("%Y-%m-%d %H:%M:%S"), 218),
        (f"{days}d {hours:02}:{minutes:02}:{seconds:02}", 211),
    )
    for row, (label, color) in enumerate(labels, rows - 4):
        left = (cols - len(label)) // 2
        for col, ch in enumerate(label, left):
            chars[row][col], colors[row][col] = ch, color
    return finish_frame(chars, colors, t, message="")


def finish_frame(chars, colors, t, message=MESSAGE):
    rows, cols = len(chars), len(chars[0])
    mrow = rows - 2
    start = max(0, (cols - len(message)) // 2)
    shift = int(t * 6)
    for i, ch in enumerate(message):
        if start + i < cols:
            chars[mrow][start + i] = ch
            colors[mrow][start + i] = MSG_COLORS[(i + shift) % len(MSG_COLORS)]

    lines = []
    for r in range(rows):
        rc, rcol = chars[r], colors[r]
        last = -1
        parts = []
        for c in range(cols):
            ch = rc[c]
            if ch != " " and rcol[c] != last:
                last = rcol[c]
                parts.append(f"\033[38;5;{last}m")
            parts.append(ch)
        lines.append("".join(parts))
    return "\033[H" + "\n".join(lines) + RESET


def read_keys():
    if not sys.stdin.isatty():
        return b""
    if os.name == "nt":
        import msvcrt

        return msvcrt.getch() if msvcrt.kbhit() else b""

    fd = sys.stdin.fileno()
    ready, _, _ = select.select([fd], [], [], 0)
    return os.read(fd, 64) if ready else b""


def gpio_enabled():
    """Enable GPIO automatically on Raspberry Pi; allow keyboard-only testing."""
    if "--keyboard-only" in sys.argv:
        return False
    if "--gpio" in sys.argv:
        return True
    try:
        return b"Raspberry Pi" in Path("/proc/device-tree/model").read_bytes()
    except OSError:
        return False


def read_button_keys(events):
    keys = bytearray()
    while True:
        try:
            keys.append(events.get_nowait())
        except Empty:
            return bytes(keys)


def main():
    if os.name == "nt":
        os.system("")
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    scene = build_scene()
    hearts = []
    terminal_settings = None
    active_scene = "bunny" if has_accepted(STATE_PATH) else "question"
    show_no_feedback = False
    introducing_flowers = False
    replay_burst_start = None
    _, _, _, sparkles = scene
    burst = build_burst()
    start = last = time.perf_counter()
    last_size = None
    button_events = SimpleQueue()
    buttons = []
    try:
        if gpio_enabled():
            from gpiozero import Button

            yes_button = Button(YES_GPIO, pull_up=True, bounce_time=0.08)
            buttons.append(yes_button)
            no_button = Button(NO_GPIO, pull_up=True, bounce_time=0.08)
            buttons.append(no_button)

            # Uppercase Y identifies the physical YES/NEXT button
            # Callbacks only queue events, the animation loop processes them
            yes_button.when_pressed = lambda: button_events.put(ord("Y"))
            no_button.when_pressed = lambda: button_events.put(ord("n"))

        if os.name != "nt" and sys.stdin.isatty():
            import termios
            import tty

            terminal_fd = sys.stdin.fileno()
            terminal_settings = termios.tcgetattr(terminal_fd)
            tty.setcbreak(terminal_fd)
        sys.stdout.write("\033[?25l\033[2J")
        while True:
            now = time.perf_counter()
            dt, last = now - last, now
            for key in read_keys().lower() + read_button_keys(button_events):
                if active_scene == "question" and key == ord("n"):
                    show_no_feedback = True
                elif active_scene == "question" and key in (ord("y"), ord("Y")):
                    record_yes(ANNIVERSARY, STATE_PATH)
                    active_scene = "burst"
                    start = now
                elif active_scene in CELEBRATION_SCENES and key == ord("n"):
                    replay_burst_start = now
                elif active_scene in CELEBRATION_SCENES and key in (ord(" "), ord("Y")):
                    index = CELEBRATION_SCENES.index(active_scene)
                    active_scene = CELEBRATION_SCENES[(index + 1) % len(CELEBRATION_SCENES)]
                    introducing_flowers = False
                    start = now
            size = shutil.get_terminal_size((80, 30))
            cols, rows = max(20, size.columns - 1), max(12, size.lines - 1)
            if (cols, rows) != last_size:
                sys.stdout.write("\033[2J")
                last_size = (cols, rows)
                title = question_title(cols, rows)
            update_hearts(hearts, dt)
            elapsed = now - start
            if active_scene == "burst" and elapsed >= BURST_DURATION:
                active_scene = "flowers"
                introducing_flowers = True
                elapsed = 0
                start = now
            if replay_burst_start is not None and now - replay_burst_start >= BURST_DURATION:
                replay_burst_start = None
            if active_scene == "question":
                frame = render_question(sparkles, elapsed, cols, rows, hearts, title, show_no_feedback)
            elif active_scene == "burst":
                frame = render_burst(burst, elapsed, cols, rows)
            elif replay_burst_start is not None:
                frame = render_burst(burst, now - replay_burst_start, cols, rows)
            elif active_scene == "bunny":
                frame = render_bunny(elapsed, cols, rows)
            elif active_scene == "heart":
                frame = render_heart(elapsed, cols, rows, ANNIVERSARY, datetime.now().astimezone())
            else:
                intro = min(1.0, elapsed / FLOWER_INTRO_DURATION) if introducing_flowers else 1.0
                frame = render(scene, elapsed, cols, rows, hearts, intro)
            sys.stdout.write(frame)
            sys.stdout.flush()
            wait = 1 / FPS - (time.perf_counter() - now)
            if wait > 0:
                time.sleep(wait)
    except KeyboardInterrupt:
        pass
    finally:
        for button in buttons:
            button.close()
        if terminal_settings is not None:
            termios.tcsetattr(terminal_fd, termios.TCSANOW, terminal_settings)
        sys.stdout.write(RESET + "\033[?25h\033[2J\033[H")
        print("\033[38;5;205m♥\033[0m")


if __name__ == "__main__":
    main()
