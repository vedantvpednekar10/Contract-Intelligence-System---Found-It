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

    def test_numbered_reference(self):
        from types import SimpleNamespace
        from app.services.evidence import split_claims
        answer = "Game No. 30 was played in 1903."
        self.assertEqual(split_claims(answer + " Rent is due."), [answer, "Rent is due."])
        source = SimpleNamespace(page=195, word_start=0,
            snippet="Game No. 30. Played at the Glasgow Club during 1903.")
        question = "What year was Game No. 30 played?"
        self.assertTrue(verifier().verify(question, answer, [source], [1]))
        self.assertFalse(verifier().verify(question, answer.replace("1903", "1904"), [source], [1]))

    def test_correct_misattributed_paraphrase(self):
        from types import SimpleNamespace
        pages = [SimpleNamespace(page=25, word_start=0, snippet="The King must make another move."),
                 SimpleNamespace(page=23, word_start=8, snippet=(
                     "Castling is only allowed if neither the King nor the Rook concerned have "
                     "moved before, and if there is no piece between the Rook and King."))]
        question = "Can I castle if my king has already moved?"
        claim = "No, you cannot castle if your king has already moved."
        result = verifier().verify(question, claim, pages, [1])
        self.assertEqual([(s.source, s.page, s.start) for s in result], [(2, 23, 8)])
        self.assertFalse(verifier().verify(question, "You can castle if your king has already moved.", pages, [1]))
        self.assertFalse(verifier().verify(question, claim, pages[:1], [1]))

    def test_opposing_permissions(self):
        from app.services.evidence import opposing_claims
        self.assertTrue(opposing_claims(["Yes, the king can castle.", "The king cannot castle."]))
        self.assertFalse(opposing_claims(["The tenant may renew.", "The owner may not renew."]))

    def test_conflicts(self):
        for first, second in [
            ("The rent is $1,200.", "The rent is $950."),
            ("The notice period is 15 days.", "The notice period is 30 days."),
            ("The tenant may renew the lease.", "The tenant is prohibited from renewing the lease."),
            ("The king can castle through an attacked square if it is safe.",
             "The king cannot castle if the square it passes over is attacked."),
        ]:
            with self.subTest(first=first):
                self.assertTrue(verifier().conflict([first, second]))

    def test_distinct_scopes(self):
        for first, second in [
            ("The rent is $1,200.", "The rent is $1200.00."),
            ("The tenant may renew in 2026.", "The tenant may not renew in 2027."),
            ("The tenant may renew if paid.", "The tenant may not renew if unpaid."),
            ("The tenant may use the garden.", "The tenant may not use the garage."),
            ("The tenant may renew.", "The landlord may not renew."),
            ("The rent in 2026 is $500.", "The rent in 2027 is $600."),
            ("The term is at least 3 months.", "The term is at least 2 months."),
        ]:
            with self.subTest(first=first):
                self.assertIsNone(verifier().conflict([first, second]))

    def test_source_prohibition(self):
        from types import SimpleNamespace
        span = SimpleNamespace(page=24, word_start=0, snippet=(
            "Castling is not permitted if the King in castling must pass over a square attacked by a hostile piece."))
        trace = []
        result = verifier().verify("Can the king castle through an attacked square?",
            "Yes, the king can castle through an attacked square if it moves away.", [span], [1], trace=trace)
        self.assertFalse(result)
        self.assertEqual(trace[0]["decision"], "conflicting prohibition")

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
