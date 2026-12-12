"""장면 일러스트 생성기 (Pillow).

assets/scenes/ 에 실사 재료가 없을 때 쓰는 대체 그림이다.
그림 안에는 글자·로고·얼굴을 넣지 않는다. 글자는 make_video.py 의 자막 레이어에서만 올린다.

좌표는 모두 1080x1920 디자인 좌표계 기준이고, K 배로 키워 그린 뒤 축소해서 계단 현상을 없앤다.
"""
import math
import random

from PIL import Image, ImageDraw

W, H = 1080, 1920
OVERSCAN = 1.15          # 켄 번즈(느린 줌)용 여유 해상도
SS = 2                   # 슈퍼샘플링 배율
K = OVERSCAN * SS

STEEL = "#C5CFD9"
STEEL_LIGHT = "#E9EEF2"
STEEL_DARK = "#93A2B1"
STEEL_DEEP = "#5F6E7E"
SKIN = "#F3C9A8"
SKIN_SHADE = "#DDAA85"
WHITE = "#FFFFFF"
SCRAPS = ["#F08A4B", "#6DBF67", "#E0584F", "#8A5A3C", "#F2C14E", "#4E9A51"]


def rgba(hex_color, alpha=255):
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


class Cv:
    """디자인 좌표로 그리는 얇은 캔버스 래퍼."""

    def __init__(self, w=W, h=H, bg=None):
        self.w, self.h = w, h
        size = (round(w * K), round(h * K))
        if bg is None:
            self.im = Image.new("RGBA", size, (0, 0, 0, 0))
        else:
            self.im = Image.new("RGBA", size, rgba(bg))
        self.d = ImageDraw.Draw(self.im, "RGBA")

    def rect(self, x, y, w, h, r=0, fill=None, outline=None, width=0):
        self.d.rounded_rectangle(
            [x * K, y * K, (x + w) * K, (y + h) * K],
            radius=r * K, fill=fill, outline=outline, width=round(width * K))

    def ellipse(self, cx, cy, rx, ry, fill=None, outline=None, width=0):
        self.d.ellipse(
            [(cx - rx) * K, (cy - ry) * K, (cx + rx) * K, (cy + ry) * K],
            fill=fill, outline=outline, width=round(width * K))

    def circle(self, cx, cy, r, fill=None, outline=None, width=0):
        self.ellipse(cx, cy, r, r, fill, outline, width)

    def poly(self, pts, fill):
        self.d.polygon([(x * K, y * K) for x, y in pts], fill=fill)

    def line(self, pts, width, fill):
        """끝과 꺾이는 곳이 둥근 굵은 선."""
        self.d.line([(x * K, y * K) for x, y in pts], fill=fill,
                    width=round(width * K), joint="curve")
        for x, y in pts:
            self.circle(x, y, width / 2, fill=fill)

    def arc(self, cx, cy, r, start, end, width, fill):
        self.d.arc([(cx - r) * K, (cy - r) * K, (cx + r) * K, (cy + r) * K],
                   start, end, fill=fill, width=round(width * K))

    def star(self, cx, cy, r, fill):
        """네 꼭지 반짝임."""
        pts = []
        for i in range(8):
            rad = r if i % 2 == 0 else r * 0.26
            a = math.pi / 4 * i - math.pi / 2
            pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
        self.poly(pts, fill)

    def paste(self, other, cx, cy, angle=0.0, scale=1.0):
        """다른 캔버스(투명 배경)를 회전·축소해서 중심 (cx, cy)에 얹는다."""
        im = other.im
        if scale != 1.0:
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        if angle:
            im = im.rotate(angle, resample=Image.BICUBIC, expand=True)
        self.im.alpha_composite(im, (round(cx * K - im.width / 2), round(cy * K - im.height / 2)))

    def export(self):
        return self.im.convert("RGB").resize(
            (round(self.w * OVERSCAN), round(self.h * OVERSCAN)), Image.LANCZOS)


# ---------- 공용 부품 ----------

