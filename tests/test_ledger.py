from datetime import datetime

import pytest

from inventory_ledger import (
    DuplicateReferenceError,
    InsufficientStockError,
    Ledger,
    LedgerError,
    MovementKind,
)


class TestReceiveAndIssue:
    def test_receive_increases_balance(self):
        ledger = Ledger()
        ledger.receive("A", 100)
        assert ledger.balance("A") == 100

    def test_issue_decreases_balance(self):
        ledger = Ledger()
        ledger.receive("A", 100)
        ledger.issue("A", 30)
        assert ledger.balance("A") == 70

    def test_multiple_skus_are_independent(self):
        ledger = Ledger()
        ledger.receive("A", 10)
        ledger.receive("B", 5)
        assert ledger.balance("A") == 10
        assert ledger.balance("B") == 5

    def test_unknown_sku_has_zero_balance(self):
        assert Ledger().balance("NEVER-SEEN") == 0

    def test_receive_requires_positive_quantity(self):
        with pytest.raises(LedgerError, match="positive"):
            Ledger().receive("A", 0)
        with pytest.raises(LedgerError, match="positive"):
            Ledger().receive("A", -1)

    def test_receive_requires_int_quantity(self):
        with pytest.raises(LedgerError, match="int"):
            Ledger().receive("A", 1.5)

    def test_bool_is_rejected_even_though_it_is_an_int_subclass(self):
        with pytest.raises(LedgerError, match="int"):
            Ledger().receive("A", True)

    def test_sku_is_required(self):
        with pytest.raises(LedgerError, match="sku"):
            Ledger().receive("", 10)


class TestInsufficientStock:
    def test_issue_more_than_available_is_refused(self):
        ledger = Ledger()
        ledger.receive("A", 10)
        with pytest.raises(InsufficientStockError):
            ledger.issue("A", 11)

    def test_issue_exactly_the_full_balance_is_allowed(self):
        ledger = Ledger()
        ledger.receive("A", 10)
        ledger.issue("A", 10)
        assert ledger.balance("A") == 0

    def test_allow_negative_bypasses_the_check(self):
        ledger = Ledger()
        ledger.receive("A", 10)
        ledger.issue("A", 50, allow_negative=True)
        assert ledger.balance("A") == -40

    def test_failed_issue_does_not_record_a_movement(self):
        """A refused issue must not leave a partial trace in the ledger
        - the balance check and the append are either both skipped or
        both happen, never half of one."""
        ledger = Ledger()
        ledger.receive("A", 10)
        with pytest.raises(InsufficientStockError):
            ledger.issue("A", 50)
        assert len(ledger.history("A")) == 1


class TestAdjustments:
    def test_adjustment_can_be_negative_and_go_below_zero(self):
        ledger = Ledger()
        ledger.receive("A", 5)
        ledger.adjust("A", -10, reason="cycle count correction")
        assert ledger.balance("A") == -5

    def test_adjustment_can_be_positive(self):
        ledger = Ledger()
        ledger.adjust("A", 7, reason="found extra stock")
        assert ledger.balance("A") == 7

    def test_zero_delta_adjustment_is_refused(self):
        with pytest.raises(LedgerError, match="zero"):
            Ledger().adjust("A", 0, reason="nothing changed")

    def test_adjustment_requires_a_reason(self):
        with pytest.raises(LedgerError, match="reason"):
            Ledger().adjust("A", 5, reason="")


class TestDuplicateReferences:
    def test_duplicate_reference_for_same_sku_is_refused(self):
        ledger = Ledger()
        ledger.receive("A", 10, reference="PO-1")
        with pytest.raises(DuplicateReferenceError):
            ledger.receive("A", 10, reference="PO-1")

    def test_same_reference_is_fine_across_different_skus(self):
        ledger = Ledger()
        ledger.receive("A", 10, reference="PO-1")
        ledger.receive("B", 5, reference="PO-1")  # does not raise

    def test_duplicate_reference_check_applies_across_movement_kinds(self):
        ledger = Ledger()
        ledger.receive("A", 10, reference="REF-1")
        with pytest.raises(DuplicateReferenceError):
            ledger.issue("A", 1, reference="REF-1")

    def test_no_reference_never_collides(self):
        ledger = Ledger()
        ledger.receive("A", 10)
        ledger.receive("A", 5)  # both have reference=None, no collision


class TestAsOfBalance:
    def test_only_counts_movements_at_or_before_the_timestamp(self):
        ledger = Ledger()
        ledger.receive("A", 10, timestamp=datetime(2026, 1, 1))
        ledger.receive("A", 5, timestamp=datetime(2026, 1, 5))
        assert ledger.balance_as_of("A", datetime(2026, 1, 3)) == 10
        assert ledger.balance_as_of("A", datetime(2026, 1, 5)) == 15

    def test_backdated_entry_recorded_later_is_still_included_correctly(self):
        """A movement is appended in call order, but its effect on an
        as-of balance must be ordered by its own timestamp, not by when
        it happened to be recorded in the ledger."""
        ledger = Ledger()
        ledger.receive("A", 10, timestamp=datetime(2026, 1, 10))
        # Recorded second, but backdated to before the first movement.
        ledger.receive("A", 3, timestamp=datetime(2026, 1, 1))
        assert ledger.balance_as_of("A", datetime(2026, 1, 1)) == 3
        assert ledger.balance_as_of("A", datetime(2026, 1, 10)) == 13

    def test_as_of_before_any_movement_is_zero(self):
        ledger = Ledger()
        ledger.receive("A", 10, timestamp=datetime(2026, 1, 10))
        assert ledger.balance_as_of("A", datetime(2026, 1, 1)) == 0


class TestHistoryAndAllBalances:
    def test_history_contains_only_that_sku_in_order(self):
        ledger = Ledger()
        ledger.receive("A", 10)
        ledger.receive("B", 5)
        ledger.issue("A", 2)
        history = ledger.history("A")
        assert [m.sku for m in history] == ["A", "A"]
        assert [m.seq for m in history] == [0, 2]

    def test_all_balances_reflects_every_sku(self):
        ledger = Ledger()
        ledger.receive("A", 10)
        ledger.receive("B", 5)
        ledger.issue("A", 3)
        assert ledger.all_balances() == {"A": 7, "B": 5}

    def test_movements_are_frozen_and_the_ledger_is_append_only(self):
        ledger = Ledger()
        movement = ledger.receive("A", 10)
        with pytest.raises(Exception):
            movement.delta = 999  # frozen dataclass refuses mutation

    def test_movement_kind_is_recorded_correctly(self):
        ledger = Ledger()
        receipt = ledger.receive("A", 10)
        issue = ledger.issue("A", 1)
        adjustment = ledger.adjust("A", 1, reason="x")
        assert receipt.kind == MovementKind.RECEIPT
        assert issue.kind == MovementKind.ISSUE
        assert adjustment.kind == MovementKind.ADJUSTMENT
        assert issue.delta == -1
