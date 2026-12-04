"""place_words: puts the poster's headline and the line under it on the picture, in the sky above the product.

The picture stays clean: the image model never draws words. This code writes them on a copy afterwards, so a
translated poster reuses the same picture and only the words change.

Each line gets a box. The box is sized for the conversation's first poster's words, the English ones, as a designer
would size it: as wide as the English words plus a little room, and as many lines as they needed at the brand's size. A translation goes
in the same box. A line that needs more lines than its box spills, and the report says so. Everyone can see a spill,
with no need to read the language.

The report, per box: does the line fit, the lines it needs and the lines its box has, the size used (as a share of the
brand's size), any letter the font cannot draw, where the words went (top or bottom), and whether they cover something
the viewer must see. The words go in the sky at the top. When a vision model says the top quarter is busy and the
bottom quarter clear, they go to the bottom instead. With a floor below 1, the code shrinks a line that spills, step by
step, but never below the floor, so the words stay easy to read. The floor is settings.fit_floor, 1.0 by default: no
shrink.

Plain code, no model: free, and the same every time.
"""

from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageStat

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
LATIN = FONTS / "NotoSans-Bold.ttf"
DEVANAGARI = FONTS / "NotoSansDevanagari-Bold.ttf"

# The brand's size and the boxes, as shares of the picture, so every picture size looks the same.
BOX_WIDTH = 0.84  # the widest a box can be, as a share of the picture's width, centred
SLACK = 0.10  # a box is as wide as the English words, plus this share: the room a designer leaves
TOP = 0.05  # the headline box starts this far down from the top: the sky above the product
SIZES = {"headline": 0.068, "subheadline": 0.036}  # font size, as a share of the picture's width
GAP = 0.25  # space between the two boxes, as a share of the headline size
LINE = 1.25  # line height, as a multiple of the font size
SHRINK_STEP = 0.05


@dataclass
class Box:
    box: str  # "headline" or "subheadline"
    fits: bool
    lines_needed: int
    lines_in_box: int
    size: float  # the size used, as a share of the brand's size: 1.0 is full size
    missing_letters: list[str]


def is_devanagari(ch: str) -> bool:
    return "ऀ" <= ch <= "ॿ" or "꣠" <= ch <= "ꣿ" or "᳐" <= ch <= "᳿"


@lru_cache(maxsize=64)
def font(path: Path, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), px)


def runs(text: str) -> list[tuple[str, Path]]:
    """Splits text into pieces of one script each, so a Hindi line with "Tidal" in it draws both. A space joins the
    piece it sits in."""
    out: list[tuple[str, Path]] = []
    for ch in text:
        path = DEVANAGARI if is_devanagari(ch) else (out[-1][1] if ch == " " and out else LATIN)
        if out and out[-1][1] == path:
            out[-1] = (out[-1][0] + ch, path)
        else:
            out.append((ch, path))
    return out


def width(text: str, px: int) -> float:
    return sum(font(path, px).getlength(piece) for piece, path in runs(text))


def missing(text: str) -> list[str]:
    """Letters the font draws as an empty box. A missing letter shows as a box on the poster."""
    out = []
    for ch in dict.fromkeys(text):
        if ch.isspace():
            continue
        f = font(DEVANAGARI if is_devanagari(ch) else LATIN, 40)
        if bytes(f.getmask(ch)) == bytes(f.getmask("\U000e0001")):
            out.append(ch)
    return out


def wrap(text: str, px: int, room: float) -> list[str]:
    """Breaks the line at spaces, as many words per line as the box's width holds."""
    lines: list[str] = []
    for word in text.split():
        if lines and width(f"{lines[-1]} {word}", px) <= room:
            lines[-1] = f"{lines[-1]} {word}"
        else:
            lines.append(word)
    return lines or [""]


def plan(words: dict, boxes_from: dict, picture_size: tuple[int, int], floor: float = 1.0) -> list[tuple[Box, list[str], int]]:
    """Where each line goes and whether it fits. words: the poster's headline and subheadline. boxes_from: the words
    the boxes are sized for. Returns, per box, the report, the wrapped lines and the font size in pixels."""
    w, _ = picture_size
    widest = w * BOX_WIDTH
    out = []
    for name, share in SIZES.items():
        full = max(8, round(w * share))
        english = wrap(boxes_from.get(name, "") or words.get(name, ""), full, widest)
        in_box = len(english)
        room = min(widest, max(width(line, full) for line in english) * (1 + SLACK))
        text = words.get(name, "") or ""
        size = 1.0
        while True:
            px = max(8, round(full * size))
            lines = wrap(text, px, room)
            fits = len(lines) <= in_box and all(width(line, px) <= room for line in lines)
            if fits or size - SHRINK_STEP < floor - 1e-9:
                break
            size = round(size - SHRINK_STEP, 2)
        out.append((Box(name, fits, len(lines), in_box, size, missing(text)), lines, px, room))
    return out


def ink_for(picture: Image.Image, area: tuple[int, int, int, int]) -> tuple[str, str, tuple[int, int, int]]:
    """White words on a dark or busy sky, dark words on a calm light one. Returns the words' colour, their shadow, and
    the colour of the soft band behind them."""
    stat = ImageStat.Stat(picture.crop(area).convert("L"))
    calm_and_light = stat.mean[0] > 150 and stat.stddev[0] < 45
    return ("#1b1b1b", "#ffffffaa", (255, 255, 255)) if calm_and_light else ("#ffffff", "#000000aa", (0, 0, 0))


