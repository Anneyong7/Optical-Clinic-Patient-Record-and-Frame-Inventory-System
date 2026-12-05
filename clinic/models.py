from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone


class Patient(models.Model):
    """Patient profile replacing physical clinic index cards."""

    patient_code = models.CharField(
        max_length=20,
        unique=True,
        blank=True,
        help_text='Auto-generated if left blank (e.g., PAT-0001).',
    )
    full_name = models.CharField(max_length=150, db_index=True)
    phone = models.CharField(max_length=30, db_index=True)
    email = models.EmailField(blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    address = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['full_name', '-created_at']

    def __str__(self) -> str:
        return f'{self.full_name} ({self.patient_code})' if self.patient_code else self.full_name

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        super().save(*args, **kwargs)
        if is_new and not self.patient_code:
            self.patient_code = f'PAT-{self.pk:04d}'
            super().save(update_fields=['patient_code'])

    @property
    def latest_prescription(self):
        return self.prescriptions.order_by('-exam_date', '-created_at').first()

    @property
    def masked_name(self) -> str:
        parts = self.full_name.split()
        if not parts:
            return 'Client'
        if len(parts) == 1:
            return f'{parts[0][0]}***'
        return f'{parts[0][0]}*** {parts[-1][0]}***'


class Prescription(models.Model):
    """Digital eye exam grade record (Sphere, Cylinder, Axis for OD/OS)."""

    patient = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE,
        related_name='prescriptions',
    )
    exam_date = models.DateField(default=timezone.localdate)
    optometrist_name = models.CharField(max_length=120)

    # Right Eye (OD)
    od_sphere = models.DecimalField(
        'OD Sphere (SPH)',
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    od_cylinder = models.DecimalField(
        'OD Cylinder (CYL)',
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    od_axis = models.PositiveSmallIntegerField(
        'OD Axis',
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(180)],
    )
    od_add = models.DecimalField(
        'OD Add',
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
    )

    # Left Eye (OS)
    os_sphere = models.DecimalField(
        'OS Sphere (SPH)',
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    os_cylinder = models.DecimalField(
        'OS Cylinder (CYL)',
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    os_axis = models.PositiveSmallIntegerField(
        'OS Axis',
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(180)],
    )
    os_add = models.DecimalField(
        'OS Add',
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
    )

    pupillary_distance = models.DecimalField(
        'PD (mm)',
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
    )
    lens_recommendation = models.CharField(max_length=150, blank=True)
    clinical_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-exam_date', '-created_at']

    def __str__(self) -> str:
        return f'{self.patient.full_name} — {self.exam_date:%Y-%m-%d}'

    @staticmethod
    def _fmt_diopter(value: Decimal | None) -> str:
        if value is None:
            return '—'
        if value > 0:
            return f'+{value:.2f}'
        return f'{value:.2f}'

    @property
    def od_summary(self) -> str:
        axis = f'{self.od_axis}°' if self.od_axis is not None else '—'
        return f'SPH {self._fmt_diopter(self.od_sphere)} | CYL {self._fmt_diopter(self.od_cylinder)} | AXIS {axis}'

    @property
    def os_summary(self) -> str:
        axis = f'{self.os_axis}°' if self.os_axis is not None else '—'
        return f'SPH {self._fmt_diopter(self.os_sphere)} | CYL {self._fmt_diopter(self.os_cylinder)} | AXIS {axis}'


class EyeglassFrame(models.Model):
    """Single-branch eyeglass frame stock with available vs reserved locking."""

    class FrameType(models.TextChoices):
        FULL_RIM = 'full_rim', 'Full-Rim'
        HALF_RIM = 'half_rim', 'Half-Rim'
        RIMLESS = 'rimless', 'Rimless'
        SUNGLASSES = 'sunglasses', 'Prescription Sunglasses'

    sku = models.CharField('SKU / Code', max_length=40, unique=True)
    brand = models.CharField(max_length=80, db_index=True)
    model_name = models.CharField(max_length=100)
    color = models.CharField(max_length=60)
    frame_type = models.CharField(
        max_length=20,
        choices=FrameType.choices,
        default=FrameType.FULL_RIM,
    )
    material = models.CharField(max_length=60, blank=True)
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    available_quantity = models.PositiveIntegerField(
        default=0,
        help_text='Unreserved frames available for new orders.',
    )
    reserved_quantity = models.PositiveIntegerField(
        default=0,
        help_text='Frames currently locked for active lab/pickup orders.',
    )
    low_stock_threshold = models.PositiveIntegerField(default=3)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['brand', 'model_name']

    def __str__(self) -> str:
        return f'{self.brand} {self.model_name} ({self.color}) [{self.sku}]'

    @property
    def physical_quantity(self) -> int:
        return self.available_quantity + self.reserved_quantity

    @property
    def is_low_stock(self) -> bool:
        return self.is_active and self.available_quantity <= self.low_stock_threshold

    @property
    def is_out_of_stock(self) -> bool:
        return self.available_quantity == 0


class StockMovement(models.Model):
    """Audit trail of every frame stock reservation, release, restock, and deduction."""

    class MovementType(models.TextChoices):
        RESTOCK = 'restock', 'Restock (+)'
        RESERVE = 'reserve', 'Reserved for Order'
        RELEASE = 'release', 'Released from Cancelled Order'
        CLAIMED_DEDUCT = 'claimed_deduct', 'Claimed & Finalized'
        ADJUSTMENT = 'adjustment', 'Manual Adjustment'

    frame = models.ForeignKey(
        EyeglassFrame,
        on_delete=models.CASCADE,
        related_name='movements',
    )
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    quantity_delta = models.IntegerField(
        help_text='Change to available stock (negative when reserved, positive when restocked/released).',
    )
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.frame.sku} | {self.get_movement_type_display()} ({self.quantity_delta:+d})'


class EyeglassOrder(models.Model):
    """Custom eyeglass order tracking lab stages, frame reservation, and balances."""

    class Status(models.TextChoices):
        IN_PROGRESS = 'in_progress', 'In Progress'
        READY_TO_CLAIM = 'ready_to_claim', 'Ready to Claim'
        CLAIMED = 'claimed', 'Claimed'
        CANCELLED = 'cancelled', 'Cancelled'

    receipt_number = models.CharField(
        max_length=30,
        unique=True,
        blank=True,
        db_index=True,
    )
    patient = models.ForeignKey(
        Patient,
        on_delete=models.PROTECT,
        related_name='orders',
    )
    prescription = models.ForeignKey(
        Prescription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='orders',
    )
    frame = models.ForeignKey(
        EyeglassFrame,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='orders',
        help_text='Leave blank if customer is reusing their own frame.',
    )
    frame_locked = models.BooleanField(
        default=False,
        help_text='True while 1 unit of the selected frame is locked in reserved stock.',
    )
    lens_type = models.CharField(max_length=150)
    lab_name = models.CharField(max_length=100, default='Main Optical Lab')
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.IN_PROGRESS,
        db_index=True,
    )
    frame_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    lens_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    discount_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    total_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    expected_pickup_date = models.DateField(null=True, blank=True)
    warranty_months = models.PositiveSmallIntegerField(
        default=6,
        help_text='Warranty duration in months starting once claimed (0 = No warranty).',
    )
    warranty_coverage = models.CharField(
        max_length=150,
        blank=True,
        default='Frame defects, hinge/nosepad repair & lens coating',
    )
    warranty_expires_at = models.DateField(null=True, blank=True)
    in_progress_at = models.DateTimeField(default=timezone.now)
    ready_to_claim_at = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.receipt_number} — {self.patient.full_name} ({self.get_status_display()})'

    def recalculate_total(self) -> Decimal:
        raw_total = self.frame_price + self.lens_price - self.discount_amount
        self.total_amount = max(Decimal('0.00'), raw_total)
        return self.total_amount

    @property
    def total_paid(self) -> Decimal:
        if hasattr(self, '_prefetched_paid'):
            return self._prefetched_paid
        agg = self.payments.aggregate(total=Sum('amount'))['total']
        return agg if agg is not None else Decimal('0.00')

    @property
    def remaining_balance(self) -> Decimal:
        return max(Decimal('0.00'), self.total_amount - self.total_paid)

    @property
    def payment_status(self) -> str:
        if self.total_amount == Decimal('0.00') or self.remaining_balance == Decimal('0.00'):
            return 'Fully Paid'
        if self.total_paid > Decimal('0.00'):
            return 'Partial Payment'
        return 'Unpaid'

    @property
    def days_waiting_pickup(self) -> int:
        if self.status != self.Status.READY_TO_CLAIM or not self.ready_to_claim_at:
            return 0
        delta = timezone.now() - self.ready_to_claim_at
        return max(0, delta.days)

    @property
    def is_unclaimed(self) -> bool:
        threshold = getattr(settings, 'CLINIC_UNCLAIMED_DAYS', 7)
        return (
            self.status == self.Status.READY_TO_CLAIM
            and self.ready_to_claim_at is not None
            and self.ready_to_claim_at <= timezone.now() - timedelta(days=threshold)
        )

    @property
    def lab_step_index(self) -> int:
        mapping = {
            self.Status.IN_PROGRESS: 1,
            self.Status.READY_TO_CLAIM: 2,
            self.Status.CLAIMED: 3,
            self.Status.CANCELLED: 0,
        }
        return mapping.get(self.status, 1)

    @property
    def is_warranty_active(self) -> bool:
        return (
            self.status != self.Status.CANCELLED
            and self.warranty_months > 0
            and self.warranty_expires_at is not None
            and timezone.localdate() <= self.warranty_expires_at
        )

    @property
    def warranty_status_label(self) -> str:
        if self.status == self.Status.CANCELLED or self.warranty_months == 0:
            return 'No Warranty'
        if self.warranty_expires_at is None:
            return f'{self.warranty_months} Months (Starts on Claim)'
        if timezone.localdate() <= self.warranty_expires_at:
            return f'Active until {self.warranty_expires_at:%b %d, %Y}'
        return f'Expired ({self.warranty_expires_at:%b %d, %Y})'


