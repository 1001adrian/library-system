import pathlib
import sqlite3
import sys

INSERT_BOOK_STATEMENT = "INSERT INTO books(title, author) VALUES (?, ?)"
INSERT_MEMBER_STATEMENT = "INSERT INTO members(name) VALUES (?)"
INSERT_LOAN_STATEMENT = "INSERT INTO loans(book_id, member_id) VALUES (?, ?)"
COUNT_OPEN_LOANS_STATEMENT = (
    "SELECT COUNT(*) AS total FROM loans "
    "WHERE book_id = ? AND returned_at IS NULL"
)
CLOSE_OPEN_LOAN_STATEMENT = (
    "UPDATE loans SET returned_at = date('now') "
    "WHERE book_id = ? AND returned_at IS NULL"
)
SELECT_BOOKS_STATEMENT = (
    "SELECT books.id, books.title, books.author, "
    "COUNT(loans.id) AS open_loans FROM books "
    "LEFT JOIN loans ON loans.book_id = books.id "
    "AND loans.returned_at IS NULL "
    "GROUP BY books.id ORDER BY books.id"
)


def load_schema():
    current_file = pathlib.Path(__file__)
    schema_file = current_file.with_name("schema.sql")
    return schema_file.read_text()


class Parameters:
    def __init__(self):
        self._values = []

    def add(self, value):
        values = self._values
        values.append(value)

    def as_tuple(self):
        values = self._values
        return tuple(values)


class LineParts:
    def __init__(self):
        self._parts = []

    def add(self, part):
        parts = self._parts
        parts.append(part)

    def add_separator(self):
        self.add("-")

    def print_line(self):
        parts = self._parts
        separator = " "
        line = separator.join(parts)
        print(line)


class TextValue:
    def __init__(self, text):
        stripped_text = text.strip()
        if not stripped_text:
            raise ValueError("text must not be blank")
        self._text = stripped_text

    def add_to_parameters(self, parameters):
        text = self._text
        parameters.add(text)

    def add_to_line(self, parts):
        text = self._text
        parts.add(text)


class Title(TextValue):
    pass


class Author(TextValue):
    pass


class MemberName(TextValue):
    pass


class Identifier:
    def __init__(self, number):
        if number <= 0:
            raise ValueError("identifier must be positive")
        self._number = number

    def add_to_parameters(self, parameters):
        number = self._number
        parameters.add(number)

    def add_to_line(self, parts):
        number = self._number
        text = str(number)
        parts.add(text)

    def __str__(self):
        number = self._number
        return str(number)


class BookIdentifier(Identifier):
    pass


class MemberIdentifier(Identifier):
    pass


class LoanIdentifier(Identifier):
    pass


class Availability:
    def __init__(self, available):
        self._available = available

    def __bool__(self):
        return self._available

    def add_to_line(self, parts):
        if self._available:
            parts.add("(available)")
            return
        parts.add("(on loan)")


class Book:
    def __init__(self, title, author):
        self._title = title
        self._author = author

    def register_in(self, database):
        parameters = Parameters()
        title = self._title
        title.add_to_parameters(parameters)
        author = self._author
        author.add_to_parameters(parameters)
        number = database.insert_book(parameters)
        return BookIdentifier(number)

    def add_to_line(self, parts):
        title = self._title
        title.add_to_line(parts)
        parts.add_separator()
        author = self._author
        author.add_to_line(parts)


class Member:
    def __init__(self, name):
        self._name = name

    def register_in(self, database):
        parameters = Parameters()
        name = self._name
        name.add_to_parameters(parameters)
        number = database.insert_member(parameters)
        return MemberIdentifier(number)


class Loan:
    def __init__(self, book_identifier, member_identifier):
        self._book_identifier = book_identifier
        self._member_identifier = member_identifier

    def register_in(self, database):
        parameters = Parameters()
        book_identifier = self._book_identifier
        book_identifier.add_to_parameters(parameters)
        member_identifier = self._member_identifier
        member_identifier.add_to_parameters(parameters)
        number = database.insert_loan(parameters)
        return LoanIdentifier(number)


class RegisteredBook:
    def __init__(self, identifier, book):
        self._identifier = identifier
        self._book = book

    def add_to_line(self, parts):
        identifier = self._identifier
        identifier.add_to_line(parts)
        book = self._book
        book.add_to_line(parts)


