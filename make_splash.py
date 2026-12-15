"""Draw the start-up picture for the packed app (splash.png).

The one-file exe unpacks itself before Python starts. The splash picture shows
during that wait, so a double-click gives a sign of life at once.
Run from .venv:  .venv\\Scripts\\python.exe make_splash.py
"""

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 560, 260
GROUND = "#0a0e1a"
SURFACE = "#11172a"
AMBER = "#ffa02f"
TEXT = "#e8ecf4"
MUTED = "#5e6680"
GREEN = "#00b96b"
RED = "#f23645"

bold = ImageFont.truetype("C:/Windows/Fonts/consolab.ttf", 18)
regular = ImageFont.truetype("C:/Windows/Fonts/consola.ttf", 14)
small = ImageFont.truetype("C:/Windows/Fonts/consolab.ttf", 11)

image = Image.new("RGB", (WIDTH, HEIGHT), GROUND)
draw = ImageDraw.Draw(image)

# Top bar with the app name.
draw.rectangle([0, 0, WIDTH, 36], fill=SURFACE)
draw.rectangle([0, 0, 5, 36], fill=AMBER)
draw.text((18, 9), "INVESTING TERMINAL", font=bold, fill=AMBER)

# Amber ticker tape.
draw.rectangle([0, 36, WIDTH, 58], fill=AMBER)
draw.text((12, 41), "SPY 705.37", font=small, fill=GROUND)
draw.text((110, 41), "AAPL 338.45", font=small, fill=GROUND)
draw.text((218, 41), "MSFT 439.75", font=small, fill=GROUND)
draw.text((344, 41), "NVDA 127.42", font=small, fill=GROUND)
draw.text((448, 41), "TSLA 349.17", font=small, fill=GROUND)

# Message in the middle.
draw.text((18, 96), "Starting...", font=bold, fill=TEXT)
draw.text(
    (18, 132),
    "The window opens in a few seconds.",
    font=regular,
    fill=MUTED,
)
draw.text(
    (18, 158),
    "Data: Yahoo Finance. Free data can be about 15 minutes behind.",
    font=regular,
    fill=MUTED,
)

# Bottom command line, the same look as the app.
draw.rectangle([0, HEIGHT - 34, WIDTH, HEIGHT], fill=SURFACE)
draw.text((12, HEIGHT - 24), "TICKER", font=small, fill=AMBER)
draw.text((76, HEIGHT - 24), "<GO>", font=small, fill=TEXT)
draw.text((WIDTH - 150, HEIGHT - 24), "PROGRESS BUILD", font=small, fill=RED)

image.save("splash.png")
print("splash.png written: %dx%d" % image.size)
