import pathlib
import sqlite3
import sys
import unicodedata
from datetime import date, datetime, timedelta

CURRENT_SCHEMA_VERSION = 2
DEFAULT_LOAN_DAYS = 14
MAX_LOAN_DAYS = 90
DEFAULT_REPORT_LIMIT = 10
MAX_REPORT_LIMIT = 100
FINE_CENTS_PER_DAY = 150
MAX_TEXT_LENGTH = 200
MAX_IDENTIFIER_VALUE = 9223372036854775807
MAX_WHOLE_NUMBER_DIGITS = 19
UNSAFE_CHARACTER_CATEGORIES = ("Cc", "Zl", "Zp")
BIDI_CONTROL_CHARACTERS = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"

INSERT_BOOK_STATEMENT = "INSERT INTO books(title, author) VALUES (?, ?)"
INSERT_MEMBER_STATEMENT = "INSERT INTO members(name) VALUES (?)"
INSERT_LOAN_STATEMENT = (
    "INSERT INTO loans(book_id, member_id, loaned_at, due_at) "
    "VALUES (?, ?, ?, ?)"
)
COUNT_BOOKS_STATEMENT = "SELECT COUNT(*) AS total FROM books WHERE id = ?"
COUNT_MEMBERS_STATEMENT = "SELECT COUNT(*) AS total FROM members WHERE id = ?"
COUNT_OPEN_LOANS_STATEMENT = (
    "SELECT COUNT(*) AS total FROM loans "
    "WHERE book_id = ? AND returned_at IS NULL"
)
SELECT_OPEN_LOAN_STATEMENT = (
    "SELECT id, book_id, member_id, loaned_at, due_at FROM loans "
    "WHERE book_id = ? AND returned_at IS NULL"
)
CLOSE_LOAN_STATEMENT = (
    "UPDATE loans SET returned_at = ?, fine_cents = ? "
    "WHERE id = ? AND returned_at IS NULL"
)
SELECT_BOOKS_STATEMENT = (
    "SELECT books.id, books.title, books.author, "
    "COUNT(loans.id) AS open_loans FROM books "
    "LEFT JOIN loans ON loans.book_id = books.id "
    "AND loans.returned_at IS NULL "
    "GROUP BY books.id ORDER BY books.id"
)
SEARCH_BOOKS_STATEMENT = (
    "SELECT books.id, books.title, books.author, "
    "COUNT(loans.id) AS open_loans FROM books "
    "LEFT JOIN loans ON loans.book_id = books.id "
    "AND loans.returned_at IS NULL "
    "WHERE instr(casefold(books.title), casefold(?)) > 0 "
    "OR instr(casefold(books.author), casefold(?)) > 0 "
    "GROUP BY books.id ORDER BY casefold(books.title), books.id"
)
MOST_BORROWED_STATEMENT = (
    "SELECT books.id, books.title, books.author, "
    "COUNT(loans.id) AS loan_count FROM books "
    "JOIN loans ON loans.book_id = books.id "
    "GROUP BY books.id "
    "ORDER BY loan_count DESC, casefold(books.title), books.id LIMIT ?"
)
OVERDUE_LOANS_STATEMENT = (
    "SELECT books.id AS id, books.title, books.author, "
    "members.id AS member_id, members.name AS member_name, "
    "loans.due_at FROM loans "
    "JOIN books ON books.id = loans.book_id "
    "JOIN members ON members.id = loans.member_id "
    "WHERE loans.returned_at IS NULL AND loans.due_at < ? "
    "ORDER BY loans.due_at, loans.id"
)
AVAILABILITY_STATEMENT = (
    "SELECT COUNT(*) AS total, "
    "COALESCE(SUM(CASE WHEN loans.id IS NULL THEN 1 ELSE 0 END), 0) "
    "AS available, "
    "COALESCE(SUM(CASE WHEN loans.id IS NOT NULL THEN 1 ELSE 0 END), 0) "
    "AS on_loan FROM books "
    "LEFT JOIN loans ON loans.book_id = books.id "
    "AND loans.returned_at IS NULL"
)
SELECT_TABLE_STATEMENT = (
    "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?"
)
BACKFILL_DUE_DATES_STATEMENT = (
    "UPDATE loans SET due_at = date(loaned_at, '+14 days') "
    "WHERE due_at IS NULL"
)
COUNT_LOANS_WITHOUT_DUE_DATE_STATEMENT = (
    "SELECT COUNT(*) AS total FROM loans WHERE due_at IS NULL"
)
ADD_DUE_DATE_COLUMN_STATEMENT = "ALTER TABLE loans ADD COLUMN due_at TEXT"
ADD_FINE_COLUMN_STATEMENT = (
    "ALTER TABLE loans ADD COLUMN fine_cents INTEGER NOT NULL DEFAULT 0"
)

KNOWN_COMMANDS = (
    "add-book",
    "add-member",
    "loan",
    "return",
    "list-books",
    "search",
    "report",
)

USAGE = """usage: python3 library.py [--database PATH] [--today YYYY-MM-DD] COMMAND

commands:
  add-book TITLE AUTHOR
  add-member NAME
  loan BOOK_ID MEMBER_ID [--days DAYS | --due YYYY-MM-DD]
  return BOOK_ID
  list-books
  search TERM
  report most-borrowed [LIMIT]
  report overdue
  report availability"""


def load_schema():
    current_file = pathlib.Path(__file__)
    schema_file = current_file.with_name("schema.sql")
    return schema_file.read_text()


