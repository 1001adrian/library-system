import contextlib
import io
import pathlib
import sqlite3
import tempfile
import unittest

from library import (
    Author,
    Availability,
    Book,
    BookIdentifier,
    BookNotFound,
    BookUnavailable,
    InvalidInput,
    InvalidReturnDate,
    Library,
    LibraryError,
    Loan,
    LoanDate,
    LoanParties,
    LoanPeriod,
    LoanPolicy,
    LoanSchedule,
    ManualClock,
    Member,
    MemberIdentifier,
    MemberName,
    MemberNotFound,
    Money,
    NoOpenLoan,
    OverdueDays,
    RegisteredBook,
    RegisteredMember,
    ReportLimit,
    SearchTerm,
    Title,
    main,
)

LEGACY_SCHEMA = """
CREATE TABLE books (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    author TEXT NOT NULL
);
CREATE TABLE members (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE loans (
    id INTEGER PRIMARY KEY,
    book_id INTEGER NOT NULL REFERENCES books(id),
    member_id INTEGER NOT NULL REFERENCES members(id),
    loaned_at TEXT NOT NULL DEFAULT (date('now')),
    returned_at TEXT
);
"""


def make_library(today="2026-12-27"):
    clock = ManualClock(LoanDate.from_text(today))
    library = Library(":memory:", clock)
    return library, clock


def add_book(library, title="Dom Casmurro", author="Machado de Assis"):
    book = Book(Title(title), Author(author))
    return library.add_book(book)


def add_member(library, name="Ana"):
    member = Member(MemberName(name))
    return library.add_member(member)


def register_book_and_member(library):
    book_identifier = add_book(library)
    member_identifier = add_member(library)
    return book_identifier, member_identifier


def captured_display(displayable):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        displayable.display()
    return output.getvalue()


def run_cli(arguments):
    standard_output = io.StringIO()
    standard_error = io.StringIO()
    with contextlib.redirect_stdout(standard_output), contextlib.redirect_stderr(standard_error):
        exit_code = main(["library.py"] + arguments)
    return exit_code, standard_output.getvalue(), standard_error.getvalue()


