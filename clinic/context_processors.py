from datetime import timedelta

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from .models import EyeglassFrame, EyeglassOrder


def clinic_context(request):
    """Inject clinic metadata and sidebar alert counts across templates."""
    ctx = {
        'clinic_name': getattr(settings, 'CLINIC_NAME', 'ClearView Optical Clinic'),
        'clinic_address': getattr(settings, 'CLINIC_ADDRESS', 'Main Clinic Branch'),
        'clinic_phone': getattr(settings, 'CLINIC_PHONE', '(02) 8555-0148'),
        'currency': getattr(settings, 'CLINIC_CURRENCY', '₱'),
        'unclaimed_days_threshold': getattr(settings, 'CLINIC_UNCLAIMED_DAYS', 7),
    }
    if request.user.is_authenticated:
        cutoff = timezone.now() - timedelta(days=ctx['unclaimed_days_threshold'])
        ctx['nav_low_stock_count'] = EyeglassFrame.objects.filter(
            is_active=True,
            available_quantity__lte=F('low_stock_threshold'),
        ).count()
        ctx['nav_unclaimed_count'] = EyeglassOrder.objects.filter(
            status=EyeglassOrder.Status.READY_TO_CLAIM,
            ready_to_claim_at__lte=cutoff,
        ).count()
    return ctx
