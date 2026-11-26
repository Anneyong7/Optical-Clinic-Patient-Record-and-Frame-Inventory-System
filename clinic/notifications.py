import json
import logging
import urllib.request

from django.conf import settings
from django.core.mail import send_mail

from .models import EyeglassOrder, PickupNotification

logger = logging.getLogger(__name__)


def build_pickup_message(order: EyeglassOrder) -> str:
    """Create a clear customer-facing notification message when glasses are ready."""
    clinic_name = getattr(settings, 'CLINIC_NAME', 'ClearView Optical Clinic')
    clinic_phone = getattr(settings, 'CLINIC_PHONE', '')
    currency = getattr(settings, 'CLINIC_CURRENCY', '₱')
    balance = order.remaining_balance
    balance_text = (
        f'Remaining balance: {currency}{balance:,.2f}.'
        if balance > 0
        else 'Your order is fully paid.'
    )
    frame_label = str(order.frame) if order.frame else 'Your custom frame'
    contact_note = f' Questions? Call {clinic_phone}.' if clinic_phone else ''
    return (
        f'[{clinic_name}] Good news, {order.patient.full_name}! '
        f'Your eyeglasses (Receipt #{order.receipt_number}, {frame_label}) are now READY TO CLAIM. '
        f'{balance_text} Please present your receipt number at the clinic.{contact_note}'
    )


def _dispatch_email(order: EyeglassOrder, message: str) -> PickupNotification:
    recipient = order.patient.email.strip()
    clinic_name = getattr(settings, 'CLINIC_NAME', 'ClearView Optical Clinic')
    subject = f'{clinic_name}: Eyeglasses Ready to Claim (#{order.receipt_number})'
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'alerts@clearviewoptical.local')

    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=from_email,
            recipient_list=[recipient],
            fail_silently=False,
        )
        status = PickupNotification.DeliveryStatus.SENT
        provider_response = 'Dispatched via Django Mailer.'
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.exception('Failed to send pickup email for %s', order.receipt_number)
        status = PickupNotification.DeliveryStatus.FAILED
        provider_response = str(exc)

    return PickupNotification.objects.create(
        order=order,
        channel=PickupNotification.Channel.EMAIL,
        recipient=recipient,
        message=message,
        status=status,
        provider_response=provider_response,
    )


def _dispatch_sms(order: EyeglassOrder, message: str) -> PickupNotification:
    recipient = order.patient.phone.strip()
    gateway_url = getattr(settings, 'SMS_GATEWAY_URL', '').strip()
    api_key = getattr(settings, 'SMS_GATEWAY_API_KEY', '').strip()

    if not gateway_url:
        return PickupNotification.objects.create(
            order=order,
            channel=PickupNotification.Channel.SMS,
            recipient=recipient,
            message=message,
            status=PickupNotification.DeliveryStatus.SIMULATED,
            provider_response='Logged locally (set SMS_GATEWAY_URL env var for live SMS gateway).',
        )

    payload = json.dumps({'to': recipient, 'message': message}).encode('utf-8')
    headers = {'Content-Type': 'application/json'}
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'

    req = urllib.request.Request(gateway_url, data=payload, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            status = PickupNotification.DeliveryStatus.SENT
            provider_response = f'HTTP {resp.status}'
    except Exception as exc:  # pragma: no cover - external HTTP failure
        logger.exception('Failed to send pickup SMS for %s', order.receipt_number)
        status = PickupNotification.DeliveryStatus.FAILED
        provider_response = str(exc)

    return PickupNotification.objects.create(
        order=order,
        channel=PickupNotification.Channel.SMS,
        recipient=recipient,
        message=message,
        status=status,
        provider_response=provider_response,
    )


def send_pickup_alerts(order: EyeglassOrder, force: bool = False) -> list[PickupNotification]:
    """Send automated SMS and/or Email notifications when an order is ready for pickup."""
    if not force and order.notifications.filter(
        status__in=[
            PickupNotification.DeliveryStatus.SENT,
            PickupNotification.DeliveryStatus.SIMULATED,
        ]
    ).exists():
        return []

    message = build_pickup_message(order)
    dispatched: list[PickupNotification] = []

    if order.patient.phone.strip():
        dispatched.append(_dispatch_sms(order, message))
    if order.patient.email.strip():
        dispatched.append(_dispatch_email(order, message))

    return dispatched