class TestValueObjects(unittest.TestCase):
    def test_blank_text_is_rejected(self):
        for value_object in (Title, Author, MemberName, SearchTerm):
            with self.assertRaises(InvalidInput):
                value_object("   ")

    def test_overlong_text_is_rejected(self):
        with self.assertRaises(InvalidInput):
            Title("x" * 201)

    def test_non_text_is_rejected(self):
        with self.assertRaises(InvalidInput):
            Title(42)

    def test_control_characters_are_rejected(self):
        poisoned = (
            "Evil\x1b[2JTitle",
            "First line\nFAKE LINE",
            "Tabbed\tTitle",
            "Reversed\u202eTitle",
        )
        for value_object in (Title, Author, MemberName, SearchTerm):
            for text in poisoned:
                with self.assertRaises(InvalidInput):
                    value_object(text)

    def test_legitimate_punctuation_and_accents_are_accepted(self):
        title = Title("Memórias Póstumas — edição d'autor")
        self.assertEqual(title, Title("Memórias Póstumas — edição d'autor"))

    def test_non_positive_identifier_is_rejected(self):
        with self.assertRaises(InvalidInput):
            BookIdentifier(0)
        with self.assertRaises(InvalidInput):
            MemberIdentifier(-1)

    def test_boolean_identifier_is_rejected(self):
        with self.assertRaises(InvalidInput):
            BookIdentifier(True)

    def test_identifier_from_text_rejects_non_numbers(self):
        for text in ("abc", "1.5", "", "1_0"):
            with self.assertRaises(InvalidInput):
                BookIdentifier.from_text(text)

    def test_oversized_and_malformed_numbers_are_rejected(self):
        malformed = ("--1", "²", "9" * 5000, "9223372036854775808")
        for text in malformed:
            with self.assertRaises(InvalidInput):
                BookIdentifier.from_text(text)
        with self.assertRaises(InvalidInput):
            BookIdentifier(9223372036854775808)
        with self.assertRaises(InvalidInput):
            LoanPeriod.from_text("9" * 5000)
        with self.assertRaises(InvalidInput):
            ReportLimit.from_text("--1")
        padded = BookIdentifier.from_text("0" * 5000 + "1")
        self.assertEqual(padded, BookIdentifier(1))

    def test_largest_sqlite_identifier_is_accepted(self):
        identifier = BookIdentifier.from_text("9223372036854775807")
        self.assertEqual(identifier, BookIdentifier(9223372036854775807))

    def test_loan_period_bounds(self):
        with self.assertRaises(InvalidInput):
            LoanPeriod(0)
        with self.assertRaises(InvalidInput):
            LoanPeriod(91)
        self.assertEqual(LoanPeriod(14), LoanPeriod(14))

    def test_report_limit_bounds(self):
        with self.assertRaises(InvalidInput):
            ReportLimit(0)
        with self.assertRaises(InvalidInput):
            ReportLimit(101)

    def test_money_formatting_and_equality(self):
        self.assertEqual(str(Money(0)), "R$ 0.00")
        self.assertEqual(str(Money(450)), "R$ 4.50")
        self.assertEqual(Money(150).times(3), Money(450))
        with self.assertRaises(InvalidInput):
            Money(-1)

    def test_invalid_dates_are_rejected(self):
        invalid_dates = (
            "2026-02-30",
            "27/12/2026",
            "2026-2-03",
            "",
            "20261227",
            "not-a-date",
        )
        for text in invalid_dates:
            with self.assertRaises(InvalidInput):
                LoanDate.from_text(text)

    def test_shifting_past_last_date_is_rejected(self):
        last_day = LoanDate.from_text("9999-12-31")
        with self.assertRaises(InvalidInput):
            last_day.shifted(14)

    def test_loan_date_arithmetic(self):
        start = LoanDate.from_text("2026-12-27")
        shifted = start.shifted(14)
        self.assertEqual(str(shifted), "2027-01-10")
        self.assertEqual(start.days_until(shifted), 14)
        self.assertTrue(start.is_before(shifted))

    def test_value_objects_compare_by_value_and_type(self):
        self.assertEqual(Title("Dom Casmurro"), Title("Dom Casmurro"))
        self.assertNotEqual(Title("Ana"), Author("Ana"))
        self.assertEqual(BookIdentifier(1), BookIdentifier(1))
        self.assertNotEqual(BookIdentifier(1), MemberIdentifier(1))
        self.assertEqual(Availability(True), Availability(True))
        self.assertEqual(OverdueDays(2), OverdueDays(2))

    def test_entities_compare_by_identity(self):
        first_book = RegisteredBook(
            BookIdentifier(1), Book(Title("A"), Author("B"))
        )
        same_book = RegisteredBook(
            BookIdentifier(1), Book(Title("C"), Author("D"))
        )
        other_book = RegisteredBook(
            BookIdentifier(2), Book(Title("A"), Author("B"))
        )
        self.assertEqual(first_book, same_book)
        self.assertNotEqual(first_book, other_book)
        first_member = RegisteredMember(
            MemberIdentifier(1), Member(MemberName("Ana"))
        )
        same_member = RegisteredMember(
            MemberIdentifier(1), Member(MemberName("Bia"))
        )
        self.assertEqual(first_member, same_member)

    def test_schedule_requires_due_after_loan(self):
        loaned_at = LoanDate.from_text("2026-12-27")
        with self.assertRaises(InvalidInput):
            LoanSchedule(loaned_at, loaned_at)
        earlier = LoanDate.from_text("2026-12-20")
        with self.assertRaises(InvalidInput):
            LoanSchedule(loaned_at, earlier)

    def test_loan_aggregate_refuses_unavailable_book(self):
        parties = LoanParties(BookIdentifier(1), MemberIdentifier(1))
        loaned_at = LoanDate.from_text("2026-12-27")
        schedule = LoanSchedule(loaned_at, loaned_at.shifted(14))
        with self.assertRaises(BookUnavailable):
            Loan.start(parties, schedule, Availability(False))

    def test_unregistered_loan_has_no_receipt_or_return(self):
        parties = LoanParties(BookIdentifier(1), MemberIdentifier(1))
        loaned_at = LoanDate.from_text("2026-12-27")
        schedule = LoanSchedule(loaned_at, loaned_at.shifted(14))
        loan = Loan.start(parties, schedule, Availability(True))
        with self.assertRaises(LibraryError):
            loan.receipt()
        policy = LoanPolicy.standard()
        with self.assertRaises(LibraryError):
            loan.return_on(loaned_at.shifted(1), None, policy)


