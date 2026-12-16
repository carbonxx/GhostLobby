"""Draws the GhostLobby logo (assets/icon.png and assets/icon.ico). Needs Pillow."""
import os
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
S = 1024  # drawn large, then scaled down for smooth edges
BLUE, WHITE, EYE = (0, 103, 192, 255), (255, 255, 255, 255), (0, 58, 110, 255)
LIGHT = (76, 194, 255, 255)


def draw() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, S - 1, S - 1), radius=220, fill=BLUE)

    # Ghost body: round head, straight sides, three round bumps hanging at the bottom.
    left, right, top, base = 282, 742, 110, 730
    w = right - left
    d.ellipse((left, top, right, top + w), fill=WHITE)
    d.rectangle((left, top + w // 2, right, base), fill=WHITE)
    bump = w / 3
    for i in range(3):
        x0 = left + i * bump
        d.ellipse((x0, base - bump / 2, x0 + bump, base + bump / 2), fill=WHITE)

    # Eyes.
    for cx in (430, 594):
        d.ellipse((cx - 44, 290, cx + 44, 400), fill=EYE)

    # Controller held in front of the body.
    pad = EYE
    d.rounded_rectangle((300, 500, 724, 660), radius=80, fill=pad)
    d.ellipse((236, 520, 420, 760), fill=pad)   # left grip
    d.ellipse((604, 520, 788, 760), fill=pad)   # right grip
    # D-pad.
    cx, cy, arm, t = 372, 588, 54, 20
    d.rectangle((cx - arm, cy - t, cx + arm, cy + t), fill=WHITE)
    d.rectangle((cx - t, cy - arm, cx + t, cy + arm), fill=WHITE)
    # Buttons.
    for bx, by in ((640, 556), (692, 608), (588, 608), (640, 660)):
        d.ellipse((bx - 26, by - 26, bx + 26, by + 26), fill=LIGHT)
    # Hands holding the grips.
    for hx in (262, 762):
        d.ellipse((hx - 62, 560, hx + 62, 684), fill=WHITE)
    return img


def draw_small() -> Image.Image:
    """Same ghost for small sizes: bigger, with a plain light controller, so it stays readable."""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, S - 1, S - 1), radius=220, fill=BLUE)
    left, right, top, base = 212, 812, 90, 820
    w = right - left
    d.ellipse((left, top, right, top + w), fill=WHITE)
    d.rectangle((left, top + w // 2, right, base), fill=WHITE)
    bump = w / 3
    for i in range(3):
        d.ellipse((left + i * bump, base - bump / 2, left + (i + 1) * bump, base + bump / 2), fill=WHITE)
    for cx in (400, 624):
        d.ellipse((cx - 62, 270, cx + 62, 430), fill=EYE)
    d.rounded_rectangle((300, 560, 724, 720), radius=80, fill=LIGHT)
    d.ellipse((280, 570, 440, 790), fill=LIGHT)
    d.ellipse((584, 570, 744, 790), fill=LIGHT)
    return img


if __name__ == "__main__":
    big, small = draw(), draw_small()
    big.resize((256, 256), Image.LANCZOS).save(os.path.join(HERE, "icon.png"))
    frames = [(small if n <= 64 else big).resize((n, n), Image.LANCZOS) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)]
    frames[-1].save(os.path.join(HERE, "icon.ico"), sizes=[f.size for f in frames], append_images=frames[:-1])
    for size in (32, 40, 48, 64):  # logo in the window, one for each display scale
        small.resize((size, size), Image.LANCZOS).save(os.path.join(HERE, f"logo-{size}.png"))
    print("ok")
