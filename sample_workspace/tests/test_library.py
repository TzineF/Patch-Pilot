import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from library import MAX_FEE, LoanError, Library


@pytest.fixture
def lib():
    library = Library()
    library.add_book("111", "The Hobbit", copies=1)
    library.add_book("222", "Dune", copies=5)
    library.add_book("333", "Dune Messiah", copies=2)
    return library


# --- basics -----------------------------------------------------------------------

def test_checkout_reduces_available_copies(lib):
    lib.checkout("222", "ana")
    assert lib.available("222") == 4
    assert lib.loans["ana"] == ["222"]


def test_return_restores_copy(lib):
    lib.checkout("222", "ana")
    lib.return_book("222", "ana")
    assert lib.available("222") == 5
    assert lib.loans["ana"] == []


def test_short_late_fee(lib):
    assert lib.late_fee(0) == 0.0
    assert lib.late_fee(4) == 1.00


# --- loan rules, fees and search -----------------------------------------------

def test_cannot_borrow_when_no_copies_left(lib):
    lib.checkout("111", "ana")
    with pytest.raises(LoanError):
        lib.checkout("111", "ben")
    assert lib.available("111") == 0


def test_loan_limit_is_three(lib):
    lib.checkout("222", "ana")
    lib.checkout("222", "ana")
    lib.checkout("333", "ana")
    with pytest.raises(LoanError):
        lib.checkout("333", "ana")
    assert len(lib.loans["ana"]) == 3


def test_returning_unborrowed_book_is_rejected(lib):
    with pytest.raises(LoanError):
        lib.return_book("222", "ana")
    assert lib.available("222") == 5


def test_late_fee_is_capped(lib):
    assert lib.late_fee(365) == MAX_FEE


def test_search_ignores_case(lib):
    assert lib.search("dune") == ["Dune", "Dune Messiah"]
    assert lib.search("HOBBIT") == ["The Hobbit"]
