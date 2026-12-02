"""Money is exact (INV-05, AC-FN-014): decimal strings in, integer minor units stored, nothing rounded or floated."""
from django.test import SimpleTestCase

from service.money import MoneyError, from_minor, to_minor


class MoneyTests(SimpleTestCase):
    def test_exact_round_trip(self):
        for text, exponent, minor in (("12.34", 2, 1234), ("0.01", 2, 1), ("20", 2, 2000), ("7", 0, 7),
                                      ("999999999999999999.99", 2, 99999999999999999999 // 1)):
            with self.subTest(text=text):
                if minor >= 2**63:
                    self.assertRaises(MoneyError, to_minor, text, exponent)
                    continue
                self.assertEqual(to_minor(text, exponent), minor)
                self.assertEqual(to_minor(from_minor(minor, exponent), exponent), minor)

    def test_floats_signs_exponents_and_extra_precision_are_refused_not_rounded(self):
        for value in (12.34, 1234, True, None, "-1.00", "+1", "1e3", "1.234", "01.00", " 1.00", "1,00", "0",
                      "0.00", "NaN", "Infinity", "1.", ".5", "1.00000"):
            with self.subTest(value=value):
                self.assertRaises(MoneyError, to_minor, value, 2)
        self.assertRaises(MoneyError, to_minor, "1.5", 0)

    def test_from_minor_refuses_non_integers(self):
        for value in (12.5, "1234", 0, -1, True, 2**63):
            with self.subTest(value=value):
                self.assertRaises(MoneyError, from_minor, value, 2)
        self.assertEqual(from_minor(5, 2), "0.05")
