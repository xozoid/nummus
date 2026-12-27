"""Checks that transaction splits add up to the parent amount."""

from __future__ import annotations

import datetime
from typing import override

from sqlalchemy import func

from nummus import sql
from nummus.health_checks.base import HealthCheck
from nummus.models.account import Account
from nummus.models.currency import CURRENCY_FORMATS
from nummus.models.transaction import Transaction, TransactionSplit


class UnbalancedSplits(HealthCheck):
    """Checks that transaction splits add up to the parent amount."""

    _DESC = "The sum of each transaction's splits should equal its amount."
    _SEVERE = True

    @override
    def test(self) -> None:
        accounts = sql.to_dict_tuple(
            Account.query(Account.id_, Account.name, Account.currency),
        )
        # Include transactions without splits, whose split total is zero.
        split_total = func.coalesce(func.sum(TransactionSplit.amount), 0)
        query = (
            Transaction.query(
                Transaction.id_,
                Transaction.date_ord,
                Transaction.account_id,
                Transaction.payee,
                Transaction.amount,
                split_total,
            )
            .outerjoin(Transaction.splits)
            .group_by(Transaction.id_)
            .having(split_total != Transaction.amount)
            .order_by(Transaction.date_ord)
        )

        issues: dict[str, str] = {}
        for t_id, date_ord, acct_id, payee, amount, total in sql.yield_(query):
            date = datetime.date.fromordinal(date_ord)
            name, currency = accounts[acct_id]
            cf = CURRENCY_FORMATS[currency]
            if round(total, cf.precision) == round(amount, cf.precision):
                # Show the stored precision when currency rounding hides the difference.
                cf = cf._replace(precision=6)
            issues[Transaction.id_to_uri(t_id)] = (
                f"{date} - {name}: {payee or '[blank]'} "
                f"has splits totaling {cf(total)}, expected {cf(amount)}"
            )

        self._commit_issues(issues)