def soft_blob(c, cx, cy, r, color, alpha=255):
    c.circle(cx, cy, r, fill=rgba(color, alpha))


def basin_top(c, x, y, w, h, tint=None):
    """위에서 내려다본 싱크볼."""
    c.rect(x + 6, y + 16, w, h, r=64, fill=(22, 38, 74, 46))
    c.rect(x, y, w, h, r=64, fill=STEEL_LIGHT)
    c.rect(x + 34, y + 34, w - 68, h - 68, r=46, fill=STEEL)
    c.rect(x + 34, y + 34, w - 68, 46, r=46, fill=rgba(STEEL_DARK, 150))
    c.rect(x + 34, y + 34, 40, h - 68, r=46, fill=rgba(STEEL_DARK, 70))
    if tint:
        c.rect(x + 34, y + 34, w - 68, h - 68, r=46, fill=tint)


def drain(c, cx, cy, r):
    c.circle(cx, cy, r, fill=STEEL_DARK)
    c.circle(cx, cy, r - 12, fill=STEEL_DEEP)
    step = r * 0.36
    for i in range(-2, 3):
        for j in range(-2, 3):
            px, py = cx + i * step, cy + j * step
            if math.hypot(px - cx, py - cy) < r - 26:
                c.circle(px, py, r * 0.085, fill="#2C3A4D")


def faucet_top(c, cx, y_rim, length):
    c.rect(cx - 23, y_rim - 6, 46, length, r=23, fill=(22, 38, 74, 40))
    c.rect(cx - 26, y_rim - 14, 46, length, r=23, fill="#AEBBC8")
    c.rect(cx - 16, y_rim, 10, length - 34, r=5, fill=(255, 255, 255, 120))
    c.circle(cx - 3, y_rim - 6, 38, fill=STEEL_DARK)
    c.circle(cx - 3, y_rim - 6, 24, fill="#B9C5D0")


def scraps(c, cx, cy, spread, n, seed):
    rnd = random.Random(seed)
    for _ in range(n):
        a = rnd.uniform(0, math.tau)
        d = spread * math.sqrt(rnd.random())
        px, py = cx + d * math.cos(a), cy + d * math.sin(a) * 0.8
        col = rnd.choice(SCRAPS)
        kind = rnd.random()
        if kind < 0.45:
            c.ellipse(px, py, rnd.uniform(10, 22), rnd.uniform(7, 14), fill=col)
        elif kind < 0.75:
            c.circle(px, py, rnd.uniform(6, 13), fill=col)
        else:
            dx, dy = rnd.uniform(-26, 26), rnd.uniform(-18, 18)
            c.line([(px, py), (px + dx, py + dy)], rnd.uniform(7, 11), "#F4D58D")


def strainer_top(c, cx, cy, r, rim, shadow=True):
    """위에서 본 배수구 거름망."""
    if shadow:
        c.ellipse(cx + 14, cy + 22, r + 4, r + 2, fill=(22, 38, 74, 60))
    c.circle(cx, cy, r, fill=rim)
    c.circle(cx, cy, r - 16, fill="#F2F5F8")
    step = r / 5.2
    k = -5
    while k <= 5:
        off = k * step
        half = math.sqrt(max((r - 18) ** 2 - off ** 2, 0))
        if half > 4:
            c.line([(cx + off, cy - half), (cx + off, cy + half)], 3.2, STEEL_DARK)
            c.line([(cx - half, cy + off), (cx + half, cy + off)], 3.2, STEEL_DARK)
        k += 1
    c.circle(cx, cy, r - 16, outline=rgba(STEEL_DEEP, 120), width=4)
    c.circle(cx, cy, 15, fill=rim)


def sparkles(c, pts, color):
    for x, y, r in pts:
        c.star(x, y, r, color)


def finger(c, p1, p2, width):
    c.line([p1, p2], width + 8, SKIN_SHADE)
    c.line([p1, p2], width, SKIN)


