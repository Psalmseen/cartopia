"""Pictures for sharing a product on WhatsApp Status, Instagram and the like, and the small
preview shown under a pasted link. Drawn with Pillow from the product's own photo."""

import hashlib
import io
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import segno
from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.core.storage import public_storage

VERSION = 1  # bump when the design changes, so cached pictures are drawn again

# name -> (width, height)
FORMATS = {"story": (1080, 1920), "square": (1080, 1080), "link": (1200, 630)}
# Link previews load slowly on weak connections and WhatsApp skips large ones (600 KB at most).
LINK_MAX_BYTES = 250 * 1024

GREEN = (13, 110, 79)
INK = (24, 28, 26)
MUTED = (96, 104, 100)
PAPER = (247, 245, 240)


@dataclass(frozen=True)
class ShareInfo:
    product_id: str
    title: str
    price_min: int  # kobo
    price_max: int
    store_name: str
    place: str
    availability: str  # e.g. "In stock" or "Pre-order · ready in about 5 days"
    short_code: str
    link: str  # the full address, for the QR code
    photo_key: str | None


@lru_cache(maxsize=32)
def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=size)


def _printable(text: str) -> str:
    """Pillow's built-in font draws Latin letters only: drop emoji and other scripts rather than
    show empty boxes. The naira sign is drawn by hand (`_naira`)."""
    kept = "".join(
        c
        for c in text.replace("₦", "N")
        if ord(c) < 0x250 or c in "\u2013\u2014\u2018\u2019\u201c\u201d\u2022\u00b7\u2026"
    )
    return " ".join(kept.split())