def parse_whole_number(text, label):
    if not isinstance(text, str):
        raise InvalidInput(f"{label} must be a whole number")
    digits = text[1:] if text.startswith("-") else text
    if not digits or not digits.isascii() or not digits.isdigit():
        raise InvalidInput(f"{label} must be a whole number")
    significant_digits = digits.lstrip("0") or "0"
    if len(significant_digits) > MAX_WHOLE_NUMBER_DIGITS:
        raise InvalidInput(f"{label} must be a whole number")
    value = int(significant_digits)
    if text.startswith("-"):
        return -value
    return value


def is_unsafe_character(character):
    if character in BIDI_CONTROL_CHARACTERS:
        return True
    category = unicodedata.category(character)
    return category in UNSAFE_CHARACTER_CATEGORIES


def contains_unsafe_characters(text):
    return any(is_unsafe_character(character) for character in text)


def safe_for_terminal(text):
    characters = []
    for character in text:
        if is_unsafe_character(character):
            characters.append("\ufffd")
        else:
            characters.append(character)
    return "".join(characters)


class LibraryError(ValueError):
    pass


class InvalidInput(LibraryError):
    pass


class BookNotFound(LibraryError):
    pass


class MemberNotFound(LibraryError):
    pass


class BookUnavailable(LibraryError):
    pass


class NoOpenLoan(LibraryError):
    pass


class InvalidReturnDate(LibraryError):
    pass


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
        parts.append(safe_for_terminal(part))

    def add_separator(self):
        self.add("-")

    def as_text(self):
        parts = self._parts
        separator = " "
        return separator.join(parts)

    def print_line(self):
        line = self.as_text()
        print(line)


class TextValue:
    _label = "text"

    def __init__(self, text):
        label = self._label
        if not isinstance(text, str):
            raise InvalidInput(f"{label} must be text")
        stripped_text = text.strip()
        if not stripped_text:
            raise InvalidInput(f"{label} must not be blank")
        if contains_unsafe_characters(stripped_text):
            raise InvalidInput(
                f"{label} must not contain control characters"
            )
        if len(stripped_text) > MAX_TEXT_LENGTH:
            raise InvalidInput(
                f"{label} must be at most {MAX_TEXT_LENGTH} characters"
            )
        self._text = stripped_text

    def add_to_parameters(self, parameters):
        text = self._text
        parameters.add(text)

    def add_to_line(self, parts):
        text = self._text
        parts.add(text)

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        text = self._text
        return text == other._text

    def __hash__(self):
        text = self._text
        return hash(text)


class Title(TextValue):
    _label = "title"


class Author(TextValue):
    _label = "author"


class MemberName(TextValue):
    _label = "member name"


class SearchTerm(TextValue):
    _label = "search term"


class Identifier:
    _label = "identifier"

    def __init__(self, number):
        label = self._label
        if type(number) is not int:
            raise InvalidInput(f"{label} must be a whole number")
        if number <= 0:
            raise InvalidInput(f"{label} must be positive")
        if number > MAX_IDENTIFIER_VALUE:
            raise InvalidInput(f"{label} is too large")
        self._number = number

    @classmethod
    def from_text(cls, text):
        label = cls._label
        number = parse_whole_number(text, label)
        return cls(number)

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

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        number = self._number
        return number == other._number

    def __hash__(self):
        number = self._number
        return hash(number)


class BookIdentifier(Identifier):
    _label = "book identifier"


class MemberIdentifier(Identifier):
    _label = "member identifier"


class LoanIdentifier(Identifier):
    _label = "loan identifier"


class Count:
    def __init__(self, number):
        if type(number) is not int:
            raise InvalidInput("count must be a whole number")
        if number < 0:
            raise InvalidInput("count must not be negative")
        self._number = number

    def add_to_line(self, parts):
        number = self._number
        parts.add(str(number))

    def add_loans_to_line(self, parts):
        number = self._number
        if number == 1:
            parts.add("(1 loan)")
            return
        parts.add(f"({number} loans)")

    def __str__(self):
        number = self._number
        return str(number)

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        number = self._number
        return number == other._number

    def __hash__(self):
        number = self._number
        return hash(number)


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

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        available = self._available
        return available == other._available

    def __hash__(self):
        available = self._available
        return hash(available)


class LoanPeriod:
    def __init__(self, days):
        if type(days) is not int:
            raise InvalidInput("loan period must be a whole number of days")
        if days < 1:
            raise InvalidInput("loan period must be at least 1 day")
        if days > MAX_LOAN_DAYS:
            raise InvalidInput(
                f"loan period must be at most {MAX_LOAN_DAYS} days"
            )
        self._days = days

    @classmethod
    def from_text(cls, text):
        days = parse_whole_number(text, "loan period")
        return cls(days)

    def due_date(self, loan_date):
        days = self._days
        return loan_date.shifted(days)

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        days = self._days
        return days == other._days

    def __hash__(self):
        days = self._days
        return hash(days)


class ReportLimit:
    def __init__(self, number):
        if type(number) is not int:
            raise InvalidInput("report limit must be a whole number")
        if number < 1:
            raise InvalidInput("report limit must be at least 1")
        if number > MAX_REPORT_LIMIT:
            raise InvalidInput(
                f"report limit must be at most {MAX_REPORT_LIMIT}"
            )
        self._number = number

    @classmethod
    def from_text(cls, text):
        number = parse_whole_number(text, "report limit")
        return cls(number)

    def add_to_parameters(self, parameters):
        number = self._number
        parameters.add(number)

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        number = self._number
        return number == other._number

    def __hash__(self):
        number = self._number
        return hash(number)


class Money:
    def __init__(self, cents):
        if type(cents) is not int:
            raise InvalidInput("amount must be a whole number of cents")
        if cents < 0:
            raise InvalidInput("amount must not be negative")
        self._cents = cents

    def times(self, multiplier):
        cents = self._cents
        return Money(cents * multiplier)

    def add_to_parameters(self, parameters):
        cents = self._cents
        parameters.add(cents)

    def add_to_line(self, parts):
        parts.add(str(self))

    def __str__(self):
        cents = self._cents
        whole, remainder = divmod(cents, 100)
        return f"R$ {whole}.{remainder:02d}"

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        cents = self._cents
        return cents == other._cents

    def __hash__(self):
        cents = self._cents
        return hash(cents)