def band(size: tuple[int, int], start: float, end: float, at_top: bool, colour: tuple[int, int, int], strength: int = 140) -> Image.Image:
    """A soft band behind the words, so they read on any picture: even over the words, fading out on the side that
    faces the middle of the picture."""
    w, h = size
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    fade = h * 0.08
    for y in range(h):
        if start <= y <= end:
            share = 1.0
        elif at_top and end < y < end + fade:
            share = 1 - (y - end) / fade
        elif not at_top and start - fade < y < start:
            share = 1 - (start - y) / fade
        elif (at_top and y < start) or (not at_top and y > end):
            share = 1.0
        else:
            continue
        draw.line([(0, y), (w, y)], fill=(*colour, round(strength * share**1.5)))
    return layer


def areas(placed, w: int, h: int, at_top: bool) -> list[tuple[float, float, float, float]]:
    """Each box's lines as drawn, at the top of the picture or at the bottom. The boxes keep their English size, so a
    spill runs into the space below, as it would."""
    tops, y = [], 0.0
    for box, *_ in placed:
        tops.append(y)
        y += round(w * SIZES[box.box]) * LINE * box.lines_in_box + w * SIZES["headline"] * GAP
    drawn = [max([width(line, px) for line in lines] + [1]) for _, lines, px, _ in placed]
    ends = [top + px * LINE * len(lines) for top, (_, lines, px, _) in zip(tops, placed)]
    shift = h * TOP if at_top else h * (1 - TOP) - max(ends)
    return [((w - d) / 2, top + shift, (w + d) / 2, end + shift) for d, top, end in zip(drawn, tops, ends)]


def draw_line(draw: ImageDraw.ImageDraw, x: float, y: float, text: str, px: int, fill: str, shadow: str):
    for dx, colour in ((max(1, px // 24), shadow), (0, fill)):
        cx = x + dx
        for piece, path in runs(text):
            draw.text((cx, y + dx), piece, font=font(path, px), fill=colour)
            cx += font(path, px).getlength(piece)


def place_words(picture: Path, words: dict, boxes_from: dict, out: Path, floor: float = 1.0, space: dict | None = None) -> list[dict]:
    """Writes the headline and the line under it on a copy of the picture, saved at out. Returns the report per box.

    space: is the top quarter of the picture clear for the words, and the bottom quarter: {"top": bool, "bottom": bool},
    if known. The words go to the top. When the top is busy and the bottom clear, they go to the bottom. When both are
    busy, they stay at the top, and the report says they cover something."""
    image = Image.open(picture).convert("RGBA")
    w, h = image.size
    placed = plan(words, boxes_from, image.size, floor)
    at_top = not space or space["top"] or not space["bottom"]
    boxes = areas(placed, w, h, at_top)
    start, end = min(a[1] for a in boxes), max(a[3] for a in boxes)
    fill, shadow, colour = ink_for(image, (round(w * (1 - BOX_WIDTH) / 2), round(start), round(w * (1 + BOX_WIDTH) / 2), round(end)))
    image = Image.alpha_composite(image, band(image.size, start, end, at_top, colour))
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    report = []
    for area, (box, lines, px, _) in zip(boxes, placed):
        for i, line in enumerate(lines):
            draw_line(draw, (w - width(line, px)) / 2, area[1] + i * px * LINE, line, px, fill, shadow)
        report.append({**asdict(box), "place": "top" if at_top else "bottom", "covers_something": None if not space else not space["top" if at_top else "bottom"]})
    Image.alpha_composite(image, layer).convert("RGB").save(out)
    return report


def fit_report(words: dict, boxes_from: dict, picture_size: tuple[int, int] = (1024, 1536), floor: float = 1.0) -> list[dict]:
    """The same report with no picture: the fit does not depend on the picture, only on its size."""
    return [asdict(box) for box, *_ in plan(words, boxes_from, picture_size, floor)]


def make_check_fit(pictures, settings):
    """check_fit: the agent asks, before it answers, whether a headline and a line under it would fit the boxes on
    this conversation's poster. The same code place_words runs after the answer, so the agent can try a shorter line
    first. Plain code, no model."""

    def check_fit(headline: str = "", subheadline: str = "") -> dict:
        """Check whether a headline and the line under it fit the boxes on this conversation's poster picture, the
        boxes the first poster's words were sized for. Returns ok, and per box: fits, the lines it needs and the
        lines the box has. Call it before you answer with a translated poster."""
        poster = pictures.last_poster() if pictures is not None else None
        if poster is None:
            return {"ok": True, "boxes": [], "note": "no poster in this conversation yet: the boxes will be sized for these words"}
        boxes_from = poster.get("box_words") or {}
        if not boxes_from:
            return {"ok": True, "boxes": [], "note": "this poster has no boxes yet: the boxes will be sized for these words"}
        with Image.open(poster["file"]) as image:
            size = image.size
        report = fit_report({"headline": headline, "subheadline": subheadline}, boxes_from, size, settings.fit_floor)
        boxes = [{"box": b["box"], "fits": b["fits"], "lines_needed": b["lines_needed"], "lines_in_box": b["lines_in_box"]} for b in report]
        return {"ok": all(b["fits"] for b in boxes), "boxes": boxes}

    return check_fit