class BookListing:
    def __init__(self, registered_book, availability):
        self._registered_book = registered_book
        self._availability = availability

    @classmethod
    def from_row(cls, row):
        identifier = BookIdentifier(row["id"])
        title = Title(row["title"])
        author = Author(row["author"])
        book = Book(title, author)
        registered_book = RegisteredBook(identifier, book)
        availability = Availability(row["open_loans"] == 0)
        return cls(registered_book, availability)

    def display(self):
        parts = LineParts()
        registered_book = self._registered_book
        registered_book.add_to_line(parts)
        availability = self._availability
        availability.add_to_line(parts)
        parts.print_line()


class Books:
    def __init__(self, listings):
        self._listings = listings

    def display(self):
        for listing in self._listings:
            listing.display()


class Database:
    def __init__(self, database_path):
        schema = load_schema()
        connection = sqlite3.connect(database_path)
        row_factory = sqlite3.Row
        connection.row_factory = row_factory
        connection.executescript(schema)
        self._connection = connection

    def insert_book(self, parameters):
        return self._insert(INSERT_BOOK_STATEMENT, parameters)

    def insert_member(self, parameters):
        return self._insert(INSERT_MEMBER_STATEMENT, parameters)

    def insert_loan(self, parameters):
        return self._insert(INSERT_LOAN_STATEMENT, parameters)

    def count_open_loans(self, parameters):
        cursor = self._execute(COUNT_OPEN_LOANS_STATEMENT, parameters)
        row = cursor.fetchone()
        return row["total"]

    def close_open_loan(self, parameters):
        cursor = self._execute(CLOSE_OPEN_LOAN_STATEMENT, parameters)
        connection = self._connection
        connection.commit()
        return cursor.rowcount

    def fetch_book_rows(self):
        connection = self._connection
        cursor = connection.execute(SELECT_BOOKS_STATEMENT)
        return cursor.fetchall()

    def _insert(self, statement, parameters):
        cursor = self._execute(statement, parameters)
        connection = self._connection
        connection.commit()
        return cursor.lastrowid

    def _execute(self, statement, parameters):
        connection = self._connection
        values = parameters.as_tuple()
        return connection.execute(statement, values)


class Library:
    def __init__(self, database_path="library.db"):
        database = Database(database_path)
        self._database = database

    def add_book(self, book):
        database = self._database
        return book.register_in(database)

    def add_member(self, member):
        database = self._database
        return member.register_in(database)

    def is_available(self, book_identifier):
        parameters = Parameters()
        book_identifier.add_to_parameters(parameters)
        database = self._database
        open_loans = database.count_open_loans(parameters)
        return Availability(open_loans == 0)

    def loan(self, book_identifier, member_identifier):
        availability = self.is_available(book_identifier)
        if not availability:
            raise ValueError("book is already on loan")
        loan = Loan(book_identifier, member_identifier)
        database = self._database
        return loan.register_in(database)

    def return_book(self, book_identifier):
        parameters = Parameters()
        book_identifier.add_to_parameters(parameters)
        database = self._database
        closed_loans = database.close_open_loan(parameters)
        if closed_loans == 0:
            raise ValueError("no open loan for this book")

    def list_books(self):
        database = self._database
        rows = database.fetch_book_rows()
        listings = []
        for row in rows:
            listing = BookListing.from_row(row)
            listings.append(listing)
        return Books(listings)


def main(command_line_arguments):
    library = Library()
    command = command_line_arguments[1]
    arguments = command_line_arguments[2:]
    if command == "add-book":
        title = Title(arguments[0])
        author = Author(arguments[1])
        book = Book(title, author)
        identifier = library.add_book(book)
        print(identifier)
        return
    if command == "add-member":
        name = MemberName(arguments[0])
        member = Member(name)
        identifier = library.add_member(member)
        print(identifier)
        return
    if command == "loan":
        book_identifier = BookIdentifier(int(arguments[0]))
        member_identifier = MemberIdentifier(int(arguments[1]))
        identifier = library.loan(book_identifier, member_identifier)
        print(identifier)
        return
    if command == "return":
        book_identifier = BookIdentifier(int(arguments[0]))
        library.return_book(book_identifier)
        print("returned")
        return
    if command == "list-books":
        books = library.list_books()
        books.display()
        return
    raise SystemExit(f"unknown command: {command}")


if __name__ == "__main__":
    command_line_arguments = sys.argv
    main(command_line_arguments)