def tiles(c, y0, y1, size, color):
    y = y0
    while y < y1:
        c.rect(0, y, W, 4, fill=color)
        y += size
    x = 0
    while x < W:
        c.rect(x, y0, 4, y1 - y0, fill=color)
        x += size


# ---------- 장면 ----------

def scene_contrast(p):
    """도입: 음식물이 걸린 배수구(위) ↔ 깨끗해진 싱크대(아래)."""
    c = Cv(bg="#D9CDB6")
    c.rect(0, 690, W, H - 690, fill=p["mint_light"])
    c.rect(0, 682, W, 16, fill=WHITE)
    # 위: 막힌 배수구
    basin_top(c, 100, 300, 880, 350, tint=(138, 110, 70, 60))
    faucet_top(c, 540, 300, 120)
    c.ellipse(540, 500, 250, 110, fill=(120, 92, 54, 110))
    c.ellipse(540, 506, 170, 74, fill=(104, 78, 44, 120))
    drain(c, 540, 500, 64)
    scraps(c, 540, 500, 150, 60, seed=7)
    scraps(c, 540, 500, 62, 26, seed=11)
    scraps(c, 300, 560, 60, 9, seed=3)
    scraps(c, 790, 450, 50, 8, seed=5)
    # 아래: 깨끗한 싱크대
    basin_top(c, 100, 730, 880, 350)
    faucet_top(c, 540, 730, 120)
    drain(c, 540, 930, 64)
    c.line([(760, 1010), (880, 1010)], 10, (255, 255, 255, 170))
    c.line([(880, 1010), (912, 960)], 10, (255, 255, 255, 170))
    sparkles(c, [(300, 860, 44), (372, 800, 20), (800, 880, 52), (724, 960, 22),
                 (236, 1000, 24)], p["yellow"])
    sparkles(c, [(300, 860, 18), (800, 880, 22)], WHITE)
    return c.export()


def scene_strainer_hand(p):
    """집에 있는 살림템: 손으로 배수구 거름망을 끼우는 장면."""
    c = Cv(bg=p["mint_light"])
    soft_blob(c, 900, 240, 260, p["yellow_light"])
    soft_blob(c, 120, 1250, 220, WHITE, 150)
    basin_top(c, 90, 300, 900, 780)
    faucet_top(c, 540, 300, 190)
    drain(c, 500, 760, 96)
    # 소매와 팔뚝 (오른쪽 아래에서 들어옴)
    c.line([(1120, 1230), (960, 1070)], 236, p["yellow"])
    c.line([(968, 1078), (940, 1050)], 250, p["yellow_deep"])
    c.line([(930, 1040), (800, 905)], 158, SKIN_SHADE)
    c.line([(930, 1040), (800, 905)], 148, SKIN)
    # 손등
    c.ellipse(752, 852, 124, 112, fill=SKIN_SHADE)
    c.ellipse(750, 850, 118, 106, fill=SKIN)
    # 거름망 (배수구 위에 살짝 떠 있음)
    strainer_top(c, 540, 700, 138, p["mint_deep"])
    # 손가락 (거름망 테두리를 잡음)
    finger(c, (700, 770), (618, 640), 50)
    finger(c, (716, 800), (640, 716), 52)
    finger(c, (720, 846), (644, 794), 50)
    finger(c, (716, 900), (628, 866), 46)
    finger(c, (800, 800), (690, 600), 54)   # 엄지
    for x, y in [(618, 640), (640, 716), (644, 794), (628, 866), (690, 600)]:
        c.ellipse(x - 2, y - 2, 13, 11, fill=(255, 255, 255, 110))
    sparkles(c, [(250, 520, 34), (310, 470, 16), (840, 560, 22)], p["yellow"])
    return c.export()