def _bold(draw: ImageDraw.ImageDraw, xy, text, size: int, fill) -> float:
    font = _font(size)
    draw.text(xy, text, font=font, fill=fill, stroke_width=max(1, size // 38), stroke_fill=fill)
    return font.getlength(text)


def _naira(draw: ImageDraw.ImageDraw, x: float, y: float, amount: str, size: int, fill) -> float:
    """₦ isn't in the built-in font, so draw N and its two bars. Returns where the text ends."""
    font = _font(size)
    left, top, right, bottom = font.getbbox("N")
    stroke = max(1, size // 38)
    draw.text((x, y), "N", font=font, fill=fill, stroke_width=stroke, stroke_fill=fill)
    bar = max(3, round(size * 0.07))
    for share in (0.36, 0.64):
        at = y + top + (bottom - top) * share
        draw.rectangle([x + left - bar, at - bar / 2, x + right + bar, at + bar / 2], fill=fill)
    after = x + font.getlength("N") + bar * 2
    draw.text((after, y), amount, font=font, fill=fill, stroke_width=stroke, stroke_fill=fill)
    return after + font.getlength(amount)


def _price(draw, x, y, info: ShareInfo, size: int, fill) -> None:
    amounts = f"{info.price_min // 100:,}"
    if info.price_max != info.price_min:
        small = _font(size // 3)
        baseline = y + _font(size).getmetrics()[0]  # the big figures' baseline
        draw.text((x, baseline), "from", font=small, fill=fill, anchor="ls")
        x += small.getlength("from") + size // 7
    _naira(draw, x, y, amounts, size, fill)


def _lines(text: str, size: int, width: int, most: int) -> list[str]:
    """Wraps by drawn width, ending a long title with …"""
    font = _font(size)
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if font.getlength(trial) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    lines.append(line)
    if len(lines) > most:
        lines = lines[:most]
        while lines[-1] and font.getlength(lines[-1] + "…") > width:
            lines[-1] = lines[-1][:-1].rstrip()
        lines[-1] += "…"
    return [line for line in lines if line]


def _cover(photo: Image.Image, size: tuple[int, int]) -> Image.Image:
    return ImageOps.fit(photo.convert("RGB"), size, Image.Resampling.LANCZOS, centering=(0.5, 0.4))


def _stand_in(size: tuple[int, int], title: str) -> Image.Image:
    """For a product with no photo: the brand colour with its first letter."""
    img = Image.new("RGB", size, GREEN)
    letter = next((c for c in title if c.isalnum()), "C").upper()
    ImageDraw.Draw(img).text(
        (size[0] / 2, size[1] / 2),
        letter,
        font=_font(size[1] // 2),
        fill=(255, 255, 255),
        anchor="mm",
    )
    return img


def _qr(link: str, size: int) -> Image.Image:
    code = segno.make(link, error="m", micro=False)
    modules = code.matrix
    border = 2
    count = len(modules) + border * 2
    step = max(1, size // count)
    side = step * count
    img = Image.new("RGB", (side, side), "white")
    draw = ImageDraw.Draw(img)
    for y, row in enumerate(modules):
        for x, dark in enumerate(row):
            if dark:
                at = ((x + border) * step, (y + border) * step)
                draw.rectangle([at, (at[0] + step - 1, at[1] + step - 1)], fill=(0, 0, 0))
    return img


def _pill(img: Image.Image, text: str, at: tuple[int, int], size: int) -> None:
    font = _font(size)
    pad = size // 2
    width = int(font.getlength(text)) + pad * 2
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(
        [at, (at[0] + width, at[1] + size + pad)], radius=(size + pad) // 2, fill=(0, 0, 0, 150)
    )
    img.alpha_composite(layer)
    ImageDraw.Draw(img).text((at[0] + pad, at[1] + pad / 2), text, font=font, fill="white")


def _link_text(info: ShareInfo, width: int, size: int) -> tuple[str, int]:
    text = info.link.split("://", 1)[-1]
    while _font(size).getlength(text) > width and size > 20:
        size -= 2
    return text, size


def _panel(img: Image.Image, info: ShareInfo, top: int, *, scale: float, qr: int) -> None:
    """Title, price, store and how to buy, on the white area at the bottom."""
    w, h = img.size
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, top, w, h], fill="white")
    left, y = 60, top + int(44 * scale)
    for line in _lines(_printable(info.title), int(62 * scale), w - 120, 2):
        _bold(draw, (left, y), line, int(62 * scale), INK)
        y += int(76 * scale)
    y += int(14 * scale)
    _price(draw, left, y, info, int(100 * scale), GREEN)
    y += int(130 * scale)
    subtitle = _printable(f"{info.store_name} · {info.place}")
    draw.text((left, y), subtitle, font=_font(int(38 * scale)), fill=MUTED)
    draw.text(
        (left, y + int(50 * scale)), info.availability, font=_font(int(34 * scale)), fill=MUTED
    )
    # How to buy, with a QR code to scan from another screen.
    code = _qr(info.link, qr)
    img.paste(code, (w - 60 - code.width, h - 50 - code.height))
    text_width = w - 120 - code.width - 30
    text, size = _link_text(info, text_width, int(46 * scale))
    base = h - 50 - code.height
    draw.text(
        (left, base + code.height - int(150 * scale)),
        "Buy it here",
        font=_font(int(34 * scale)),
        fill=MUTED,
    )
    _bold(draw, (left, base + code.height - int(100 * scale)), text, size, GREEN)


def render(fmt: str, info: ShareInfo, photo: Image.Image | None) -> bytes:
    size = FORMATS[fmt]
    w, h = size
    if fmt == "link":
        img = _cover(photo, size) if photo else _stand_in(size, info.title)
        img = img.convert("RGBA")
        band = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(band).rectangle([0, h - 230, w, h], fill=(0, 0, 0, 165))
        img.alpha_composite(band)
        draw = ImageDraw.Draw(img)
        title = _lines(_printable(info.title), 46, w - 96, 1)
        _bold(draw, (48, h - 212), title[0] if title else "", 46, "white")
        _price(draw, 48, h - 150, info, 92, (255, 255, 255))
        _pill(img, _printable(info.store_name)[:40], (36, 30), 30)
        return _jpeg(img.convert("RGB"), LINK_MAX_BYTES)
    top = 1240 if fmt == "story" else 600
    img = Image.new("RGBA", size, "white")
    cover = _cover(photo, (w, top)) if photo else _stand_in((w, top), info.title)
    img.paste(cover, (0, 0))
    _panel(img, info, top, scale=1.0 if fmt == "story" else 0.7, qr=250 if fmt == "story" else 170)
    _pill(img, _printable(info.store_name)[:40], (40, 40), 34)
    return _jpeg(img.convert("RGB"))


def _jpeg(img: Image.Image, limit: int | None = None) -> bytes:
    quality = 86
    while True:
        out = io.BytesIO()
        img.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
        if limit is None or out.tell() <= limit or quality <= 55:
            return out.getvalue()
        quality -= 6


def cache_key(fmt: str, info: ShareInfo) -> str:
    """Changes whenever anything shown on the picture does, so it is drawn again only then."""
    digest = hashlib.sha1(repr((VERSION, fmt, info)).encode(), usedforsecurity=False).hexdigest()[
        :16
    ]
    return f"shares/{info.product_id}/{fmt}-{digest}.jpg"


def share_image(fmt: str, info: ShareInfo) -> Path:
    """The picture's file, drawn and kept the first time it's asked for."""
    key = cache_key(fmt, info)
    path = public_storage.path_for(key)
    if path.is_file():
        return path
    photo = None
    if info.photo_key:
        source = public_storage.path_for(info.photo_key)
        if source.is_file():
            with Image.open(source) as opened:
                photo = ImageOps.exif_transpose(opened).copy()
    public_storage.save(
        f"shares/{info.product_id}",
        render(fmt, info, photo),
        "jpg",
        name=key.rsplit("/", 1)[1][:-4],
    )
    return public_storage.path_for(key)
