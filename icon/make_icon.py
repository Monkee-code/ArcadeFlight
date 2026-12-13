"""Draws the ArcadeFlight icon: a white jet climbing over an orange horizon on a night card.

    python icon/make_icon.py      (needs pygame-ce)
"""
import os
import struct
from pathlib import Path

os.environ["SDL_VIDEODRIVER"] = "dummy"
import pygame  # noqa: E402

HERE = Path(__file__).resolve().parent
N = 1024


def draw() -> pygame.Surface:
    pygame.init()
    s = pygame.Surface((N, N), pygame.SRCALPHA)
    for y in range(N):
        t = y / N
        pygame.draw.line(s, (int(20 + 22 * t), int(26 + 26 * t), int(54 + 50 * t)), (0, y), (N, y))
    pygame.draw.circle(s, (255, 140, 50), (N // 2, 900), 330)
    for k in range(5):  # the sun's slats
        pygame.draw.rect(s, (30, 38, 78), (0, 690 + k * 52, N, 10 + k * 5))
    pygame.draw.rect(s, (10, 13, 26), (0, 900, N, 124))
    for k in range(-6, 7):  # the ground running to the horizon
        pygame.draw.line(s, (255, 90, 40), (N // 2 + k * 60, 900), (N // 2 + k * 260, N), 5)
    half = [(0, -410), (34, -330), (48, -170), (78, -60), (330, 150), (330, 215), (92, 150), (74, 265), (170, 340),
            (170, 392), (40, 356), (0, 376)]
    jet = [(N // 2 + x, 470 + y) for x, y in half] + [(N // 2 - x, 470 + y) for x, y in reversed(half)]
    shadow = [(x + (14 if x > N // 2 else -14 if x < N // 2 else 0), y + 14) for x, y in jet]
    pygame.draw.polygon(s, (10, 13, 26), shadow)
    pygame.draw.polygon(s, (240, 243, 250), jet)
    pygame.draw.polygon(s, (186, 194, 212), [(N // 2 + x, 470 + y) for x, y in half])
    pygame.draw.ellipse(s, (52, 120, 210), (N // 2 - 24, 190, 48, 130))
    for dx in (-30, 30):
        pygame.draw.polygon(s, (255, 170, 60), [(N // 2 + dx - 22, 846), (N // 2 + dx + 22, 846), (N // 2 + dx, 930)])
    mask = pygame.Surface((N, N), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=190)
    s.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return s


def main():
    big = draw()
    pygame.image.save(big, str(HERE / "ArcadeFlight-icon.png"))
    pngs = []
    for n in (16, 24, 32, 48, 64, 128, 256):
        p = HERE / f"_{n}.png"
        pygame.image.save(pygame.transform.smoothscale(big, (n, n)), str(p))
        pngs.append((n, p.read_bytes()))
        p.unlink()
    out, at = struct.pack("<HHH", 0, 1, len(pngs)), 6 + 16 * len(pngs)
    for n, data in pngs:
        out += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), at)
        at += len(data)
    (HERE / "ArcadeFlight.ico").write_bytes(out + b"".join(d for _, d in pngs))


if __name__ == "__main__":
    main()