class OverdueDays:
    def __init__(self, days):
        if type(days) is not int:
            raise InvalidInput("overdue days must be a whole number")
        if days < 0:
            raise InvalidInput("overdue days must not be negative")
        self._days = days

    def __bool__(self):
        days = self._days
        return days > 0

    def fine_using(self, per_day):
        days = self._days
        return per_day.times(days)

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        days = self._days
        return days == other._days

    def __hash__(self):
        days = self._days
        return hash(days)

    def add_late_to_line(self, parts):
        self._add_to_line(parts, "late")

    def add_overdue_to_line(self, parts):
        self._add_to_line(parts, "overdue")

    def _add_to_line(self, parts, suffix):
        days = self._days
        if days == 1:
            parts.add(f"1 day {suffix}")
            return
        parts.add(f"{days} days {suffix}")


class LoanDate:
    def __init__(self, value):
        if type(value) is not date:
            raise InvalidInput("date must be a calendar date")
        self._value = value

    @classmethod
    def from_text(cls, text):
        if not isinstance(text, str):
            raise InvalidInput("date must use YYYY-MM-DD")
        try:
            parsed = datetime.strptime(text, "%Y-%m-%d")
        except ValueError:
            raise InvalidInput("date must use YYYY-MM-DD") from None
        formatted = parsed.strftime("%Y-%m-%d")
        if formatted != text:
            raise InvalidInput("date must use YYYY-MM-DD")
        value = parsed.date()
        return cls(value)

    def shifted(self, days):
        value = self._value
        try:
            shifted_value = value + timedelta(days=days)
        except OverflowError:
            raise InvalidInput("date is out of range") from None
        return LoanDate(shifted_value)

    def days_until(self, other):
        start = self._value
        end = other._value
        difference = end - start
        return difference.days

    def is_before(self, other):
        return self.days_until(other) > 0

    def add_to_parameters(self, parameters):
        parameters.add(str(self))

    def add_to_line(self, parts):
        parts.add(str(self))

    def __str__(self):
        value = self._value
        return value.isoformat()

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        value = self._value
        return value == other._value

    def __hash__(self):
        value = self._value
        return hash(value)


class SystemClock:
    def today(self):
        value = date.today()
        return LoanDate(value)


class ManualClock:
    def __init__(self, today):
        self._today = today

    def today(self):
        return self._today

    def set_to(self, today):
        self._today = today

    def advance_days(self, days):
        period = LoanPeriod(days)
        current = self._today
        self._today = period.due_date(current)


class Book:
    def __init__(self, title, author):
        self._title = title
        self._author = author

    def register_in(self, repository):
        parameters = Parameters()
        title = self._title
        title.add_to_parameters(parameters)
        author = self._author
        author.add_to_parameters(parameters)
        number = repository.insert(parameters)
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

    def register_in(self, repository):
        parameters = Parameters()
        name = self._name
        name.add_to_parameters(parameters)
        number = repository.insert(parameters)
        return MemberIdentifier(number)

    def add_to_line(self, parts):
        name = self._name
        name.add_to_line(parts)


class RegisteredMember:
    def __init__(self, identifier, member):
        self._identifier = identifier
        self._member = member

    @classmethod
    def from_row(cls, row):
        identifier = MemberIdentifier(row["member_id"])
        name = MemberName(row["member_name"])
        member = Member(name)
        return cls(identifier, member)

    def add_to_line(self, parts):
        member = self._member
        member.add_to_line(parts)

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        identifier = self._identifier
        return identifier == other._identifier

    def __hash__(self):
        identifier = self._identifier
        return hash(identifier)


class LoanParties:
    def __init__(self, book_identifier, member_identifier):
        self._book_identifier = book_identifier
        self._member_identifier = member_identifier

    def add_to_parameters(self, parameters):
        book_identifier = self._book_identifier
        book_identifier.add_to_parameters(parameters)
        member_identifier = self._member_identifier
        member_identifier.add_to_parameters(parameters)


class LoanSchedule:
    def __init__(self, loaned_at, due_at):
        if not loaned_at.is_before(due_at):
            raise InvalidInput("due date must be after loan date")
        self._loaned_at = loaned_at
        self._due_at = due_at

    def add_to_parameters(self, parameters):
        loaned_at = self._loaned_at
        loaned_at.add_to_parameters(parameters)
        due_at = self._due_at
        due_at.add_to_parameters(parameters)

    def add_due_to_line(self, parts):
        due_at = self._due_at
        due_at.add_to_line(parts)

    def validate_return_date(self, return_date):
        loaned_at = self._loaned_at
        if return_date.is_before(loaned_at):
            raise InvalidReturnDate(
                "return date must not be before loan date"
            )

    def overdue_days_on(self, return_date):
        due_at = self._due_at
        days_late = due_at.days_until(return_date)
        return OverdueDays(max(days_late, 0))


class LoanReceipt:
    def __init__(self, identifier, schedule):
        self._identifier = identifier
        self._schedule = schedule

    def display(self):
        parts = LineParts()
        parts.add("loan")
        identifier = self._identifier
        identifier.add_to_line(parts)
        parts.add("due")
        schedule = self._schedule
        schedule.add_due_to_line(parts)
        parts.print_line()


