from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

import pytest

from nummus.health_checks.unbalanced_splits import UnbalancedSplits
from nummus.models.health_checks import HealthCheckIssue
from nummus.models.transaction import Transaction, TransactionSplit

if TYPE_CHECKING:
    from sqlalchemy import orm

    from nummus.models.account import Account


def test_empty() -> None:
    c = UnbalancedSplits()
    c.test()
    assert c.issues == {}


def test_mismatch_and_correction(
    session: orm.Session,
    account: Account,
    transactions: list[Transaction],
) -> None:
    txn = transactions[0]
    with session.begin_nested():
        first = txn.splits[0]
        first.amount = Decimal("110.25")
        second = TransactionSplit.create(
            parent=txn,
            amount=Decimal("-10.26"),
            category_id=first.category_id,
        )

    c = UnbalancedSplits()
    c.test()
    issue = HealthCheckIssue.one()
    assert issue.check == c.name()
    assert issue.value == txn.uri
    assert c.issues == {
        issue.uri: (
            f"{txn.date} - {account.name}: {txn.payee} "
            "has splits totaling $99.99, expected $100.00"
        ),
    }

    with session.begin_nested():
        second.amount = Decimal("-10.25")
    c.test()
    assert c.issues == {}
    assert HealthCheckIssue.count() == 0


def test_missing_splits(
    session: orm.Session,
    account: Account,
    transactions: list[Transaction],
) -> None:
    with session.begin_nested():
        txn = Transaction.create(
            account_id=account.id_,
            date=transactions[0].date,
            amount=Decimal(-15),
            statement="Missing splits",
        )

    c = UnbalancedSplits()
    c.test()
    issue = HealthCheckIssue.one()
    assert issue.value == txn.uri
    assert c.issues == {
        issue.uri: (
            f"{txn.date} - {account.name}: [blank] "
            "has splits totaling $0.00, expected -$15.00"
        ),
    }


@pytest.mark.parametrize(
    ("amount", "split_amount", "expected"),
    [
        ("100", "99.999999", "$99.999999, expected $100.000000"),
        ("0", "-0.000001", "-$0.000001, expected $0.000000"),
    ],
)
def test_sub_cent_difference(
    session: orm.Session,
    transactions: list[Transaction],
    amount: str,
    split_amount: str,
    expected: str,
) -> None:
    with session.begin_nested():
        txn = transactions[0]
        txn.amount = Decimal(amount)
        txn.splits[0].amount = Decimal(split_amount)

    c = UnbalancedSplits()
    c.test()
    assert expected in HealthCheckIssue.one().msg
