import unittest
from pathlib import Path
from unittest.mock import patch
import pymupdf
from app.services.parser import parse_pdf
from app.services.evidence import compatible, verifier
from app.services.clauses import expand, windows


class Evidence(unittest.TestCase):
    def test_scan(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page(width=420, height=180)
            page.insert_text((32, 85), "Rent is payable every Friday.", fontsize=22)
            image = page.get_pixmap(matrix=pymupdf.Matrix(2, 2))
            scan = pdf.new_page(width=420, height=180)
            scan.insert_image(scan.rect, pixmap=image)
            scan.set_rotation(90)
            data = pdf.tobytes()
        native, result = parse_pdf(data)
        self.assertEqual(native.extraction, "native")
        self.assertEqual((result.extraction, result.rotation), ("ocr", 90))
        self.assertIn("Friday", result.text)
        with patch("app.services.parser.TESSDATA", Path("missing-data")):
            self.assertEqual(parse_pdf(data)[1].extraction, "incomplete")

    def test_rules(self):
        self.assertFalse(compatible("Pay in 2 days", "Pay in 2 weeks"))
        self.assertFalse(compatible("Tax is 20%", "Tax is 20 dollars"))
        self.assertGreater(verifier().score("Payment is required within 45 days.", "Payment is due in 45 days."), .72)

    def test_sections(self):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((45, 50), "Section 1 Rent is payable.\nSection 2 Parking is free.")
            page, = parse_pdf(pdf.tobytes())
        self.assertEqual([start for words, start in windows(page)], [0, 5])
        self.assertIn("trial period", expand("How long is probation?"))
