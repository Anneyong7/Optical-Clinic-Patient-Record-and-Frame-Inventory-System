from django.contrib import admin

from .models import (
    EyeglassFrame,
    EyeglassOrder,
    Patient,
    Payment,
    PickupNotification,
    Prescription,
    StockMovement,
    WarrantyClaim,
)


class PrescriptionInline(admin.TabularInline):
    model = Prescription
    extra = 0


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ('patient_code', 'full_name', 'phone', 'email', 'created_at')
    search_fields = ('patient_code', 'full_name', 'phone', 'email')
    inlines = [PrescriptionInline]


@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    list_display = ('patient', 'exam_date', 'optometrist_name', 'od_summary', 'os_summary')
    search_fields = ('patient__full_name', 'patient__patient_code', 'optometrist_name')
    list_filter = ('exam_date',)


@admin.register(EyeglassFrame)
class EyeglassFrameAdmin(admin.ModelAdmin):
    list_display = (
        'sku',
        'brand',
        'model_name',
        'color',
        'unit_price',
        'available_quantity',
        'reserved_quantity',
        'low_stock_threshold',
        'is_active',
    )
    search_fields = ('sku', 'brand', 'model_name', 'color')
    list_filter = ('frame_type', 'is_active')


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ('frame', 'movement_type', 'quantity_delta', 'note', 'created_by', 'created_at')
    list_filter = ('movement_type',)


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0


@admin.register(EyeglassOrder)
class EyeglassOrderAdmin(admin.ModelAdmin):
    list_display = (
        'receipt_number',
        'patient',
        'frame',
        'status',
        'total_amount',
        'remaining_balance',
        'created_at',
    )
    search_fields = ('receipt_number', 'patient__full_name', 'frame__sku')
    list_filter = ('status',)
    inlines = [PaymentInline]


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('order', 'amount', 'payment_type', 'method', 'paid_at')
    list_filter = ('payment_type', 'method')


@admin.register(PickupNotification)
class PickupNotificationAdmin(admin.ModelAdmin):
    list_display = ('order', 'channel', 'recipient', 'status', 'sent_at')
    list_filter = ('channel', 'status')


@admin.register(WarrantyClaim)
class WarrantyClaimAdmin(admin.ModelAdmin):
    list_display = ('order', 'claim_date', 'resolution_action', 'status', 'resolved_date')
    list_filter = ('status', 'resolution_action')