class ReturnReceipt:
    def __init__(self, overdue_days, fine):
        self._overdue_days = overdue_days
        self._fine = fine

    def add_fine_to_parameters(self, parameters):
        fine = self._fine
        fine.add_to_parameters(parameters)

    def display(self):
        parts = LineParts()
        parts.add("returned")
        overdue_days = self._overdue_days
        if not overdue_days:
            parts.add("on time")
            parts.print_line()
            return
        overdue_days.add_late_to_line(parts)
        parts.add("with fine")
        fine = self._fine
        fine.add_to_line(parts)
        parts.print_line()


class LoanPolicy:
    def __init__(self, default_period, fine_per_day):
        self._default_period = default_period
        self._fine_per_day = fine_per_day

    @classmethod
    def standard(cls):
        default_period = LoanPeriod(DEFAULT_LOAN_DAYS)
        fine_per_day = Money(FINE_CENTS_PER_DAY)
        return cls(default_period, fine_per_day)

    def schedule_for(self, loaned_at, period, due_date):
        if period is not None and due_date is not None:
            raise InvalidInput(
                "choose either a loan period or a due date, not both"
            )
        if due_date is not None:
            return LoanSchedule(loaned_at, due_date)
        chosen_period = period
        if chosen_period is None:
            chosen_period = self._default_period
        chosen_due_date = chosen_period.due_date(loaned_at)
        return LoanSchedule(loaned_at, chosen_due_date)

    def fine_for(self, overdue_days):
        fine_per_day = self._fine_per_day
        return overdue_days.fine_using(fine_per_day)

    def receipt_for(self, schedule, return_date):
        overdue_days = schedule.overdue_days_on(return_date)
        fine = self.fine_for(overdue_days)
        return ReturnReceipt(overdue_days, fine)


class Loan:
    def __init__(self, parties, schedule, identifier=None):
        self._parties = parties
        self._schedule = schedule
        self._identifier = identifier

    @classmethod
    def start(cls, parties, schedule, availability):
        if not availability:
            raise BookUnavailable("book is already on loan")
        return cls(parties, schedule)

    def register_in(self, repository):
        parameters = Parameters()
        parties = self._parties
        parties.add_to_parameters(parameters)
        schedule = self._schedule
        schedule.add_to_parameters(parameters)
        number = repository.insert(parameters)
        self._identifier = LoanIdentifier(number)
        return self._identifier

    def receipt(self):
        identifier = self._identifier
        if identifier is None:
            raise LibraryError("loan has not been registered")
        schedule = self._schedule
        return LoanReceipt(identifier, schedule)

    def return_on(self, return_date, repository, policy):
        identifier = self._identifier
        if identifier is None:
            raise LibraryError("loan has not been registered")
        schedule = self._schedule
        schedule.validate_return_date(return_date)
        receipt = policy.receipt_for(schedule, return_date)
        parameters = Parameters()
        return_date.add_to_parameters(parameters)
        receipt.add_fine_to_parameters(parameters)
        identifier.add_to_parameters(parameters)
        closed_loans = repository.close(parameters)
        if closed_loans == 0:
            raise NoOpenLoan("no open loan for this book")
        return receipt

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        identifier = self._identifier
        if identifier is None:
            return False
        return identifier == other._identifier

    def __hash__(self):
        identifier = self._identifier
        return hash(identifier)


class RegisteredBook:
    def __init__(self, identifier, book):
        self._identifier = identifier
        self._book = book

    @classmethod
    def from_row(cls, row):
        identifier = BookIdentifier(row["id"])
        title = Title(row["title"])
        author = Author(row["author"])
        book = Book(title, author)
        return cls(identifier, book)

    def add_to_line(self, parts):
        identifier = self._identifier
        identifier.add_to_line(parts)
        book = self._book
        book.add_to_line(parts)

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        identifier = self._identifier
        return identifier == other._identifier

    def __hash__(self):
        identifier = self._identifier
        return hash(identifier)


class BookListing:
    def __init__(self, registered_book, availability):
        self._registered_book = registered_book
        self._availability = availability

    @classmethod
    def from_row(cls, row):
        registered_book = RegisteredBook.from_row(row)
        availability = Availability(row["open_loans"] == 0)
        return cls(registered_book, availability)

    def display(self):
        parts = LineParts()
        registered_book = self._registered_book
        registered_book.add_to_line(parts)
        availability = self._availability
        availability.add_to_line(parts)
        parts.print_line()


class MostBorrowedListing:
    def __init__(self, registered_book, loan_count):
        self._registered_book = registered_book
        self._loan_count = loan_count

    @classmethod
    def from_row(cls, row):
        registered_book = RegisteredBook.from_row(row)
        loan_count = Count(row["loan_count"])
        return cls(registered_book, loan_count)

    def display(self):
        parts = LineParts()
        registered_book = self._registered_book
        registered_book.add_to_line(parts)
        loan_count = self._loan_count
        loan_count.add_loans_to_line(parts)
        parts.print_line()


class OverdueStatus:
    def __init__(self, registered_member, due_at):
        self._registered_member = registered_member
        self._due_at = due_at

    def add_to_line(self, parts):
        parts.add("borrowed by")
        registered_member = self._registered_member
        registered_member.add_to_line(parts)
        parts.add("due")
        due_at = self._due_at
        due_at.add_to_line(parts)


class OverdueListing:
    def __init__(self, registered_book, status_and_overdue):
        self._registered_book = registered_book
        self._status_and_overdue = status_and_overdue

    @classmethod
    def from_row(cls, row, today, policy):
        registered_book = RegisteredBook.from_row(row)
        registered_member = RegisteredMember.from_row(row)
        due_at = LoanDate.from_text(row["due_at"])
        status = OverdueStatus(registered_member, due_at)
        overdue_days = OverdueDays(due_at.days_until(today))
        fine = policy.fine_for(overdue_days)
        charge = OverdueCharge(overdue_days, fine)
        status_and_overdue = StatusAndOverdue(status, charge)
        return cls(registered_book, status_and_overdue)

    def display(self):
        parts = LineParts()
        registered_book = self._registered_book
        registered_book.add_to_line(parts)
        status_and_overdue = self._status_and_overdue
        status_and_overdue.add_to_line(parts)
        parts.print_line()


