import unittest
from library import Library

class TestLibrary(unittest.TestCase):
    def setUp(self):
        self.lib = Library(":memory:")
        self.book = self.lib.add_book("Dom Casmurro", "Machado de Assis")
        self.member = self.lib.add_member("Ana")
    def test_loan_blocks_second_loan(self):
        self.lib.loan(self.book, self.member)
        self.assertFalse(self.lib.is_available(self.book))
        with self.assertRaises(ValueError):
            self.lib.loan(self.book, self.member)
    def test_return_makes_available(self):
        self.lib.loan(self.book, self.member)
        self.lib.return_book(self.book)
        self.assertTrue(self.lib.is_available(self.book))
    def test_return_without_loan_raises(self):
        with self.assertRaises(ValueError):
            self.lib.return_book(self.book)

if __name__ == "__main__":
    unittest.main()