def _phone(p, art):
    c = Cv(300, 600)
    c.rect(0, 0, 300, 600, r=48, fill=p["navy"])
    c.rect(14, 14, 272, 572, r=36, fill=p["mint_light"] if art != 1 else p["yellow_light"])
    if art == 0:      # 거름망
        c.rect(40, 150, 220, 220, r=36, fill=STEEL)
        strainer_top(c, 150, 260, 78, p["mint_deep"], shadow=False)
    elif art == 1:    # 세제 통
        c.rect(104, 210, 92, 170, r=26, fill=p["mint_deep"])
        c.rect(120, 250, 60, 70, r=12, fill=(255, 255, 255, 150))
        c.rect(136, 170, 28, 46, r=6, fill=p["navy"])
        c.rect(136, 156, 70, 20, r=10, fill=p["navy"])
    else:             # 접시
        c.circle(150, 270, 96, fill=WHITE)
        c.circle(150, 270, 96, outline=STEEL, width=6)
        c.circle(150, 270, 58, outline=STEEL, width=5)
    # 재생 버튼과 진행 막대 (특정 플랫폼 로고 아님)
    c.circle(150, 268, 44, fill=(22, 38, 74, 205))
    c.poly([(136, 244), (136, 292), (176, 268)], WHITE)
    c.rect(40, 516, 220, 12, r=6, fill=(22, 38, 74, 60))
    c.rect(40, 516, [120, 70, 160][art], 12, r=6, fill=p["mint_deep"])
    c.circle(40 + [120, 70, 160][art], 522, 12, fill=p["navy"])
    c.rect(112, 26, 76, 18, r=9, fill=p["navy"])
    return c


def scene_phones(p):
    """플랫폼 역할: 스마트폰 세 대에서 살림템 영상이 재생되는 장면."""
    c = Cv(bg=p["yellow_light"])
    soft_blob(c, 540, 700, 430, p["mint"], 150)
    soft_blob(c, 540, 700, 300, p["mint_light"], 190)
    c.ellipse(540, 1046, 330, 20, fill=(22, 38, 74, 36))
    c.paste(_phone(p, 1), 238, 716, angle=9, scale=0.86)
    c.paste(_phone(p, 2), 842, 716, angle=-9, scale=0.86)
    c.paste(_phone(p, 0), 540, 676, scale=1.16)
    sparkles(c, [(120, 380, 26), (960, 400, 32), (905, 1010, 18)], p["mint_deep"])
    return c.export()


def scene_rinse(p):
    """솔직한 단점: 거름망을 비우고 헹구는 장면 (옆에서 본 모습)."""
    c = Cv(bg=p["mint_light"])
    tiles(c, 0, 960, 180, (255, 255, 255, 150))
    c.rect(0, 960, W, 70, fill="#FFF3D6")
    c.rect(0, 1030, W, 14, fill=(22, 38, 74, 40))
    c.rect(0, 1044, W, H - 1044, fill=p["mint"])
    # 싱크볼 테두리
    c.rect(300, 944, 500, 26, r=13, fill=STEEL_DARK)
    c.rect(330, 958, 440, 14, r=7, fill=STEEL_DEEP)
    # 음식물 통
    c.rect(70, 780, 180, 180, r=26, fill=p["yellow"])
    c.rect(70, 780, 180, 44, r=20, fill=p["yellow_deep"])
    scraps(c, 160, 776, 62, 26, seed=21)
    scraps(c, 300, 690, 44, 7, seed=4)
    scraps(c, 372, 640, 30, 4, seed=9)
    # 수전
    c.line([(360, 950), (360, 520)], 50, "#AEBBC8")
    c.arc(445, 520, 110, 180, 360, 50, "#AEBBC8")
    c.line([(530, 520), (530, 566)], 50, "#AEBBC8")
    c.line([(346, 930), (346, 540)], 9, (255, 255, 255, 130))
    c.rect(322, 920, 76, 34, r=10, fill=STEEL_DARK)
    c.rect(502, 574, 56, 20, r=6, fill=STEEL_DARK)
    # 물줄기
    c.rect(510, 594, 40, 130, r=12, fill=(120, 196, 232, 215))
    c.rect(520, 600, 9, 116, r=4, fill=(255, 255, 255, 170))
    # 거름망 (기울여 헹굼)
    s = Cv(300, 220)
    s.poly([(52, 66), (248, 66), (214, 190), (86, 190)], "#F2F5F8")
    for i in range(1, 8):
        x = 52 + i * 24.5
        s.line([(x, 70), (86 + (x - 52) * 0.653, 186)], 3, STEEL_DARK)
    for j in range(1, 5):
        y = 66 + j * 25
        inset = (y - 66) * 0.274
        s.line([(54 + inset, y), (246 - inset, y)], 3, STEEL_DARK)
    s.rect(30, 44, 240, 30, r=15, fill=p["mint_deep"])
    c.paste(s, 540, 792, angle=14)
    # 물 튀김
    for x, y, r in [(450, 730, 9), (628, 700, 11), (672, 760, 7), (420, 800, 7),
                    (500, 900, 9), (590, 912, 8), (548, 930, 6)]:
        c.ellipse(x, y, r, r * 1.3, fill=(120, 196, 232, 220))
    # 손 (오른쪽에서 테두리를 잡음)
    c.line([(1130, 742), (950, 758)], 190, p["yellow"])
    c.line([(952, 758), (930, 760)], 204, p["yellow_deep"])
    c.line([(920, 762), (760, 780)], 128, SKIN_SHADE)
    c.line([(920, 762), (760, 780)], 118, SKIN)
    c.ellipse(712, 786, 84, 76, fill=SKIN_SHADE)
    c.ellipse(710, 784, 78, 70, fill=SKIN)
    finger(c, (700, 740), (628, 742), 40)
    finger(c, (694, 778), (622, 786), 40)
    finger(c, (694, 816), (628, 826), 38)
    finger(c, (716, 730), (650, 700), 42)
    return c.export()