class OverdueCharge:
    def __init__(self, overdue_days, fine):
        self._overdue_days = overdue_days
        self._fine = fine

    def add_to_line(self, parts):
        overdue_days = self._overdue_days
        overdue_days.add_overdue_to_line(parts)
        parts.add("fine")
        fine = self._fine
        fine.add_to_line(parts)


class StatusAndOverdue:
    def __init__(self, status, charge):
        self._status = status
        self._charge = charge

    def add_to_line(self, parts):
        status = self._status
        status.add_to_line(parts)
        charge = self._charge
        charge.add_to_line(parts)


class AvailabilityCounts:
    def __init__(self, available, on_loan):
        self._available = available
        self._on_loan = on_loan

    def display(self):
        available_parts = LineParts()
        available_parts.add("available:")
        available = self._available
        available.add_to_line(available_parts)
        available_parts.print_line()
        on_loan_parts = LineParts()
        on_loan_parts.add("on loan:")
        on_loan = self._on_loan
        on_loan.add_to_line(on_loan_parts)
        on_loan_parts.print_line()


class AvailabilityReport:
    def __init__(self, total, counts):
        self._total = total
        self._counts = counts

    @classmethod
    def from_row(cls, row):
        total = Count(row["total"])
        available = Count(row["available"])
        on_loan = Count(row["on_loan"])
        counts = AvailabilityCounts(available, on_loan)
        return cls(total, counts)

    def display(self):
        parts = LineParts()
        parts.add("books:")
        total = self._total
        total.add_to_line(parts)
        parts.print_line()
        counts = self._counts
        counts.display()


class ListingCollection:
    _empty_message = "no results"

    def __init__(self, listings):
        self._listings = listings

    def __len__(self):
        listings = self._listings
        return len(listings)

    def display(self):
        listings = self._listings
        if not listings:
            print(self._empty_message)
            return
        for listing in listings:
            listing.display()


class Books(ListingCollection):
    _empty_message = "no books found"

    @classmethod
    def from_rows(cls, rows):
        listings = []
        for row in rows:
            listing = BookListing.from_row(row)
            listings.append(listing)
        return cls(listings)


class MostBorrowedBooks(ListingCollection):
    _empty_message = "no loans recorded"

    @classmethod
    def from_rows(cls, rows):
        listings = []
        for row in rows:
            listing = MostBorrowedListing.from_row(row)
            listings.append(listing)
        return cls(listings)


class OverdueLoans(ListingCollection):
    _empty_message = "no overdue loans"

    @classmethod
    def from_rows(cls, rows, today, policy):
        listings = []
        for row in rows:
            listing = OverdueListing.from_row(row, today, policy)
            listings.append(listing)
        return cls(listings)


class LegacyLoanTable:
    def __init__(self, connection):
        self._connection = connection

    def add_missing_columns(self):
        if not self._exists():
            return
        names = self._column_names()
        self._add_column_if_missing(
            names, "due_at", ADD_DUE_DATE_COLUMN_STATEMENT
        )
        self._add_column_if_missing(
            names, "fine_cents", ADD_FINE_COLUMN_STATEMENT
        )

    def _add_column_if_missing(self, names, name, statement):
        if name in names:
            return
        connection = self._connection
        connection.execute(statement)

    def _exists(self):
        connection = self._connection
        cursor = connection.execute(SELECT_TABLE_STATEMENT, ("loans",))
        row = cursor.fetchone()
        return row is not None

    def _column_names(self):
        connection = self._connection
        cursor = connection.execute("PRAGMA table_info(loans)")
        rows = cursor.fetchall()
        names = []
        for row in rows:
            names.append(row["name"])
        return names


class SchemaMigrator:
    def __init__(self, connection):
        self._connection = connection

    def migrate(self):
        version = self._version()
        if version > CURRENT_SCHEMA_VERSION:
            raise LibraryError(f"unsupported database schema version: {version}")
        if version == CURRENT_SCHEMA_VERSION:
            return
        self._upgrade()

    def _upgrade(self):
        self._add_missing_loan_columns()
        self._apply_current_schema()
        self._backfill_due_dates()
        self._require_due_dates()
        self._set_version()
        connection = self._connection
        connection.commit()

    def _add_missing_loan_columns(self):
        connection = self._connection
        legacy_table = LegacyLoanTable(connection)
        legacy_table.add_missing_columns()

    def _apply_current_schema(self):
        schema = load_schema()
        connection = self._connection
        try:
            connection.executescript(schema)
        except sqlite3.IntegrityError:
            message = "existing data violates the current schema; check for duplicate open loans"
            raise LibraryError(message) from None

    def _backfill_due_dates(self):
        connection = self._connection
        connection.execute(BACKFILL_DUE_DATES_STATEMENT)

    def _require_due_dates(self):
        connection = self._connection
        cursor = connection.execute(COUNT_LOANS_WITHOUT_DUE_DATE_STATEMENT)
        row = cursor.fetchone()
        if row["total"] > 0:
            message = "existing loans have invalid loan dates; fix them before migrating"
            raise LibraryError(message)

    def _version(self):
        connection = self._connection
        cursor = connection.execute("PRAGMA user_version")
        row = cursor.fetchone()
        return row[0]

    def _set_version(self):
        connection = self._connection
        statement = f"PRAGMA user_version = {CURRENT_SCHEMA_VERSION}"
        connection.execute(statement)


