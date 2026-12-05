import calendar
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import (
    EyeglassFrame,
    EyeglassOrder,
    Payment,
    StockMovement,
    WarrantyClaim,
)
from .notifications import send_pickup_alerts


def _add_months(start_date: date, months: int) -> date:
    month_idx = start_date.month - 1 + months
    year = start_date.year + month_idx // 12
    month = month_idx % 12 + 1
    day = min(start_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


class InsufficientStockError(ValidationError):
    """Raised when attempting to reserve an eyeglass frame with zero available stock."""


class InvalidStatusTransitionError(ValidationError):
    """Raised when an order status transition violates lab workflow rules."""


ALLOWED_TRANSITIONS = {
    EyeglassOrder.Status.IN_PROGRESS: {
        EyeglassOrder.Status.READY_TO_CLAIM,
        EyeglassOrder.Status.CANCELLED,
    },
    EyeglassOrder.Status.READY_TO_CLAIM: {
        EyeglassOrder.Status.CLAIMED,
        EyeglassOrder.Status.CANCELLED,
    },
    EyeglassOrder.Status.CLAIMED: set(),
    EyeglassOrder.Status.CANCELLED: set(),
}


def generate_receipt_number() -> str:
    """Generate sequential clinic receipt numbers like OPT-2026-0001."""
    year = timezone.localdate().year
    prefix = f'OPT-{year}-'
    last_order = (
        EyeglassOrder.objects.filter(receipt_number__startswith=prefix)
        .order_by('-receipt_number')
        .first()
    )
    next_seq = 1
    if last_order:
        try:
            next_seq = int(last_order.receipt_number.split('-')[-1]) + 1
        except (ValueError, IndexError):
            next_seq = EyeglassOrder.objects.count() + 1
    return f'{prefix}{next_seq:04d}'


@transaction.atomic
def create_eyeglass_order(
    *,
    patient,
    prescription=None,
    frame=None,
    lens_type: str,
    lab_name: str = 'Main Optical Lab',
    frame_price: Decimal | None = None,
    lens_price: Decimal = Decimal('0.00'),
    discount_amount: Decimal = Decimal('0.00'),
    expected_pickup_date=None,
    warranty_months: int = 6,
    warranty_coverage: str = 'Frame defects, hinge/nosepad repair & lens coating',
    notes: str = '',
    down_payment: Decimal = Decimal('0.00'),
    payment_method: str = Payment.Method.CASH,
    payment_reference: str = '',
    actor=None,
) -> EyeglassOrder:
    """Create a custom eyeglass order, atomically locking frame stock if selected."""
    locked_frame = None
    resolved_frame_price = frame_price if frame_price is not None else Decimal('0.00')

    if frame is not None:
        locked_frame = EyeglassFrame.objects.select_for_update().get(pk=frame.pk)
        if not locked_frame.is_active:
            raise InsufficientStockError(
                f'Frame "{locked_frame}" is archived and cannot be reserved.'
            )
        if locked_frame.available_quantity < 1:
            raise InsufficientStockError(
                f'Frame "{locked_frame}" has 0 available stock (already reserved or sold).'
            )
        locked_frame.available_quantity -= 1
        locked_frame.reserved_quantity += 1
        locked_frame.save(update_fields=['available_quantity', 'reserved_quantity', 'updated_at'])
        if frame_price is None:
            resolved_frame_price = locked_frame.unit_price

    order = EyeglassOrder(
        receipt_number=generate_receipt_number(),
        patient=patient,
        prescription=prescription,
        frame=locked_frame,
        frame_locked=locked_frame is not None,
        lens_type=lens_type,
        lab_name=lab_name or 'Main Optical Lab',
        status=EyeglassOrder.Status.IN_PROGRESS,
        frame_price=resolved_frame_price,
        lens_price=lens_price,
        discount_amount=discount_amount,
        expected_pickup_date=expected_pickup_date,
        warranty_months=warranty_months,
        warranty_coverage=warranty_coverage,
        notes=notes,
        created_by=actor if actor and actor.is_authenticated else None,
    )
    order.recalculate_total()
    order.save()

    if locked_frame is not None:
        StockMovement.objects.create(
            frame=locked_frame,
            movement_type=StockMovement.MovementType.RESERVE,
            quantity_delta=-1,
            note=f'Locked for order {order.receipt_number}',
            created_by=actor if actor and actor.is_authenticated else None,
        )

    if down_payment and down_payment > Decimal('0.00'):
        if down_payment > order.total_amount:
            raise ValidationError('Down payment cannot exceed the total order amount.')
        Payment.objects.create(
            order=order,
            amount=down_payment,
            payment_type=(
                Payment.PaymentType.FINAL
                if down_payment == order.total_amount
                else Payment.PaymentType.DOWN_PAYMENT
            ),
            method=payment_method,
            reference_note=payment_reference or 'Initial down payment',
            recorded_by=actor if actor and actor.is_authenticated else None,
        )

    return order


@transaction.atomic
def advance_order_status(
    order: EyeglassOrder,
    new_status: str,
    *,
    actor=None,
) -> tuple[EyeglassOrder, list]:
    """Transition an order across lab stages, update frame stock locks, and trigger pickup alerts."""
    locked_order = EyeglassOrder.objects.select_for_update().get(pk=order.pk)

    if new_status == locked_order.status:
        return locked_order, []

    allowed = ALLOWED_TRANSITIONS.get(locked_order.status, set())
    if new_status not in allowed:
        raise InvalidStatusTransitionError(
            f'Cannot change status from {locked_order.get_status_display()} to {new_status}.'
        )

    now = timezone.now()
    locked_order.status = new_status

    if new_status == EyeglassOrder.Status.READY_TO_CLAIM:
        locked_order.ready_to_claim_at = now
    elif new_status == EyeglassOrder.Status.CLAIMED:
        if not locked_order.ready_to_claim_at:
            locked_order.ready_to_claim_at = now
        locked_order.claimed_at = now
        if locked_order.warranty_months > 0 and not locked_order.warranty_expires_at:
            locked_order.warranty_expires_at = _add_months(
                timezone.localdate(), locked_order.warranty_months
            )
        if locked_order.frame_id and locked_order.frame_locked:
            frame = EyeglassFrame.objects.select_for_update().get(pk=locked_order.frame_id)
            if frame.reserved_quantity > 0:
                frame.reserved_quantity -= 1
                frame.save(update_fields=['reserved_quantity', 'updated_at'])
            locked_order.frame_locked = False
            StockMovement.objects.create(
                frame=frame,
                movement_type=StockMovement.MovementType.CLAIMED_DEDUCT,
                quantity_delta=0,
                note=f'Finalized & claimed for order {locked_order.receipt_number}',
                created_by=actor if actor and actor.is_authenticated else None,
            )
    elif new_status == EyeglassOrder.Status.CANCELLED:
        if locked_order.frame_id and locked_order.frame_locked:
            frame = EyeglassFrame.objects.select_for_update().get(pk=locked_order.frame_id)
            if frame.reserved_quantity > 0:
                frame.reserved_quantity -= 1
            frame.available_quantity += 1
            frame.save(update_fields=['available_quantity', 'reserved_quantity', 'updated_at'])
            locked_order.frame_locked = False
            StockMovement.objects.create(
                frame=frame,
                movement_type=StockMovement.MovementType.RELEASE,
                quantity_delta=1,
                note=f'Released from cancelled order {locked_order.receipt_number}',
                created_by=actor if actor and actor.is_authenticated else None,
            )

    locked_order.save()

    notifications = []
    if new_status == EyeglassOrder.Status.READY_TO_CLAIM:
        notifications = send_pickup_alerts(locked_order)

    return locked_order, notifications


@transaction.atomic
def record_payment(
    order: EyeglassOrder,
    *,
    amount: Decimal,
    payment_type: str,
    method: str,
    reference_note: str = '',
    actor=None,
) -> Payment:
    """Record a payment against an order, ensuring total paid does not exceed total amount."""
    locked_order = EyeglassOrder.objects.select_for_update().get(pk=order.pk)
    if locked_order.status == EyeglassOrder.Status.CANCELLED:
        raise ValidationError('Cannot record a payment on a cancelled order.')

    remaining = locked_order.remaining_balance
    if amount <= Decimal('0.00'):
        raise ValidationError('Payment amount must be greater than zero.')
    if amount > remaining:
        raise ValidationError(
            f'Payment ({amount:.2f}) exceeds remaining balance ({remaining:.2f}).'
        )

    return Payment.objects.create(
        order=locked_order,
        amount=amount,
        payment_type=payment_type,
        method=method,
        reference_note=reference_note,
        recorded_by=actor if actor and actor.is_authenticated else None,
    )


@transaction.atomic
def restock_frame(
    frame: EyeglassFrame,
    *,
    quantity: int,
    note: str = '',
    actor=None,
) -> EyeglassFrame:
    """Add stock units to an eyeglass frame and log the movement."""
    if quantity <= 0:
        raise ValidationError('Restock quantity must be at least 1.')
    locked_frame = EyeglassFrame.objects.select_for_update().get(pk=frame.pk)
    locked_frame.available_quantity += quantity
    locked_frame.save(update_fields=['available_quantity', 'updated_at'])
    StockMovement.objects.create(
        frame=locked_frame,
        movement_type=StockMovement.MovementType.RESTOCK,
        quantity_delta=quantity,
        note=note or f'Restocked +{quantity} units',
        created_by=actor if actor and actor.is_authenticated else None,
    )
    return locked_frame


@transaction.atomic
def create_warranty_claim(
    order: EyeglassOrder,
    *,
    issue_description: str,
    resolution_action: str,
    staff_notes: str = '',
    actor=None,
) -> WarrantyClaim:
    """Log a glasses repair, adjustment, or replacement claim on an order."""
    if order.status == EyeglassOrder.Status.CANCELLED:
        raise ValidationError('Cannot log a warranty claim on a cancelled order.')
    status = (
        WarrantyClaim.ClaimStatus.REJECTED
        if resolution_action == WarrantyClaim.Resolution.OUT_OF_COVERAGE
        else WarrantyClaim.ClaimStatus.OPEN
    )
    return WarrantyClaim.objects.create(
        order=order,
        issue_description=issue_description,
        resolution_action=resolution_action,
        status=status,
        staff_notes=staff_notes,
        recorded_by=actor if actor and actor.is_authenticated else None,
    )


@transaction.atomic
def resolve_warranty_claim(claim: WarrantyClaim) -> WarrantyClaim:
    """Mark an open warranty repair or replacement claim as resolved."""
    claim.status = WarrantyClaim.ClaimStatus.RESOLVED
    claim.resolved_date = timezone.localdate()
    claim.save(update_fields=['status', 'resolved_date'])
    return claim