class TestLending(unittest.TestCase):
    def setUp(self):
        self.library, self.clock = make_library()

    def tearDown(self):
        self.library.close()

    def test_default_loan_period_is_fourteen_days(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        receipt = self.library.loan(book_identifier, member_identifier)
        self.assertEqual(captured_display(receipt), "loan 1 due 2027-01-10\n")
        self.assertFalse(self.library.is_available(book_identifier))

    def test_custom_loan_period(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        receipt = self.library.loan(
            book_identifier, member_identifier, period=LoanPeriod(7)
        )
        self.assertEqual(captured_display(receipt), "loan 1 due 2027-01-03\n")

    def test_explicit_due_date(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        due_date = LoanDate.from_text("2027-02-01")
        receipt = self.library.loan(
            book_identifier, member_identifier, due_date=due_date
        )
        self.assertEqual(captured_display(receipt), "loan 1 due 2027-02-01\n")

    def test_period_and_due_date_are_mutually_exclusive(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        with self.assertRaises(InvalidInput):
            self.library.loan(
                book_identifier,
                member_identifier,
                period=LoanPeriod(7),
                due_date=LoanDate.from_text("2027-01-03"),
            )

    def test_due_date_must_be_after_today(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        with self.assertRaises(InvalidInput):
            self.library.loan(
                book_identifier,
                member_identifier,
                due_date=LoanDate.from_text("2026-12-27"),
            )
        self.assertTrue(self.library.is_available(book_identifier))

    def test_loan_blocks_second_loan(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        self.library.loan(book_identifier, member_identifier)
        with self.assertRaises(BookUnavailable):
            self.library.loan(book_identifier, member_identifier)

    def test_loan_requires_existing_book_and_member(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        with self.assertRaises(BookNotFound):
            self.library.loan(BookIdentifier(99), member_identifier)
        with self.assertRaises(MemberNotFound):
            self.library.loan(book_identifier, MemberIdentifier(99))

    def test_return_on_due_date_is_on_time(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        self.library.loan(
            book_identifier, member_identifier, period=LoanPeriod(7)
        )
        self.clock.advance_days(7)
        receipt = self.library.return_book(book_identifier)
        self.assertEqual(captured_display(receipt), "returned on time\n")
        self.assertTrue(self.library.is_available(book_identifier))

    def test_return_one_day_late_charges_one_day_fine(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        self.library.loan(
            book_identifier, member_identifier, period=LoanPeriod(7)
        )
        self.clock.advance_days(8)
        receipt = self.library.return_book(book_identifier)
        expected = "returned 1 day late with fine R$ 1.50\n"
        self.assertEqual(captured_display(receipt), expected)

    def test_return_three_days_late_charges_three_day_fine(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        self.library.loan(
            book_identifier, member_identifier, period=LoanPeriod(7)
        )
        self.clock.advance_days(10)
        receipt = self.library.return_book(book_identifier)
        expected = "returned 3 days late with fine R$ 4.50\n"
        self.assertEqual(captured_display(receipt), expected)

    def test_return_without_loan_raises(self):
        book_identifier, _member_identifier = register_book_and_member(
            self.library
        )
        with self.assertRaises(NoOpenLoan):
            self.library.return_book(book_identifier)

    def test_return_unknown_book_raises(self):
        with self.assertRaises(BookNotFound):
            self.library.return_book(BookIdentifier(99))

    def test_return_before_loan_date_raises_and_keeps_loan_open(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        self.library.loan(book_identifier, member_identifier)
        self.clock.set_to(LoanDate.from_text("2026-12-20"))
        with self.assertRaises(InvalidReturnDate):
            self.library.return_book(book_identifier)
        self.assertFalse(self.library.is_available(book_identifier))

    def test_book_can_be_loaned_again_after_return(self):
        book_identifier, member_identifier = register_book_and_member(
            self.library
        )
        self.library.loan(book_identifier, member_identifier)
        self.library.return_book(book_identifier)
        receipt = self.library.loan(book_identifier, member_identifier)
        self.assertEqual(captured_display(receipt), "loan 2 due 2027-01-10\n")

    def test_availability_of_unknown_book_raises(self):
        with self.assertRaises(BookNotFound):
            self.library.is_available(BookIdentifier(99))


class TestSearchAndReports(unittest.TestCase):
    def setUp(self):
        self.library, self.clock = make_library()
        self.member_identifier = add_member(self.library)

    def tearDown(self):
        self.library.close()

    def test_search_matches_title_case_insensitively(self):
        add_book(self.library)
        add_book(self.library, "Iracema", "José de Alencar")
        results = self.library.search(SearchTerm("casmurro"))
        self.assertEqual(len(results), 1)
        self.assertIn("Dom Casmurro", captured_display(results))

    def test_search_matches_author_case_insensitively(self):
        add_book(self.library)
        add_book(self.library, "Memórias Póstumas", "Machado de Assis")
        add_book(self.library, "Iracema", "José de Alencar")
        results = self.library.search(SearchTerm("MACHADO"))
        self.assertEqual(len(results), 2)

    def test_search_folds_accents_by_case(self):
        add_book(self.library, "Memórias Póstumas", "Machado de Assis")
        results = self.library.search(SearchTerm("MEMÓRIAS"))
        self.assertEqual(len(results), 1)

    def test_search_treats_wildcards_literally(self):
        add_book(self.library, "100% Python", "Ana")
        add_book(self.library, "Dom Casmurro", "Machado de Assis")
        results = self.library.search(SearchTerm("%"))
        self.assertEqual(len(results), 1)
        self.assertIn("100% Python", captured_display(results))

    def test_search_without_results(self):
        add_book(self.library)
        results = self.library.search(SearchTerm("tolkien"))
        self.assertEqual(len(results), 0)
        self.assertEqual(captured_display(results), "no books found\n")

    def test_most_borrowed_orders_by_count_then_title(self):
        first = add_book(self.library, "Zulu", "Author")
        second = add_book(self.library, "Alpha", "Author")
        third = add_book(self.library, "Beta", "Author")
        for book_identifier in (first, second, third):
            self.library.loan(book_identifier, self.member_identifier)
            self.library.return_book(book_identifier)
        self.library.loan(first, self.member_identifier)
        report = self.library.most_borrowed()
        lines = captured_display(report).splitlines()
        self.assertEqual(lines[0], "1 Zulu - Author (2 loans)")
        self.assertEqual(lines[1], "2 Alpha - Author (1 loan)")
        self.assertEqual(lines[2], "3 Beta - Author (1 loan)")

    def test_most_borrowed_respects_limit(self):
        first = add_book(self.library, "Alpha", "Author")
        second = add_book(self.library, "Beta", "Author")
        self.library.loan(first, self.member_identifier)
        self.library.loan(second, self.member_identifier)
        report = self.library.most_borrowed(ReportLimit(1))
        self.assertEqual(len(report), 1)

    def test_most_borrowed_without_loans(self):
        add_book(self.library)
        report = self.library.most_borrowed()
        self.assertEqual(captured_display(report), "no loans recorded\n")

    def test_overdue_report_lists_open_overdue_loans_only(self):
        overdue_book = add_book(self.library, "Overdue", "Author")
        returned_book = add_book(self.library, "Returned", "Author")
        current_book = add_book(self.library, "Current", "Author")
        self.library.loan(
            overdue_book, self.member_identifier, period=LoanPeriod(7)
        )
        self.library.loan(
            returned_book, self.member_identifier, period=LoanPeriod(7)
        )
        self.library.loan(
            current_book, self.member_identifier, period=LoanPeriod(30)
        )
        self.clock.advance_days(10)
        self.library.return_book(returned_book)
        report = self.library.overdue_loans()
        text = captured_display(report)
        self.assertEqual(len(report), 1)
        self.assertIn("Overdue", text)
        self.assertIn("borrowed by Ana", text)
        self.assertIn("3 days overdue", text)
        self.assertIn("fine R$ 4.50", text)

    def test_loan_due_today_is_not_overdue(self):
        book_identifier = add_book(self.library)
        self.library.loan(
            book_identifier, self.member_identifier, period=LoanPeriod(7)
        )
        self.clock.advance_days(7)
        report = self.library.overdue_loans()
        self.assertEqual(captured_display(report), "no overdue loans\n")

    def test_availability_report_counts(self):
        first = add_book(self.library, "Alpha", "Author")
        add_book(self.library, "Beta", "Author")
        add_book(self.library, "Gamma", "Author")
        self.library.loan(first, self.member_identifier)
        report = self.library.availability_report()
        expected = "books: 3\navailable: 2\non loan: 1\n"
        self.assertEqual(captured_display(report), expected)

    def test_availability_report_when_empty(self):
        report = self.library.availability_report()
        expected = "books: 0\navailable: 0\non loan: 0\n"
        self.assertEqual(captured_display(report), expected)


class TestPersistenceAndMigration(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        directory_path = pathlib.Path(self.directory.name)
        self.database_path = str(directory_path / "library.db")

    def create_legacy_database(self, loaned_at="2026-12-01"):
        connection = sqlite3.connect(self.database_path)
        connection.executescript(LEGACY_SCHEMA)
        connection.execute(
            "INSERT INTO books(title, author) VALUES (?, ?)",
            ("Dom Casmurro", "Machado de Assis"),
        )
        connection.execute("INSERT INTO members(name) VALUES (?)", ("Ana",))
        connection.execute(
            "INSERT INTO loans(book_id, member_id, loaned_at) "
            "VALUES (?, ?, ?)",
            (1, 1, loaned_at),
        )
        connection.commit()
        connection.close()

    def test_data_persists_across_reopen(self):
        clock = ManualClock(LoanDate.from_text("2026-12-27"))
        library = Library(self.database_path, clock)
        book_identifier, member_identifier = register_book_and_member(
            library
        )
        library.loan(book_identifier, member_identifier)
        self.assertEqual(library.schema_version(), 2)
        library.close()
        reopened = Library(self.database_path, clock)
        self.assertFalse(reopened.is_available(book_identifier))
        self.assertEqual(len(reopened.list_books()), 1)
        reopened.close()

    def test_legacy_database_is_migrated_with_backfilled_due_date(self):
        self.create_legacy_database()
        clock = ManualClock(LoanDate.from_text("2026-12-20"))
        library = Library(self.database_path, clock)
        self.assertEqual(library.schema_version(), 2)
        receipt = library.return_book(BookIdentifier(1))
        expected = "returned 5 days late with fine R$ 7.50\n"
        self.assertEqual(captured_display(receipt), expected)
        library.close()

    def test_future_schema_version_is_rejected(self):
        connection = sqlite3.connect(self.database_path)
        connection.execute("PRAGMA user_version = 99")
        connection.commit()
        connection.close()
        with self.assertRaises(LibraryError):
            Library(self.database_path)

    def test_duplicate_open_loans_block_migration_until_fixed(self):
        self.create_legacy_database()
        connection = sqlite3.connect(self.database_path)
        connection.execute(
            "INSERT INTO loans(book_id, member_id, loaned_at) "
            "VALUES (?, ?, ?)",
            (1, 1, "2026-12-02"),
        )
        connection.commit()
        connection.close()
        with self.assertRaises(LibraryError):
            Library(self.database_path)
        connection = sqlite3.connect(self.database_path)
        connection.execute("DELETE FROM loans WHERE id = 2")
        connection.commit()
        connection.close()
        library = Library(self.database_path)
        self.assertEqual(library.schema_version(), 2)
        library.close()

    def test_invalid_legacy_loan_date_blocks_migration_until_fixed(self):
        self.create_legacy_database(loaned_at="not-a-date")
        with self.assertRaises(LibraryError):
            Library(self.database_path)
        connection = sqlite3.connect(self.database_path)
        connection.execute(
            "UPDATE loans SET loaned_at = ? WHERE id = 1", ("2026-12-01",)
        )
        connection.commit()
        connection.close()
        library = Library(self.database_path)
        self.assertEqual(library.schema_version(), 2)
        library.close()


class TestCommandLine(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        directory_path = pathlib.Path(self.directory.name)
        self.database_path = str(directory_path / "library.db")

    def cli(self, *arguments):
        return run_cli(["--database", self.database_path] + list(arguments))

    def test_full_loan_and_return_flow(self):
        exit_code, output, _error = self.cli(
            "add-book", "Dom Casmurro", "Machado de Assis"
        )
        self.assertEqual((exit_code, output), (0, "1\n"))
        exit_code, output, _error = self.cli("add-member", "Ana")
        self.assertEqual((exit_code, output), (0, "1\n"))
        exit_code, output, _error = run_cli(
            [
                "--database",
                self.database_path,
                "--today",
                "2026-12-27",
                "loan",
                "1",
                "1",
                "--days",
                "7",
            ]
        )
        self.assertEqual((exit_code, output), (0, "loan 1 due 2027-01-03\n"))
        exit_code, output, _error = run_cli(
            [
                "--database",
                self.database_path,
                "--today",
                "2027-01-05",
                "report",
                "overdue",
            ]
        )
        self.assertEqual(exit_code, 0)
        self.assertIn("2 days overdue", output)
        exit_code, output, _error = run_cli(
            [
                "--database",
                self.database_path,
                "--today",
                "2027-01-05",
                "return",
                "1",
            ]
        )
        expected = "returned 2 days late with fine R$ 3.00\n"
        self.assertEqual((exit_code, output), (0, expected))

    def test_search_and_reports_from_cli(self):
        self.cli("add-book", "Dom Casmurro", "Machado de Assis")
        self.cli("add-member", "Ana")
        exit_code, output, _error = self.cli("search", "machado")
        self.assertEqual(exit_code, 0)
        self.assertIn("(available)", output)
        exit_code, output, _error = self.cli("report", "availability")
        self.assertEqual(output, "books: 1\navailable: 1\non loan: 0\n")
        exit_code, output, _error = self.cli("report", "most-borrowed")
        self.assertEqual(output, "no loans recorded\n")

    def test_help_exits_with_zero(self):
        exit_code, output, error = run_cli(["--help"])
        self.assertEqual(exit_code, 0)
        self.assertIn("usage:", output)
        self.assertEqual(error, "")

    def test_usage_errors_exit_with_two_and_usage(self):
        cases = (
            [],
            ["unknown-command"],
            ["--unknown", "list-books"],
            ["--database"],
            ["--today", "2026-02-30", "list-books"],
            ["--database", self.database_path, "add-book", "Only Title"],
            ["--database", self.database_path, "loan", "one", "1"],
            ["--database", self.database_path, "add-book", " ", "Author"],
            ["--database", self.database_path, "loan", "1", "1", "--days", "0"],
            ["--database", self.database_path, "loan", "1", "1", "--due", "soon"],
            ["--database", self.database_path, "loan", "1", "1", "--weeks", "2"],
            ["--database", self.database_path, "report", "unknown"],
            ["--database", self.database_path, "report"],
            ["--database", self.database_path, "search"],
        )
        for arguments in cases:
            exit_code, _output, error = run_cli(arguments)
            self.assertEqual(exit_code, 2, arguments)
            self.assertTrue(error.startswith("error: "), arguments)
            self.assertIn("usage:", error)
            self.assertNotIn("Traceback", error)

    def test_poisoned_text_and_oversized_ids_never_traceback(self):
        exit_code, _output, error = self.cli(
            "add-book", "Evil\x1b[2J\nFAKE LINE", "Author"
        )
        self.assertEqual(exit_code, 2)
        self.assertNotIn("\x1b", error)
        self.assertNotIn("Traceback", error)
        exit_code, output, error = self.cli("list-books")
        self.assertEqual((exit_code, output), (0, "no books found\n"))
        exit_code, _output, error = run_cli(["evil\x1b[2Jcommand"])
        self.assertEqual(exit_code, 2)
        self.assertNotIn("\x1b", error)
        for identifier in ("99999999999999999999999", "9" * 5000, "--1"):
            exit_code, _output, error = self.cli("loan", identifier, "1")
            self.assertEqual(exit_code, 2, identifier)
            self.assertNotIn("Traceback", error)

    def test_largest_identifier_is_a_domain_error_not_a_crash(self):
        self.cli("add-member", "Ana")
        exit_code, _output, error = self.cli(
            "loan", "9223372036854775807", "1"
        )
        self.assertEqual(exit_code, 1)
        self.assertIn("book not found: 9223372036854775807", error)
        self.assertNotIn("Traceback", error)

    def test_domain_errors_exit_with_one_without_usage(self):
        self.cli("add-book", "Dom Casmurro", "Machado de Assis")
        exit_code, _output, error = self.cli("return", "1")
        self.assertEqual(exit_code, 1)
        self.assertEqual(error, "error: no open loan for book: 1\n")
        exit_code, _output, error = self.cli("loan", "99", "1")
        self.assertEqual(exit_code, 1)
        self.assertEqual(error, "error: book not found: 99\n")


if __name__ == "__main__":
    unittest.main()