class Database:
    def __init__(self, database_path):
        try:
            connection = self._connect(database_path)
        except sqlite3.Error as error:
            raise LibraryError(f"could not open database: {error}") from error
        self._connection = connection

    def _connect(self, database_path):
        connection = sqlite3.connect(database_path)
        row_factory = sqlite3.Row
        connection.row_factory = row_factory
        connection.execute("PRAGMA foreign_keys = ON")
        connection.create_function("casefold", 1, str.casefold)
        migrator = SchemaMigrator(connection)
        try:
            migrator.migrate()
        except Exception:
            connection.close()
            raise
        return connection

    def insert(self, statement, parameters):
        cursor = self._execute(statement, parameters)
        connection = self._connection
        connection.commit()
        return cursor.lastrowid

    def update(self, statement, parameters):
        cursor = self._execute(statement, parameters)
        connection = self._connection
        connection.commit()
        return cursor.rowcount

    def query_one(self, statement, parameters):
        cursor = self._execute(statement, parameters)
        return cursor.fetchone()

    def query_all(self, statement, parameters):
        cursor = self._execute(statement, parameters)
        return cursor.fetchall()

    def schema_version(self):
        connection = self._connection
        cursor = connection.execute("PRAGMA user_version")
        row = cursor.fetchone()
        return row[0]

    def close(self):
        connection = self._connection
        connection.close()

    def _execute(self, statement, parameters):
        connection = self._connection
        values = parameters.as_tuple()
        return connection.execute(statement, values)


class SqliteBookRepository:
    def __init__(self, database):
        self._database = database

    def insert(self, parameters):
        database = self._database
        return database.insert(INSERT_BOOK_STATEMENT, parameters)

    def count(self, parameters):
        database = self._database
        row = database.query_one(COUNT_BOOKS_STATEMENT, parameters)
        return row["total"]

    def fetch_all(self):
        database = self._database
        parameters = Parameters()
        return database.query_all(SELECT_BOOKS_STATEMENT, parameters)

    def search(self, term):
        parameters = Parameters()
        term.add_to_parameters(parameters)
        term.add_to_parameters(parameters)
        database = self._database
        return database.query_all(SEARCH_BOOKS_STATEMENT, parameters)

    def availability_row(self):
        database = self._database
        parameters = Parameters()
        return database.query_one(AVAILABILITY_STATEMENT, parameters)


class SqliteMemberRepository:
    def __init__(self, database):
        self._database = database

    def insert(self, parameters):
        database = self._database
        return database.insert(INSERT_MEMBER_STATEMENT, parameters)

    def count(self, parameters):
        database = self._database
        row = database.query_one(COUNT_MEMBERS_STATEMENT, parameters)
        return row["total"]


class SqliteLoanRepository:
    def __init__(self, database):
        self._database = database

    def insert(self, parameters):
        database = self._database
        return database.insert(INSERT_LOAN_STATEMENT, parameters)

    def count_open(self, parameters):
        database = self._database
        row = database.query_one(COUNT_OPEN_LOANS_STATEMENT, parameters)
        return row["total"]

    def fetch_open(self, parameters):
        database = self._database
        row = database.query_one(SELECT_OPEN_LOAN_STATEMENT, parameters)
        if row is None:
            return None
        return self._loan_from_row(row)

    def _loan_from_row(self, row):
        book_identifier = BookIdentifier(row["book_id"])
        member_identifier = MemberIdentifier(row["member_id"])
        parties = LoanParties(book_identifier, member_identifier)
        loaned_at = LoanDate.from_text(row["loaned_at"])
        due_at = LoanDate.from_text(row["due_at"])
        schedule = LoanSchedule(loaned_at, due_at)
        identifier = LoanIdentifier(row["id"])
        return Loan(parties, schedule, identifier)

    def close(self, parameters):
        database = self._database
        return database.update(CLOSE_LOAN_STATEMENT, parameters)

    def most_borrowed_rows(self, limit):
        parameters = Parameters()
        limit.add_to_parameters(parameters)
        database = self._database
        return database.query_all(MOST_BORROWED_STATEMENT, parameters)

    def overdue_rows(self, today):
        parameters = Parameters()
        today.add_to_parameters(parameters)
        database = self._database
        return database.query_all(OVERDUE_LOANS_STATEMENT, parameters)


class Repositories:
    def __init__(self, database):
        self._database = database

    def book_repository(self):
        database = self._database
        return SqliteBookRepository(database)

    def member_repository(self):
        database = self._database
        return SqliteMemberRepository(database)

    def loan_repository(self):
        database = self._database
        return SqliteLoanRepository(database)


class ExistenceChecker:
    def __init__(self, book_repository, member_repository):
        self._book_repository = book_repository
        self._member_repository = member_repository

    def require_book(self, book_identifier):
        repository = self._book_repository
        parameters = Parameters()
        book_identifier.add_to_parameters(parameters)
        total = repository.count(parameters)
        if total == 0:
            raise BookNotFound(f"book not found: {book_identifier}")

    def require_member(self, member_identifier):
        repository = self._member_repository
        parameters = Parameters()
        member_identifier.add_to_parameters(parameters)
        total = repository.count(parameters)
        if total == 0:
            raise MemberNotFound(f"member not found: {member_identifier}")


class CatalogService:
    def __init__(self, book_repository, member_repository):
        self._book_repository = book_repository
        self._member_repository = member_repository

    def add_book(self, book):
        repository = self._book_repository
        return book.register_in(repository)

    def add_member(self, member):
        repository = self._member_repository
        return member.register_in(repository)

    def search(self, term):
        repository = self._book_repository
        rows = repository.search(term)
        return Books.from_rows(rows)

    def list_books(self):
        repository = self._book_repository
        rows = repository.fetch_all()
        return Books.from_rows(rows)


