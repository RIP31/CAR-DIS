"""Reservation state machine and its effect on inventory.

Stock model
-----------
A reservation *holds* stock in every state except ``CANCELLED`` and
``REJECTED``. ``DELIVERED`` keeps holding it: the unit has left the lot.

For a transition ``old -> new``:

* holds(old) and not holds(new)  -> release ``quantity`` units back to stock
* not holds(old) and holds(new)  -> reserve ``quantity`` units again (may fail
  with 409 if the vehicle is no longer available)
* otherwise                      -> stock unchanged

Transitions
-----------
* Active (stock-holding, not delivered) states may move to any other active
  state - dealers sometimes need to step back (e.g. re-verify documents) -
  or to ``CANCELLED`` / ``REJECTED``.
* ``DELIVERED`` is terminal.
* ``CANCELLED`` / ``REJECTED`` may only be *reopened* into the early review
  states (``RESERVATION_SUBMITTED``, ``DEALER_REVIEWING``, ``CONFIRMED``),
  which re-reserves stock. They cannot jump straight to payment/delivery and
  cannot switch between each other.
* Repeating the current state is an idempotent no-op for stock.

Customers may cancel their own reservation only before payment is received.
"""

from __future__ import annotations

from app.models.purchase import PurchaseStatus as S

RELEASED_STATES = frozenset({S.CANCELLED, S.REJECTED})
TERMINAL_STATES = frozenset({S.DELIVERED})
ACTIVE_STATES = frozenset(set(S) - RELEASED_STATES - TERMINAL_STATES)
REOPEN_TARGETS = frozenset({S.RESERVATION_SUBMITTED, S.DEALER_REVIEWING, S.CONFIRMED})
CUSTOMER_CANCELLABLE = frozenset(
    {
        S.RESERVATION_SUBMITTED,
        S.DEALER_REVIEWING,
        S.CONFIRMED,
        S.DOCUMENTS_VERIFICATION,
        S.FINANCE_APPROVAL,
        S.PAYMENT_PENDING,
    }
)

# The canonical 11-stage order (used for display and documentation).
ORDERED_STAGES: tuple[S, ...] = (
    S.RESERVATION_SUBMITTED,
    S.DEALER_REVIEWING,
    S.CONFIRMED,
    S.DOCUMENTS_VERIFICATION,
    S.FINANCE_APPROVAL,
    S.PAYMENT_PENDING,
    S.PAYMENT_RECEIVED,
    S.READY_FOR_DELIVERY,
    S.DELIVERED,
    S.CANCELLED,
    S.REJECTED,
)


class InvalidTransitionError(Exception):
    def __init__(self, current: S, target: S) -> None:
        super().__init__(f"Cannot change reservation status from '{current.value}' to '{target.value}'")
        self.current = current
        self.target = target


def holds_stock(status: S) -> bool:
    return status not in RELEASED_STATES


def allowed_targets(current: S) -> frozenset[S]:
    if current in TERMINAL_STATES:
        return frozenset({current})
    if current in RELEASED_STATES:
        return REOPEN_TARGETS | {current}
    return frozenset(set(S) - {current}) | {current}


def validate_transition(current: S, target: S) -> None:
    if target not in allowed_targets(current):
        raise InvalidTransitionError(current, target)


def stock_delta(current: S, target: S, quantity: int) -> int:
    """Units to add to vehicle stock (+release / -reserve / 0)."""
    if holds_stock(current) and not holds_stock(target):
        return quantity
    if not holds_stock(current) and holds_stock(target):
        return -quantity
    return 0