class WarrantyClaim(models.Model):
    """Tracks post-pickup repair, replacement, or adjustment claims under warranty."""

    class Resolution(models.TextChoices):
        REPAIR = 'repair', 'In-Clinic Repair / Adjustment'
        FRAME_REPLACE = 'frame_replace', 'Frame Replacement'
        LENS_REDO = 'lens_redo', 'Lens Redo / Exchange'
        OUT_OF_COVERAGE = 'out_of_coverage', 'Not Covered (Paid Repair)'

    class ClaimStatus(models.TextChoices):
        OPEN = 'open', 'Open / Repairing'
        RESOLVED = 'resolved', 'Resolved'
        REJECTED = 'rejected', 'Not Covered'

    order = models.ForeignKey(
        EyeglassOrder,
        on_delete=models.CASCADE,
        related_name='warranty_claims',
    )
    claim_date = models.DateField(default=timezone.localdate)
    issue_description = models.TextField()
    resolution_action = models.CharField(
        max_length=20,
        choices=Resolution.choices,
        default=Resolution.REPAIR,
    )
    status = models.CharField(
        max_length=20,
        choices=ClaimStatus.choices,
        default=ClaimStatus.OPEN,
    )
    resolved_date = models.DateField(null=True, blank=True)
    staff_notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-claim_date', '-created_at']

    def __str__(self) -> str:
        return f'{self.order.receipt_number} | {self.get_resolution_action_display()} ({self.get_status_display()})'


