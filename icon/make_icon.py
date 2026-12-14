"""Draw the ArcadeFlight artificial horizon in Ice. Run with Python and Pillow."""
import math
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
NIGHT, EDGE, WHITE, ICE = "#0E111E", "#404A68", "#F0F3FA", "#68E8F7"
SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)


def draw():
    image = Image.new("RGBA", (2048, 2048))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((40, 40, 2008, 2008), 420, EDGE)
    pen.rounded_rectangle((68, 68, 1980, 1980), 396, NIGHT)

    def disc(x, y, radius, color):
        pen.ellipse((x - radius, y - radius, x + radius, y + radius), color)

    def stroke(points, width, color):
        pen.line(points, color, width, joint="curve")
        for x, y in points:
            disc(x, y, width // 2, color)

    # Bank the sky and pitch marks while the aircraft reference stays level.
    angle = math.radians(-18)
    c, s = math.cos(angle), math.sin(angle)

    def bank(x, y):
        return round(1024 + c * x - s * y), round(1024 + s * x + c * y)

    disc(1024, 1024, 766, ICE)
    disc(1024, 1024, 636, NIGHT)
    pen.pieslice((454, 454, 1594, 1594), 162, 342, ICE)
    for y, half_width in [(0, 592), (-315, 108), (-179, 185)]:
        stroke([bank(-half_width, y), bank(half_width, y)], 52, NIGHT)

    wings = [(198, 1024), (812, 1024), (1024, 1219), (1236, 1024), (1850, 1024)]
    stroke(wings, 219, NIGHT)
    stroke(wings, 113, WHITE)
    disc(1024, 1014, 105, NIGHT)
    disc(1024, 1014, 56, WHITE)
    return image.resize((1024, 1024), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    icon = draw()
    icon.save(HERE / "ArcadeFlight-icon.png")
    icon.save(HERE / "ArcadeFlight.ico", sizes=[(n, n) for n in SIZES])