def scene_schedule(p):
    """반응 확인: 콘텐츠 일정표와 성과 기록."""
    c = Cv(bg=p["yellow_light"])
    soft_blob(c, 150, 330, 300, p["mint_light"])
    soft_blob(c, 980, 1150, 260, WHITE, 170)
    # 일정표
    c.rect(96, 332, 640, 590, r=40, fill=(22, 38, 74, 40))
    c.rect(84, 312, 640, 590, r=40, fill=WHITE)
    c.rect(84, 312, 640, 124, r=40, fill=p["navy"])
    c.rect(84, 380, 640, 56, fill=p["navy"])
    for x in (224, 404, 584):
        c.rect(x - 15, 278, 30, 84, r=15, fill=p["mint_deep"])
    done = {(0, 0), (1, 0), (3, 0), (0, 1), (2, 1), (4, 1), (1, 2), (3, 2)}
    for r_ in range(4):
        for col in range(5):
            x = 116 + col * 118
            y = 466 + r_ * 104
            if (col, r_) == (2, 2):
                c.rect(x, y, 102, 88, r=18, fill=p["yellow"])
                c.star(x + 51, y + 44, 30, WHITE)
            elif (col, r_) in done:
                c.rect(x, y, 102, 88, r=18, fill=p["mint_light"])
                c.line([(x + 30, y + 46), (x + 46, y + 62), (x + 74, y + 28)], 11, p["mint_deep"])
            else:
                c.rect(x, y, 102, 88, r=18, fill="#EEF2F6")
    # 성과 기록
    c.rect(492, 696, 500, 380, r=36, fill=(22, 38, 74, 46))
    c.rect(480, 678, 500, 380, r=36, fill=WHITE)
    c.rect(480, 678, 500, 380, r=36, outline=rgba(p["mint_deep"], 255), width=6)
    base = 1002
    bars = [(540, 80, p["mint"]), (640, 130, p["mint"]), (740, 108, p["mint"]),
            (840, 226, p["yellow"])]
    for x, h_, col in bars:
        c.rect(x, base - h_, 72, h_, r=14, fill=col)
        c.rect(x, base - 20, 72, 20, fill=col)
    c.rect(520, base, 420, 8, r=4, fill=p["navy"])
    pts = [(576, base - 118), (676, base - 170), (776, base - 150), (876, base - 270)]
    c.line(pts, 9, p["navy"])
    for x, y in pts:
        c.circle(x, y, 15, fill=WHITE)
        c.circle(x, y, 15, outline=p["navy"], width=7)
    return c.export()