class LendingService:
    def __init__(self, loan_repository, checker, clock, policy):
        self._loan_repository = loan_repository
        self._checker = checker
        self._clock = clock
        self._policy = policy

    def is_available(self, book_identifier):
        checker = self._checker
        checker.require_book(book_identifier)
        open_loans = self._count_open_loans(book_identifier)
        return Availability(open_loans == 0)

    def loan(self, book_identifier, member_identifier, period, due_date):
        checker = self._checker
        checker.require_book(book_identifier)
        checker.require_member(member_identifier)
        open_loans = self._count_open_loans(book_identifier)
        availability = Availability(open_loans == 0)
        clock = self._clock
        loaned_at = clock.today()
        policy = self._policy
        schedule = policy.schedule_for(loaned_at, period, due_date)
        parties = LoanParties(book_identifier, member_identifier)
        loan = Loan.start(parties, schedule, availability)
        repository = self._loan_repository
        try:
            loan.register_in(repository)
        except sqlite3.IntegrityError:
            raise BookUnavailable("book is already on loan") from None
        return loan.receipt()

    def return_book(self, book_identifier):
        checker = self._checker
        checker.require_book(book_identifier)
        repository = self._loan_repository
        parameters = Parameters()
        book_identifier.add_to_parameters(parameters)
        loan = repository.fetch_open(parameters)
        if loan is None:
            raise NoOpenLoan(f"no open loan for book: {book_identifier}")
        clock = self._clock
        today = clock.today()
        policy = self._policy
        return loan.return_on(today, repository, policy)

    def _count_open_loans(self, book_identifier):
        repository = self._loan_repository
        parameters = Parameters()
        book_identifier.add_to_parameters(parameters)
        return repository.count_open(parameters)


class ReportService:
    def __init__(self, book_repository, loan_repository, clock, policy):
        self._book_repository = book_repository
        self._loan_repository = loan_repository
        self._clock = clock
        self._policy = policy

    def most_borrowed(self, limit):
        chosen_limit = limit
        if chosen_limit is None:
            chosen_limit = ReportLimit(DEFAULT_REPORT_LIMIT)
        repository = self._loan_repository
        rows = repository.most_borrowed_rows(chosen_limit)
        return MostBorrowedBooks.from_rows(rows)

    def overdue_loans(self):
        clock = self._clock
        today = clock.today()
        repository = self._loan_repository
        rows = repository.overdue_rows(today)
        policy = self._policy
        return OverdueLoans.from_rows(rows, today, policy)

    def availability_report(self):
        repository = self._book_repository
        row = repository.availability_row()
        return AvailabilityReport.from_row(row)


class LibraryServices:
    def __init__(self, catalog_service, lending_service, report_service):
        self._catalog_service = catalog_service
        self._lending_service = lending_service
        self._report_service = report_service

    @classmethod
    def from_repositories(cls, repositories, clock):
        book_repository = repositories.book_repository()
        member_repository = repositories.member_repository()
        loan_repository = repositories.loan_repository()
        checker = ExistenceChecker(book_repository, member_repository)
        policy = LoanPolicy.standard()
        catalog_service = CatalogService(book_repository, member_repository)
        lending_service = LendingService(loan_repository, checker, clock, policy)
        report_service = ReportService(book_repository, loan_repository, clock, policy)
        return cls(catalog_service, lending_service, report_service)

    def add_book(self, book):
        catalog_service = self._catalog_service
        return catalog_service.add_book(book)

    def add_member(self, member):
        catalog_service = self._catalog_service
        return catalog_service.add_member(member)

    def search(self, term):
        catalog_service = self._catalog_service
        return catalog_service.search(term)

    def list_books(self):
        catalog_service = self._catalog_service
        return catalog_service.list_books()

    def is_available(self, book_identifier):
        lending_service = self._lending_service
        return lending_service.is_available(book_identifier)

    def loan(self, book_identifier, member_identifier, period, due_date):
        lending_service = self._lending_service
        return lending_service.loan(book_identifier, member_identifier, period, due_date)

    def return_book(self, book_identifier):
        lending_service = self._lending_service
        return lending_service.return_book(book_identifier)

    def most_borrowed(self, limit):
        report_service = self._report_service
        return report_service.most_borrowed(limit)

    def overdue_loans(self):
        report_service = self._report_service
        return report_service.overdue_loans()

    def availability_report(self):
        report_service = self._report_service
        return report_service.availability_report()


class Library:
    def __init__(self, database_path="library.db", clock=None):
        database = Database(database_path)
        chosen_clock = clock
        if chosen_clock is None:
            chosen_clock = SystemClock()
        repositories = Repositories(database)
        services = LibraryServices.from_repositories(repositories, chosen_clock)
        self._database = database
        self._services = services

    def close(self):
        database = self._database
        database.close()

    def add_book(self, book):
        services = self._services
        return services.add_book(book)

    def add_member(self, member):
        services = self._services
        return services.add_member(member)

    def is_available(self, book_identifier):
        services = self._services
        return services.is_available(book_identifier)

    def search(self, term):
        services = self._services
        return services.search(term)

    def loan(self, book_identifier, member_identifier, period=None, due_date=None):
        services = self._services
        return services.loan(book_identifier, member_identifier, period, due_date)

    def return_book(self, book_identifier):
        services = self._services
        return services.return_book(book_identifier)

    def list_books(self):
        services = self._services
        return services.list_books()

    def most_borrowed(self, limit=None):
        services = self._services
        return services.most_borrowed(limit)

    def overdue_loans(self):
        services = self._services
        return services.overdue_loans()

    def availability_report(self):
        services = self._services
        return services.availability_report()

    def schema_version(self):
        database = self._database
        return database.schema_version()


