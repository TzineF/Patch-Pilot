"""Bundled demo: a small library-loan module with two planted bugs.

`sample_workspace/library.py` holds DEMO_BUGGY (a test checks they match).
DEMO_FIXED is a reference fix used by the --preview walkthrough and tests.
"""
from __future__ import annotations

import difflib

DEMO_FILE = "library.py"

DEMO_OBJECTIVE = (
    "Fix the failing pytest suite for library.py. Librarians report two problems: "
    "members can borrow a book that has no copies left, and search only finds titles "
    "when the capitalisation matches exactly. Fix ONLY library.py and never edit a test."
)

DEMO_BUGGY = '''"""Loans for a small community library."""

MAX_LOANS = 3
FEE_PER_DAY = 0.25
MAX_FEE = 10.00


class LoanError(Exception):
    pass


class Library:
    def __init__(self):
        self.books = {}  # isbn -> {"title": str, "copies": int}
        self.loans = {}  # member -> list of isbns

    def add_book(self, isbn, title, copies=1):
        if isbn in self.books:
            self.books[isbn]["copies"] += copies
        else:
            self.books[isbn] = {"title": title, "copies": copies}

    def available(self, isbn):
        return self.books[isbn]["copies"]

    def checkout(self, isbn, member):
        if isbn not in self.books:
            raise LoanError(f"Unknown book {isbn}")
        if self.books[isbn]["copies"] < 0:
            raise LoanError("No copies left")
        loans = self.loans.setdefault(member, [])
        if len(loans) >= MAX_LOANS:
            raise LoanError("Loan limit reached")
        self.books[isbn]["copies"] -= 1
        loans.append(isbn)

    def return_book(self, isbn, member):
        loans = self.loans.get(member, [])
        if isbn not in loans:
            raise LoanError(f"{member} has not borrowed {isbn}")
        loans.remove(isbn)
        self.books[isbn]["copies"] += 1

    def late_fee(self, days_late):
        if days_late <= 0:
            return 0.0
        return round(min(days_late * FEE_PER_DAY, MAX_FEE), 2)

    def search(self, query):
        return sorted(
            book["title"] for book in self.books.values() if query in book["title"]
        )
'''

DEMO_FIXED = '''"""Loans for a small community library."""

MAX_LOANS = 3
FEE_PER_DAY = 0.25
MAX_FEE = 10.00


class LoanError(Exception):
    pass


class Library:
    def __init__(self):
        self.books = {}  # isbn -> {"title": str, "copies": int}
        self.loans = {}  # member -> list of isbns

    def add_book(self, isbn, title, copies=1):
        if isbn in self.books:
            self.books[isbn]["copies"] += copies
        else:
            self.books[isbn] = {"title": title, "copies": copies}

    def available(self, isbn):
        return self.books[isbn]["copies"]

    def checkout(self, isbn, member):
        if isbn not in self.books:
            raise LoanError(f"Unknown book {isbn}")
        if self.books[isbn]["copies"] <= 0:
            raise LoanError("No copies left")
        loans = self.loans.setdefault(member, [])
        if len(loans) >= MAX_LOANS:
            raise LoanError("Loan limit reached")
        self.books[isbn]["copies"] -= 1
        loans.append(isbn)

    def return_book(self, isbn, member):
        loans = self.loans.get(member, [])
        if isbn not in loans:
            raise LoanError(f"{member} has not borrowed {isbn}")
        loans.remove(isbn)
        self.books[isbn]["copies"] += 1

    def late_fee(self, days_late):
        if days_late <= 0:
            return 0.0
        return round(min(days_late * FEE_PER_DAY, MAX_FEE), 2)

    def search(self, query):
        needle = query.lower()
        return sorted(
            book["title"] for book in self.books.values() if needle in book["title"].lower()
        )
'''

DEMO_DIFF = "".join(
    difflib.unified_diff(
        DEMO_BUGGY.splitlines(keepends=True),
        DEMO_FIXED.splitlines(keepends=True),
        fromfile=f"a/{DEMO_FILE}",
        tofile=f"b/{DEMO_FILE}",
    )
)