def scene_tidy(p):
    """마무리: 정리된 조리대와 깨끗한 싱크대 (정면)."""
    c = Cv(bg=p["mint_light"])
    tiles(c, 0, 900, 180, (255, 255, 255, 160))
    # 창
    c.rect(360, 250, 360, 330, r=28, fill=WHITE)
    c.rect(382, 272, 316, 286, r=16, fill="#CFEFF7")
    c.rect(532, 272, 16, 286, fill=WHITE)
    c.ellipse(620, 350, 60, 60, fill=rgba(p["yellow"], 235))
    # 조리대와 하부장
    c.rect(0, 900, W, 70, fill="#FFF3D6")
    c.rect(0, 970, W, 14, fill=(22, 38, 74, 44))
    c.rect(0, 984, W, H - 984, fill=p["mint"])
    for x in (360, 720):
        c.rect(x - 3, 984, 6, H - 984, fill=rgba(p["mint_deep"], 255))
    for x in (290, 430, 650, 790):
        c.rect(x - 9, 1560, 18, 110, r=9, fill=p["navy"])
    # 싱크볼 테두리와 수전
    c.rect(330, 884, 420, 30, r=15, fill=STEEL_DARK)
    c.rect(360, 900, 360, 14, r=7, fill=STEEL_DEEP)
    c.line([(540, 890), (540, 700)], 44, "#AEBBC8")
    c.arc(610, 700, 92, 180, 360, 44, "#AEBBC8")
    c.line([(680, 700), (680, 742)], 44, "#AEBBC8")
    c.line([(528, 876), (528, 716)], 8, (255, 255, 255, 140))
    c.rect(506, 866, 68, 30, r=10, fill=STEEL_DARK)
    c.rect(655, 748, 50, 18, r=6, fill=STEEL_DARK)
    c.line([(470, 880), (470, 846)], 22, STEEL_DARK)
    c.line([(446, 840), (494, 840)], 20, STEEL_DARK)
    # 식기 건조대
    for i, x in enumerate((120, 166, 212)):
        c.rect(x, 742 + i * 4, 26, 150 - i * 4, r=13, fill=WHITE)
        c.rect(x, 742 + i * 4, 26, 150 - i * 4, r=13, outline=STEEL, width=4)
    c.line([(84, 896), (290, 896)], 16, p["navy"])
    c.line([(84, 896), (84, 846)], 14, p["navy"])
    c.line([(290, 896), (290, 846)], 14, p["navy"])
    # 화분과 세제 통
    c.ellipse(900, 730, 46, 80, fill=p["mint_deep"])
    c.ellipse(852, 770, 34, 62, fill="#3FA387")
    c.ellipse(948, 776, 32, 58, fill="#6FCBB1")
    c.poly([(846, 800), (954, 800), (936, 900), (864, 900)], p["yellow"])
    c.rect(838, 790, 124, 26, r=10, fill=p["yellow_deep"])
    c.rect(764, 800, 54, 100, r=16, fill=p["navy"])
    c.rect(782, 766, 18, 40, r=5, fill=p["navy"])
    c.rect(782, 756, 42, 16, r=8, fill=p["navy"])
    sparkles(c, [(420, 760, 44), (360, 700, 20), (770, 660, 30), (250, 660, 24),
                 (640, 840, 18)], p["yellow"])
    sparkles(c, [(420, 760, 18)], WHITE)
    return c.export()


DRAWERS = {
    "contrast": scene_contrast,
    "strainer_hand": scene_strainer_hand,
    "phones": scene_phones,
    "rinse": scene_rinse,
    "schedule": scene_schedule,
    "tidy": scene_tidy,
}
