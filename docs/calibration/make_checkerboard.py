"""Generate a printable checkerboard PDF for OpenCV intrinsic calibration.

Default: 10 x 7 squares (9 x 6 inner corners), 25 mm squares, on A4 and Letter.
Print at 100% / "Actual size" (never "Fit to page"), then measure a square with a
ruler and record the measured size; that number goes into the calibration.

    python3 make_checkerboard.py            # writes both PDFs next to this file
"""
import pathlib
import sys

from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

COLS, ROWS, SQUARE_MM = 10, 7, 25.0  # squares; inner corners = (COLS-1) x (ROWS-1)


def make(path, pagesize):
    w, h = pagesize[1], pagesize[0]  # landscape
    c = canvas.Canvas(str(path), pagesize=(w, h))
    s = SQUARE_MM * mm
    x0, y0 = (w - COLS * s) / 2, (h - ROWS * s) / 2
    for r in range(ROWS):
        for col in range(COLS):
            if (r + col) % 2 == 0:
                c.rect(x0 + col * s, y0 + r * s, s, s, stroke=0, fill=1)
    c.setFont("Helvetica", 7)
    c.drawString(x0, y0 - 5 * mm,
                 f"{COLS}x{ROWS} squares, {COLS-1}x{ROWS-1} inner corners, "
                 f"{SQUARE_MM:g} mm squares. Print at 100% (Actual size). "
                 f"Check: 4 squares = {4*SQUARE_MM:g} mm.")
    c.showPage()
    c.save()


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).parent)
    tag = f"checkerboard_{COLS}x{ROWS}_{SQUARE_MM:g}mm"
    make(out / f"{tag}_a4.pdf", A4)
    make(out / f"{tag}_letter.pdf", letter)