class Payment(models.Model):
    """In-clinic down payments, partial payments, and final pickup settlements."""

    class PaymentType(models.TextChoices):
        DOWN_PAYMENT = 'down_payment', 'Down Payment'
        PARTIAL = 'partial', 'Partial Payment'
        FINAL = 'final', 'Final / Pickup Payment'

    class Method(models.TextChoices):
        CASH = 'cash', 'Cash'
        GCASH = 'gcash', 'GCash / Maya (In-Clinic)'
        CARD = 'card', 'Card Terminal'
        BANK = 'bank', 'Bank Transfer'

    order = models.ForeignKey(
        EyeglassOrder,
        on_delete=models.CASCADE,
        related_name='payments',
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    payment_type = models.CharField(
        max_length=20,
        choices=PaymentType.choices,
        default=PaymentType.DOWN_PAYMENT,
    )
    method = models.CharField(
        max_length=20,
        choices=Method.choices,
        default=Method.CASH,
    )
    reference_note = models.CharField(max_length=120, blank=True)
    paid_at = models.DateTimeField(default=timezone.now)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ['-paid_at']

    def __str__(self) -> str:
        return f'{self.order.receipt_number} | {self.amount:.2f} ({self.get_payment_type_display()})'


class PickupNotification(models.Model):
    """Log of automated SMS and email pickup alerts sent when orders become ready."""

    class Channel(models.TextChoices):
        EMAIL = 'email', 'Email'
        SMS = 'sms', 'SMS'

    class DeliveryStatus(models.TextChoices):
        SENT = 'sent', 'Sent'
        SIMULATED = 'simulated', 'Simulated (Demo Mode)'
        FAILED = 'failed', 'Failed'

    order = models.ForeignKey(
        EyeglassOrder,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    channel = models.CharField(max_length=10, choices=Channel.choices)
    recipient = models.CharField(max_length=150)
    message = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=DeliveryStatus.choices,
        default=DeliveryStatus.SENT,
    )
    provider_response = models.TextField(blank=True)
    sent_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-sent_at']

    def __str__(self) -> str:
        return f'{self.order.receipt_number} [{self.get_channel_display()}] -> {self.recipient} ({self.get_status_display()})'
