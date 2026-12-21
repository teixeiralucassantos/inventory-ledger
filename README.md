# inventory-ledger

Inventory stock control built on an auditable, append-only ledger of
movements - the balance for a SKU is always *derived* by summing its
history, never stored as a separate field that could drift out of sync
with it.

## Decisions worth knowing

- **No stored balance, ever.** `Ledger.balance(sku)` sums every movement
  for that SKU on every call. This is slower than maintaining a running
  total, but it means there is only one source of truth: a bug that
  corrupts a cached balance simply cannot exist, because there is no
  cached balance.
- **`issue()` refuses to drive a SKU negative** unless `allow_negative`
  is explicitly passed, checked against the balance *before* the
  movement is appended - a failed `issue()` leaves no trace in the
  ledger at all, not a half-recorded movement.
- **`adjust()` is the one operation allowed to go negative or record an
  arbitrary correction**, and it requires a non-empty `reason` - an
  adjustment with no explanation is exactly what an audit trail exists to
  prevent, so the API itself refuses to create one.
- **A `reference` (PO number, order number) can only be used once per
  SKU**, across every movement kind (receipt, issue, or adjustment). This
  catches the classic double-fulfillment bug - the same order shipped
  twice - by rejecting the second `issue()` outright rather than letting
  it silently double-deduct stock.
- **`balance_as_of()` tie-breaks by insertion order (`seq`), not by
  timestamp alone.** A backdated movement recorded after the fact still
  lands correctly between the movements that actually came before and
  after it in time, and two movements sharing an identical timestamp
  never get silently reordered by an unstable sort.
- **Quantities are plain `int`, with `bool` explicitly rejected** despite
  `isinstance(True, int)` being `True` in Python - `receive("A", True)`
  is refused, not silently treated as `receive("A", 1)`.

## Usage

```python
from inventory_ledger import Ledger, InsufficientStockError

ledger = Ledger()
ledger.receive("WIDGET-1", 500, reason="PO receipt", reference="PO-1001")
ledger.issue("WIDGET-1", 120, reason="order #555", reference="ORD-555")
ledger.adjust("WIDGET-1", -15, reason="water damage, bin 4")

ledger.balance("WIDGET-1")          # 365
ledger.history("WIDGET-1")          # every movement, in order
ledger.all_balances()               # {"WIDGET-1": 365}

try:
    ledger.issue("WIDGET-1", 120, reference="ORD-555")  # same order again
except Exception as e:
    print(e)  # DuplicateReferenceError
```

## Tests

`pytest` (27 tests) plus an end-to-end demo simulating a warehouse month:
two PO receipts, a sale, an accidental duplicate shipment of the same
order, a damage write-off, a refused oversell, and an end-of-month cycle
count - then reconstructing the mid-month balance and confirming it
excludes the later cycle-count adjustment.

- `test_failed_issue_does_not_record_a_movement` is the direct regression
  coverage for the insufficient-stock check happening *before* the
  append: a refused `issue()` must not leave any trace in the ledger.
- `test_backdated_entry_recorded_later_is_still_included_correctly`
  covers the `seq`-vs-timestamp ordering decision directly, recording a
  backdated movement second and confirming `balance_as_of()` still
  places its effect at the right point in time.
- `test_bool_is_rejected_even_though_it_is_an_int_subclass` guards the
  `isinstance(True, int)` gotcha explicitly.

## Known limitations

- Not thread-safe: the insufficient-stock check in `issue()` reads the
  balance and then appends in two separate steps, with no locking, so
  concurrent callers issuing against the same SKU at the same time could
  both pass the check against a balance the other has since consumed.
  Safe for a single caller issuing in sequence, which is the intended use.
- No persistence - the ledger lives in memory for the process; saving
  and reloading a ledger's movements is left to the caller.
- No support for reserving stock ahead of an issue (a "pending" state
  between receiving and shipping) - only completed movements exist.
