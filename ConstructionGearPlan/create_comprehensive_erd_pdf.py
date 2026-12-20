#!/usr/bin/env python3
"""Create a printable ERD PDF from ConstructionGearPlan_erd.html assets.

The HTML uses Mermaid for five relationship diagrams. The already-rendered PNG
files in docs/image/ are those diagrams. This script embeds each PNG without
resampling and parses every HTML entity section into an unabridged table page.
It only uses the Python standard library so the PDF can be regenerated in a
minimal environment.
"""
from __future__ import annotations

import html
import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "docs"
HTML = DOCS / "ConstructionGearPlan_erd.html"
OUTPUT = DOCS / "ConstructionGearPlan_erd.pdf"

A4_LANDSCAPE = (842, 595)
A4_PORTRAIT = (595, 842)


@dataclass
class Table:
    name: str
    columns: list[tuple[str, str]]
    constraints: list[str]


@dataclass
class PNG:
    width: int
    height: int
    rgb: bytes


def read_png(path: Path) -> PNG:
    """Read an 8-bit, non-interlaced RGBA/RGB PNG into unfiltered RGB bytes."""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a PNG file: {path}")

    pos, idat, header = 8, bytearray(), None
    while pos < len(data):
        size = struct.unpack(">I", data[pos : pos + 4])[0]
        kind = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + size]
        pos += size + 12
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"IDAT":
            idat.extend(chunk)
        elif kind == b"IEND":
            break

    if header is None:
        raise ValueError(f"PNG has no IHDR chunk: {path}")
    width, height, bit_depth, color_type, compression, filter_method, interlace = header
    if (bit_depth, color_type, compression, filter_method, interlace) not in {
        (8, 6, 0, 0, 0),  # RGBA
        (8, 2, 0, 0, 0),  # RGB
    }:
        raise ValueError(f"Unsupported PNG layout in {path}: {header}")

    raw = zlib.decompress(bytes(idat))
    channels = 4 if color_type == 6 else 3
    stride = width * channels
    rows: list[bytes] = []
    previous = bytearray(stride)
    pos = 0

    # PNG images shipped with this project use filter type 0. Supporting the
    # other standard filters makes regeneration safe if an image is re-exported.
    for _ in range(height):
        filter_type = raw[pos]
        encoded = bytearray(raw[pos + 1 : pos + 1 + stride])
        pos += stride + 1
        decoded = bytearray(stride)
        for i, value in enumerate(encoded):
            left = decoded[i - channels] if i >= channels else 0
            up = previous[i]
            upper_left = previous[i - channels] if i >= channels else 0
            if filter_type == 0:
                decoded[i] = value
            elif filter_type == 1:
                decoded[i] = (value + left) & 0xFF
            elif filter_type == 2:
                decoded[i] = (value + up) & 0xFF
            elif filter_type == 3:
                decoded[i] = (value + ((left + up) // 2)) & 0xFF
            elif filter_type == 4:
                p = left + up - upper_left
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - upper_left)
                predictor = left if pa <= pb and pa <= pc else (up if pb <= pc else upper_left)
                decoded[i] = (value + predictor) & 0xFF
            else:
                raise ValueError(f"Unsupported PNG filter {filter_type} in {path}")
        previous = decoded
        if channels == 3:
            rows.append(bytes(decoded))
        else:
            # Diagram PNGs are opaque. Flattening any future transparent pixel
            # over white preserves legibility in a PDF without a soft mask.
            rgb = bytearray()
            for i in range(0, stride, 4):
                red, green, blue, alpha = decoded[i : i + 4]
                rgb.extend(
                    ((red * alpha + 255 * (255 - alpha)) // 255,
                     (green * alpha + 255 * (255 - alpha)) // 255,
                     (blue * alpha + 255 * (255 - alpha)) // 255)
                )
            rows.append(bytes(rgb))
    return PNG(width, height, b"".join(rows))


def parse_tables(path: Path) -> list[Table]:
    """Extract every entity's full columns and constraints from the ERD HTML."""
    source = path.read_text(encoding="utf-8")
    sections = re.findall(
        r'<section class="entity"[^>]*>\s*<h3><code>([^<]+)</code></h3>(.*?)</section>',
        source,
        flags=re.DOTALL,
    )
    tables: list[Table] = []
    for name, section in sections:
        columns = [
            (html.unescape(column), html.unescape(definition))
            for column, definition in re.findall(
                r'<tr><td><code>([^<]+)</code></td><td><code>([^<]+)</code></td></tr>',
                section,
            )
        ]
        constraints = [
            html.unescape(value)
            for value in re.findall(r'<li><code>([^<]+)</code></li>', section)
        ]
        if not columns:
            raise ValueError(f"Could not extract columns for table {name}")
        tables.append(Table(name, columns, constraints))
    if len(tables) != 25:
        raise ValueError(f"Expected 25 tables in {path.name}, found {len(tables)}")
    return tables


def escape_pdf(text: str) -> str:
    """Escape an ASCII PDF literal string. DDL is ASCII by design."""
    return text.encode("ascii", "replace").decode("ascii").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def wrap(text: str, width: int) -> list[str]:
    """Wrap SQL at spaces when possible, retaining every character."""
    if len(text) <= width:
        return [text]
    result: list[str] = []
    remaining = text
    while len(remaining) > width:
        cut = remaining.rfind(" ", 0, width + 1)
        if cut <= 0:
            cut = width
        result.append(remaining[:cut])
        remaining = remaining[cut:].lstrip()
    result.append(remaining)
    return result


def text(x: float, y: float, value: str, size: float = 8, font: str = "F1") -> str:
    return f"BT /{font} {size} Tf {x:.2f} {y:.2f} Td ({escape_pdf(value)}) Tj ET\n"


def line(x1: float, y1: float, x2: float, y2: float, width: float = 0.5) -> str:
    return f"{width:.2f} w {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S\n"


def rectangle(x: float, y: float, width: float, height: float, fill_gray: float | None = None) -> str:
    if fill_gray is None:
        return f"{x:.2f} {y:.2f} {width:.2f} {height:.2f} re S\n"
    return f"q {fill_gray:.2f} g {x:.2f} {y:.2f} {width:.2f} {height:.2f} re f Q\n"


def diagram_content(index: int, image: PNG) -> tuple[tuple[int, int], str]:
    page_width, page_height = A4_LANDSCAPE
    margin, label_height = 28, 30
    available_width = page_width - margin * 2
    available_height = page_height - margin * 2 - label_height
    scale = min(available_width / image.width, available_height / image.height)
    width, height = image.width * scale, image.height * scale
    x = (page_width - width) / 2
    y = margin
    stream = (
        text(margin, page_height - 20, f"Construction GearPlan ERD - Relationship diagram {index} of 5", 11, "F2")
        + f"q {width:.4f} 0 0 {height:.4f} {x:.4f} {y:.4f} cm /Im1 Do Q\n"
    )
    return A4_LANDSCAPE, stream


def table_content(table: Table) -> tuple[tuple[int, int], str]:
    """Draw a full two-column DDL table on one landscape A4 page."""
    page_width, page_height = A4_LANDSCAPE
    left, right, top, bottom = 28, 28, 44, 28
    column_width, sql_width = 185, page_width - left - right - 185
    row_height, font_size = 10, 7
    stream = text(left, page_height - 23, f"Table detail: {table.name}", 12, "F2")
    y = page_height - top

    def draw_row(left_lines: list[str], right_lines: list[str], header: bool = False) -> str:
        nonlocal y
        rows = max(len(left_lines), len(right_lines), 1)
        height = rows * row_height + 6
        if y - height < bottom:
            raise ValueError(f"Table {table.name} does not fit on its page")
        row_bottom = y - height
        output = rectangle(left, row_bottom, column_width + sql_width, height, 0.90 if header else None)
        output += line(left + column_width, row_bottom, left + column_width, y)
        for i, value in enumerate(left_lines):
            output += text(left + 4, y - 10 - i * row_height, value, font_size, "F2" if header else "F1")
        for i, value in enumerate(right_lines):
            output += text(left + column_width + 4, y - 10 - i * row_height, value, font_size, "F2" if header else "F1")
        y = row_bottom
        return output

    stream += draw_row(["Column"], ["DDL definition"], header=True)
    for column, definition in table.columns:
        stream += draw_row(wrap(column, 28), wrap(definition, 86))

    if table.constraints:
        # Keep constraints in the same visual table, while retaining each full DDL statement.
        stream += draw_row(["Constraints / indexes"], [""], header=True)
        for constraint in table.constraints:
            stream += draw_row([""], wrap(constraint, 86))
    return A4_LANDSCAPE, stream


class PDF:
    def __init__(self) -> None:
        self.objects: dict[int, bytes] = {}
        self.next_number = 4  # 1 catalog, 2 page tree, 3 fonts

    def add(self, body: bytes) -> int:
        number = self.next_number
        self.objects[number] = body
        self.next_number += 1
        return number

    def add_stream(self, dictionary: str, content: bytes) -> int:
        return self.add(dictionary.encode("ascii") + b"\nstream\n" + content + b"\nendstream")

    def add_image(self, image: PNG) -> int:
        data = zlib.compress(image.rgb, level=9)
        dictionary = (
            f"<< /Type /XObject /Subtype /Image /Width {image.width} /Height {image.height} "
            f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length {len(data)} >>"
        )
        return self.add_stream(dictionary, data)

    def write(self, destination: Path, pages: list[tuple[tuple[int, int], str, PNG | None]]) -> None:
        self.objects[1] = b"<< /Type /Catalog /Pages 2 0 R /PageLayout /OneColumn >>"
        self.objects[3] = (
            b"<< /F1 << /Type /Font /Subtype /Type1 /BaseFont /Courier >> "
            b"/F2 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> >>"
        )
        page_numbers: list[int] = []
        for (width, height), content, image in pages:
            compressed_content = zlib.compress(content.encode("ascii"), level=9)
            content_number = self.add_stream(
                f"<< /Length {len(compressed_content)} /Filter /FlateDecode >>",
                compressed_content,
            )
            xobjects = ""
            if image:
                image_number = self.add_image(image)
                xobjects = f" /XObject << /Im1 {image_number} 0 R >>"
            page_number = self.add(
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
                    f"/Resources << /Font 3 0 R{xobjects} >> /Contents {content_number} 0 R >>"
                ).encode("ascii")
            )
            page_numbers.append(page_number)
        kids = " ".join(f"{number} 0 R" for number in page_numbers)
        self.objects[2] = f"<< /Type /Pages /Count {len(page_numbers)} /Kids [{kids}] >>".encode("ascii")

        output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0] * (self.next_number)
        for number in range(1, self.next_number):
            offsets[number] = len(output)
            output.extend(f"{number} 0 obj\n".encode("ascii"))
            output.extend(self.objects[number])
            output.extend(b"\nendobj\n")
        xref = len(output)
        output.extend(f"xref\n0 {self.next_number}\n0000000000 65535 f \n".encode("ascii"))
        for number in range(1, self.next_number):
            output.extend(f"{offsets[number]:010d} 00000 n \n".encode("ascii"))
        output.extend(
            f"trailer\n<< /Size {self.next_number} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
        )
        destination.write_bytes(output)


def main() -> None:
    if not HTML.exists():
        raise FileNotFoundError(HTML)
    images = [read_png(DOCS / "image" / f"erd_{number}.png") for number in range(1, 6)]
    tables = parse_tables(HTML)
    pages: list[tuple[tuple[int, int], str, PNG | None]] = []
    pages.extend((*diagram_content(index, image), image) for index, image in enumerate(images, 1))
    pages.extend((*table_content(table), None) for table in tables)
    PDF().write(OUTPUT, pages)
    print(f"Created {OUTPUT} with {len(pages)} pages: 5 relationship diagrams and {len(tables)} full table definitions.")


if __name__ == "__main__":
    main()
