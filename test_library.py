import unittest

from library import (
    Author,
    Book,
    BookIdentifier,
    Library,
    Member,
    MemberName,
    Title,
)


def register_book_and_member(library):
    title = Title("Dom Casmurro")
    author = Author("Machado de Assis")
    book = Book(title, author)
    book_identifier = library.add_book(book)
    name = MemberName("Ana")
    member = Member(name)
    member_identifier = library.add_member(member)
    return book_identifier, member_identifier


class TestLibrary(unittest.TestCase):
    def setUp(self):
        self.library = Library(":memory:")

    def test_loan_blocks_second_loan(self):
        library = self.library
        identifiers = register_book_and_member(library)
        book_identifier, member_identifier = identifiers
        library.loan(book_identifier, member_identifier)
        availability = library.is_available(book_identifier)
        self.assertFalse(availability)
        loan_method = library.loan
        self.assertRaises(
            ValueError, loan_method, book_identifier, member_identifier
        )

    def test_return_makes_available(self):
        library = self.library
        identifiers = register_book_and_member(library)
        book_identifier, member_identifier = identifiers
        library.loan(book_identifier, member_identifier)
        library.return_book(book_identifier)
        availability = library.is_available(book_identifier)
        self.assertTrue(availability)

    def test_return_without_loan_raises(self):
        library = self.library
        identifiers = register_book_and_member(library)
        book_identifier = identifiers[0]
        return_method = library.return_book
        self.assertRaises(ValueError, return_method, book_identifier)

    def test_blank_title_is_rejected(self):
        self.assertRaises(ValueError, Title, "   ")

    def test_non_positive_book_identifier_is_rejected(self):
        self.assertRaises(ValueError, BookIdentifier, 0)


if __name__ == "__main__":
    unittest.main()