class GlobalOptions:
    def __init__(self, database_path, clock):
        self._database_path = database_path
        self._clock = clock

    def open_library(self):
        database_path = self._database_path
        clock = self._clock
        return Library(database_path, clock)


def option_value(arguments, option):
    if len(arguments) < 2:
        raise InvalidInput(f"{option} requires a value")
    return arguments[1]


def parse_global_options(arguments, database_path, clock):
    if not arguments:
        options = GlobalOptions(database_path, clock)
        return options, arguments
    first = arguments[0]
    if first == "--database":
        value = option_value(arguments, first)
        remaining = arguments[2:]
        return parse_global_options(remaining, value, clock)
    if first == "--today":
        value = option_value(arguments, first)
        today = LoanDate.from_text(value)
        manual_clock = ManualClock(today)
        remaining = arguments[2:]
        return parse_global_options(remaining, database_path, manual_clock)
    if first in ("help", "--help", "-h"):
        options = GlobalOptions(database_path, clock)
        return options, arguments
    if first.startswith("--"):
        raise InvalidInput(f"unknown option: {first}")
    options = GlobalOptions(database_path, clock)
    return options, arguments


def require_argument_count(arguments, expected, command):
    if len(arguments) != expected:
        raise InvalidInput(
            f"{command} expects {expected} argument(s)"
        )


def require_argument_range(arguments, minimum, maximum, command):
    if len(arguments) < minimum:
        raise InvalidInput(
            f"{command} expects between {minimum} and {maximum} argument(s)"
        )
    if len(arguments) > maximum:
        raise InvalidInput(
            f"{command} expects between {minimum} and {maximum} argument(s)"
        )


def add_book_command(library, arguments):
    require_argument_count(arguments, 2, "add-book")
    title = Title(arguments[0])
    author = Author(arguments[1])
    book = Book(title, author)
    identifier = library.add_book(book)
    print(identifier)


def add_member_command(library, arguments):
    require_argument_count(arguments, 1, "add-member")
    name = MemberName(arguments[0])
    member = Member(name)
    identifier = library.add_member(member)
    print(identifier)


def parse_loan_options(options):
    if not options:
        return None, None
    require_argument_count(options, 2, "loan options")
    flag = options[0]
    value = options[1]
    if flag == "--days":
        period = LoanPeriod.from_text(value)
        return period, None
    if flag == "--due":
        due_date = LoanDate.from_text(value)
        return None, due_date
    raise InvalidInput(f"unknown loan option: {flag}")


def loan_command(library, arguments):
    require_argument_range(arguments, 2, 4, "loan")
    book_identifier = BookIdentifier.from_text(arguments[0])
    member_identifier = MemberIdentifier.from_text(arguments[1])
    period, due_date = parse_loan_options(arguments[2:])
    receipt = library.loan(
        book_identifier, member_identifier, period, due_date
    )
    receipt.display()


def return_command(library, arguments):
    require_argument_count(arguments, 1, "return")
    book_identifier = BookIdentifier.from_text(arguments[0])
    receipt = library.return_book(book_identifier)
    receipt.display()


def list_books_command(library, arguments):
    require_argument_count(arguments, 0, "list-books")
    books = library.list_books()
    books.display()


def search_command(library, arguments):
    require_argument_count(arguments, 1, "search")
    term = SearchTerm(arguments[0])
    books = library.search(term)
    books.display()


def optional_report_limit(arguments):
    if not arguments:
        return None
    return ReportLimit.from_text(arguments[0])


def report_command(library, arguments):
    if not arguments:
        raise InvalidInput("report expects a report name")
    name = arguments[0]
    remaining = arguments[1:]
    if name == "most-borrowed":
        require_argument_range(remaining, 0, 1, "report most-borrowed")
        limit = optional_report_limit(remaining)
        report = library.most_borrowed(limit)
        report.display()
        return
    if name == "overdue":
        require_argument_count(remaining, 0, "report overdue")
        report = library.overdue_loans()
        report.display()
        return
    if name == "availability":
        require_argument_count(remaining, 0, "report availability")
        report = library.availability_report()
        report.display()
        return
    raise InvalidInput(f"unknown report: {name}")


def dispatch(library, command, arguments):
    if command == "add-book":
        add_book_command(library, arguments)
        return
    if command == "add-member":
        add_member_command(library, arguments)
        return
    if command == "loan":
        loan_command(library, arguments)
        return
    if command == "return":
        return_command(library, arguments)
        return
    if command == "list-books":
        list_books_command(library, arguments)
        return
    if command == "search":
        search_command(library, arguments)
        return
    if command == "report":
        report_command(library, arguments)
        return
    raise InvalidInput(f"unknown command: {command}")


def run(arguments):
    system_clock = SystemClock()
    options, remaining = parse_global_options(
        arguments, "library.db", system_clock
    )
    if not remaining:
        raise InvalidInput("missing command")
    command = remaining[0]
    if command in ("help", "--help", "-h"):
        print(USAGE)
        return 0
    if command not in KNOWN_COMMANDS:
        raise InvalidInput(f"unknown command: {command}")
    command_arguments = remaining[1:]
    library = options.open_library()
    try:
        dispatch(library, command, command_arguments)
    finally:
        library.close()
    return 0


def print_error(error):
    message = safe_for_terminal(str(error))
    print(f"error: {message}", file=sys.stderr)


def main(command_line_arguments):
    arguments = command_line_arguments[1:]
    try:
        return run(arguments)
    except InvalidInput as error:
        print_error(error)
        print(USAGE, file=sys.stderr)
        return 2
    except LibraryError as error:
        print_error(error)
        return 1
    except sqlite3.Error as error:
        message = safe_for_terminal(str(error))
        print(f"error: database error: {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    command_line_arguments = sys.argv
    sys.exit(main(command_line_arguments))
