from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import DecimalField, F, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    EyeglassFrameForm,
    OrderCreateForm,
    PatientForm,
    PaymentForm,
    PrescriptionForm,
    RestockForm,
    WarrantyClaimForm,
)
from .models import (
    EyeglassFrame,
    EyeglassOrder,
    Patient,
    Payment,
    PickupNotification,
    Prescription,
    WarrantyClaim,
)
from .notifications import send_pickup_alerts
from .services import (
    InsufficientStockError,
    InvalidStatusTransitionError,
    advance_order_status,
    create_eyeglass_order,
    create_warranty_claim,
    record_payment,
    resolve_warranty_claim,
    restock_frame,
)


def _annotate_order_payments(queryset):
    return queryset.annotate(
        paid_total=Coalesce(
            Sum('payments__amount'),
            Value(Decimal('0.00')),
            output_field=DecimalField(max_digits=10, decimal_places=2),
        )
    )


def public_tracker(request):
    """Public landing page where customers check custom eyeglass status by receipt number."""
    receipt_query = (request.GET.get('receipt') or '').strip().upper()
    order = None
    not_found = False

    if receipt_query:
        order = (
            EyeglassOrder.objects.select_related('patient', 'frame')
            .filter(receipt_number__iexact=receipt_query)
            .first()
        )
        if order is None:
            not_found = True

    return render(
        request,
        'clinic/public/tracker.html',
        {
            'receipt_query': receipt_query,
            'order': order,
            'not_found': not_found,
        },
    )


@login_required
def dashboard(request):
    """Clinic staff & optometrist overview dashboard."""
    unclaimed_days = getattr(settings, 'CLINIC_UNCLAIMED_DAYS', 7)
    cutoff = timezone.now() - timedelta(days=unclaimed_days)

    total_patients = Patient.objects.count()
    in_lab_count = EyeglassOrder.objects.filter(
        status=EyeglassOrder.Status.IN_PROGRESS
    ).count()
    ready_orders = (
        EyeglassOrder.objects.select_related('patient', 'frame')
        .filter(status=EyeglassOrder.Status.READY_TO_CLAIM)
        .order_by('ready_to_claim_at')
    )
    unclaimed_orders = ready_orders.filter(ready_to_claim_at__lte=cutoff)

    low_stock_frames = EyeglassFrame.objects.filter(
        is_active=True,
        available_quantity__lte=F('low_stock_threshold'),
    ).order_by('available_quantity', 'brand')

    active_orders_with_paid = _annotate_order_payments(
        EyeglassOrder.objects.exclude(status=EyeglassOrder.Status.CANCELLED)
    )
    total_billed = active_orders_with_paid.aggregate(s=Coalesce(Sum('total_amount'), Value(Decimal('0.00'))))['s']
    total_collected = Payment.objects.exclude(
        order__status=EyeglassOrder.Status.CANCELLED
    ).aggregate(s=Coalesce(Sum('amount'), Value(Decimal('0.00'))))['s']
    total_outstanding = max(Decimal('0.00'), total_billed - total_collected)

    recent_orders = (
        EyeglassOrder.objects.select_related('patient', 'frame')
        .order_by('-created_at')[:8]
    )

    return render(
        request,
        'clinic/dashboard/index.html',
        {
            'total_patients': total_patients,
            'in_lab_count': in_lab_count,
            'ready_count': ready_orders.count(),
            'unclaimed_count': unclaimed_orders.count(),
            'low_stock_count': low_stock_frames.count(),
            'total_outstanding': total_outstanding,
            'unclaimed_orders': unclaimed_orders[:6],
            'low_stock_frames': low_stock_frames[:6],
            'recent_orders': recent_orders,
        },
    )


@login_required
def patient_list(request):
    """Searchable digital database of patients and their latest eye grades."""
    query = (request.GET.get('q') or '').strip()
    patients = Patient.objects.prefetch_related('prescriptions', 'orders')
    if query:
        patients = patients.filter(
            Q(full_name__icontains=query)
            | Q(patient_code__icontains=query)
            | Q(phone__icontains=query)
            | Q(email__icontains=query)
        )

    return render(
        request,
        'clinic/patients/list.html',
        {
            'patients': patients,
            'query': query,
        },
    )


@login_required
def patient_create(request):
    if request.method == 'POST':
        form = PatientForm(request.POST)
        if form.is_valid():
            patient = form.save()
            messages.success(request, f'Patient record created for {patient.full_name} ({patient.patient_code}).')
            return redirect('clinic:patient_detail', pk=patient.pk)
    else:
        form = PatientForm()
    return render(request, 'clinic/patients/form.html', {'form': form, 'is_edit': False})


@login_required
def patient_edit(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    if request.method == 'POST':
        form = PatientForm(request.POST, instance=patient)
        if form.is_valid():
            form.save()
            messages.success(request, f'Updated profile for {patient.full_name}.')
            return redirect('clinic:patient_detail', pk=patient.pk)
    else:
        form = PatientForm(instance=patient)
    return render(
        request,
        'clinic/patients/form.html',
        {'form': form, 'patient': patient, 'is_edit': True},
    )


@login_required
def patient_detail(request, pk):
    patient = get_object_or_404(Patient, pk=pk)
    prescriptions = patient.prescriptions.all()
    orders = patient.orders.select_related('frame', 'prescription').all()
    return render(
        request,
        'clinic/patients/detail.html',
        {
            'patient': patient,
            'prescriptions': prescriptions,
            'orders': orders,
        },
    )


@login_required
def prescription_create(request, patient_pk):
    patient = get_object_or_404(Patient, pk=patient_pk)
    if request.method == 'POST':
        form = PrescriptionForm(request.POST)
        if form.is_valid():
            rx = form.save(commit=False)
            rx.patient = patient
            rx.save()
            messages.success(request, f'Digital eye grade saved for {patient.full_name}.')
            return redirect('clinic:patient_detail', pk=patient.pk)
    else:
        default_doctor = request.user.get_full_name() or request.user.username
        form = PrescriptionForm(initial={'optometrist_name': default_doctor})
    return render(
        request,
        'clinic/patients/prescription_form.html',
        {'form': form, 'patient': patient, 'is_edit': False},
    )


@login_required
def prescription_edit(request, pk):
    rx = get_object_or_404(Prescription.objects.select_related('patient'), pk=pk)
    if request.method == 'POST':
        form = PrescriptionForm(request.POST, instance=rx)
        if form.is_valid():
            form.save()
            messages.success(request, 'Eye exam prescription updated.')
            return redirect('clinic:patient_detail', pk=rx.patient.pk)
    else:
        form = PrescriptionForm(instance=rx)
    return render(
        request,
        'clinic/patients/prescription_form.html',
        {'form': form, 'patient': rx.patient, 'prescription': rx, 'is_edit': True},
    )


@login_required
def frame_list(request):
    """Frame inventory with low-stock alerts and reserved vs available counts."""
    query = (request.GET.get('q') or '').strip()
    stock_filter = request.GET.get('filter', 'all')

    frames = EyeglassFrame.objects.all()
    if query:
        frames = frames.filter(
            Q(sku__icontains=query)
            | Q(brand__icontains=query)
            | Q(model_name__icontains=query)
            | Q(color__icontains=query)
        )
    if stock_filter == 'low':
        frames = frames.filter(is_active=True, available_quantity__lte=F('low_stock_threshold'))
    elif stock_filter == 'out':
        frames = frames.filter(is_active=True, available_quantity=0)
    elif stock_filter == 'reserved':
        frames = frames.filter(reserved_quantity__gt=0)
    elif stock_filter == 'archived':
        frames = frames.filter(is_active=False)
    else:
        frames = frames.filter(is_active=True)

    return render(
        request,
        'clinic/inventory/list.html',
        {
            'frames': frames,
            'query': query,
            'stock_filter': stock_filter,
        },
    )


@login_required
def frame_create(request):
    if request.method == 'POST':
        form = EyeglassFrameForm(request.POST)
        if form.is_valid():
            frame = form.save()
            messages.success(request, f'Frame "{frame}" added to clinic inventory.')
            return redirect('clinic:frame_detail', pk=frame.pk)
    else:
        form = EyeglassFrameForm()
    return render(request, 'clinic/inventory/form.html', {'form': form, 'is_edit': False})


@login_required
def frame_edit(request, pk):
    frame = get_object_or_404(EyeglassFrame, pk=pk)
    if request.method == 'POST':
        form = EyeglassFrameForm(request.POST, instance=frame)
        if form.is_valid():
            form.save()
            messages.success(request, f'Updated frame "{frame.sku}".')
            return redirect('clinic:frame_detail', pk=frame.pk)
    else:
        form = EyeglassFrameForm(instance=frame)
    return render(
        request,
        'clinic/inventory/form.html',
        {'form': form, 'frame': frame, 'is_edit': True},
    )


@login_required
def frame_detail(request, pk):
    frame = get_object_or_404(EyeglassFrame, pk=pk)
    if request.method == 'POST':
        restock_form = RestockForm(request.POST)
        if restock_form.is_valid():
            try:
                restock_frame(
                    frame,
                    quantity=restock_form.cleaned_data['quantity'],
                    note=restock_form.cleaned_data['note'],
                    actor=request.user,
                )
                messages.success(
                    request,
                    f"Added {restock_form.cleaned_data['quantity']} units to {frame.sku}.",
                )
                return redirect('clinic:frame_detail', pk=frame.pk)
            except ValidationError as exc:
                messages.error(request, exc.message)
    else:
        restock_form = RestockForm()

    movements = frame.movements.select_related('created_by')[:30]
    active_orders = frame.orders.select_related('patient').exclude(
        status__in=[EyeglassOrder.Status.CLAIMED, EyeglassOrder.Status.CANCELLED]
    )
    return render(
        request,
        'clinic/inventory/detail.html',
        {
            'frame': frame,
            'restock_form': restock_form,
            'movements': movements,
            'active_orders': active_orders,
        },
    )


@login_required
def order_list(request):
    """Lens lab order tracker and payment/unclaimed eyeglasses management."""
    query = (request.GET.get('q') or '').strip()
    status_filter = request.GET.get('status', 'all')
    unclaimed_days = getattr(settings, 'CLINIC_UNCLAIMED_DAYS', 7)
    cutoff = timezone.now() - timedelta(days=unclaimed_days)

    orders = EyeglassOrder.objects.select_related('patient', 'frame', 'prescription')
    if query:
        orders = orders.filter(
            Q(receipt_number__icontains=query)
            | Q(patient__full_name__icontains=query)
            | Q(patient__phone__icontains=query)
            | Q(frame__sku__icontains=query)
        )

    if status_filter == 'unclaimed':
        orders = orders.filter(
            status=EyeglassOrder.Status.READY_TO_CLAIM,
            ready_to_claim_at__lte=cutoff,
        )
    elif status_filter == 'with_balance':
        orders = _annotate_order_payments(orders).filter(
            total_amount__gt=F('paid_total')
        ).exclude(status=EyeglassOrder.Status.CANCELLED)
    elif status_filter != 'all':
        orders = orders.filter(status=status_filter)

    return render(
        request,
        'clinic/orders/list.html',
        {
            'orders': orders,
            'query': query,
            'status_filter': status_filter,
        },
    )


@login_required
def order_create(request):
    patient_id = request.GET.get('patient') or request.POST.get('patient')
    if request.method == 'POST':
        form = OrderCreateForm(request.POST, patient_id=patient_id)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                order = create_eyeglass_order(
                    patient=cd['patient'],
                    prescription=cd.get('prescription'),
                    frame=cd.get('frame'),
                    lens_type=cd['lens_type'],
                    lab_name=cd['lab_name'],
                    frame_price=cd['resolved_frame_price'],
                    lens_price=cd['lens_price'],
                    discount_amount=cd['discount_amount'],
                    expected_pickup_date=cd.get('expected_pickup_date'),
                    warranty_months=cd.get('warranty_months', 6),
                    warranty_coverage=cd.get('warranty_coverage') or '',
                    notes=cd.get('notes', ''),
                    down_payment=cd.get('down_payment') or Decimal('0.00'),
                    payment_method=cd.get('payment_method') or Payment.Method.CASH,
                    payment_reference=cd.get('payment_reference', ''),
                    actor=request.user,
                )
                messages.success(
                    request,
                    f'Order {order.receipt_number} created (In Progress).'
                    + (' Frame stock reserved.' if order.frame_locked else ''),
                )
                return redirect('clinic:order_detail', pk=order.pk)
            except (InsufficientStockError, ValidationError) as exc:
                form.add_error(None, exc.message if hasattr(exc, 'message') else str(exc))
    else:
        initial = {}
        if patient_id:
            initial['patient'] = patient_id
            latest_rx = Prescription.objects.filter(patient_id=patient_id).first()
            if latest_rx:
                initial['prescription'] = latest_rx.pk
                if latest_rx.lens_recommendation:
                    initial['lens_type'] = latest_rx.lens_recommendation
        form = OrderCreateForm(initial=initial, patient_id=patient_id)

    frame_prices = {
        str(f.pk): str(f.unit_price)
        for f in EyeglassFrame.objects.filter(is_active=True, available_quantity__gt=0)
    }
    return render(
        request,
        'clinic/orders/form.html',
        {
            'form': form,
            'frame_prices': frame_prices,
        },
    )


@login_required
def order_detail(request, pk):
    order = get_object_or_404(
        EyeglassOrder.objects.select_related('patient', 'frame', 'prescription'),
        pk=pk,
    )
    payment_form = PaymentForm(
        initial={
            'amount': order.remaining_balance if order.remaining_balance > 0 else Decimal('0.00'),
            'payment_type': Payment.PaymentType.FINAL
            if order.total_paid > 0
            else Payment.PaymentType.DOWN_PAYMENT,
        }
    )
    return render(
        request,
        'clinic/orders/detail.html',
        {
            'order': order,
            'payments': order.payments.all(),
            'notifications': order.notifications.all(),
            'warranty_claims': order.warranty_claims.all(),
            'payment_form': payment_form,
            'warranty_form': WarrantyClaimForm(),
        },
    )


@login_required
@require_POST
def order_advance_status(request, pk):
    order = get_object_or_404(EyeglassOrder, pk=pk)
    new_status = request.POST.get('status', '')
    try:
        updated_order, sent_alerts = advance_order_status(order, new_status, actor=request.user)
        msg = f'Order {updated_order.receipt_number} updated to "{updated_order.get_status_display()}".'
        if sent_alerts:
            channels = ', '.join(a.get_channel_display() for a in sent_alerts)
            msg += f' Automated pickup alert sent ({channels}).'
        messages.success(request, msg)
    except InvalidStatusTransitionError as exc:
        messages.error(request, exc.message)
    return redirect('clinic:order_detail', pk=order.pk)


@login_required
@require_POST
def order_add_payment(request, pk):
    order = get_object_or_404(EyeglassOrder, pk=pk)
    form = PaymentForm(request.POST)
    if form.is_valid():
        try:
            record_payment(
                order,
                amount=form.cleaned_data['amount'],
                payment_type=form.cleaned_data['payment_type'],
                method=form.cleaned_data['method'],
                reference_note=form.cleaned_data['reference_note'],
                actor=request.user,
            )
            messages.success(request, f"Recorded payment of {form.cleaned_data['amount']:.2f}.")
        except ValidationError as exc:
            messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
    else:
        for err in form.errors.values():
            messages.error(request, err.as_text())
    return redirect('clinic:order_detail', pk=order.pk)


@login_required
@require_POST
def order_add_warranty_claim(request, pk):
    order = get_object_or_404(EyeglassOrder, pk=pk)
    form = WarrantyClaimForm(request.POST)
    if form.is_valid():
        try:
            create_warranty_claim(
                order,
                issue_description=form.cleaned_data['issue_description'],
                resolution_action=form.cleaned_data['resolution_action'],
                staff_notes=form.cleaned_data['staff_notes'],
                actor=request.user,
            )
            messages.success(request, 'Warranty repair/replacement claim logged.')
        except ValidationError as exc:
            messages.error(request, exc.message if hasattr(exc, 'message') else str(exc))
    else:
        for err in form.errors.values():
            messages.error(request, err.as_text())
    return redirect('clinic:order_detail', pk=order.pk)


@login_required
@require_POST
def warranty_claim_resolve(request, claim_pk):
    claim = get_object_or_404(WarrantyClaim, pk=claim_pk)
    resolve_warranty_claim(claim)
    messages.success(request, f'Warranty claim #{claim.pk} marked as Resolved.')
    return redirect('clinic:order_detail', pk=claim.order_id)


@login_required
@require_POST
def order_resend_alert(request, pk):
    order = get_object_or_404(EyeglassOrder.objects.select_related('patient', 'frame'), pk=pk)
    if order.status != EyeglassOrder.Status.READY_TO_CLAIM:
        messages.warning(request, 'Pickup alerts can only be sent when status is Ready to Claim.')
    else:
        sent = send_pickup_alerts(order, force=True)
        if sent:
            messages.success(request, f'Pickup alert re-sent ({len(sent)} channel(s)).')
        else:
            messages.warning(request, 'Patient has no phone number or email on file.')
    return redirect('clinic:order_detail', pk=order.pk)


@login_required
def order_receipt(request, pk):
    """Printable clinic receipt & claim stub."""
    order = get_object_or_404(
        EyeglassOrder.objects.select_related('patient', 'frame', 'prescription'),
        pk=pk,
    )
    return render(
        request,
        'clinic/orders/receipt.html',
        {
            'order': order,
            'payments': order.payments.all(),
        },
    )


@login_required
def notification_list(request):
    notifications = PickupNotification.objects.select_related('order', 'order__patient').all()[:100]
    return render(
        request,
        'clinic/notifications/list.html',
        {'notifications': notifications},
    )


@login_required
def api_patient_prescriptions(request, patient_pk):
    """JSON helper for filtering prescriptions dynamically on the New Order form."""
    prescriptions = Prescription.objects.filter(patient_id=patient_pk).order_by(
        '-exam_date', '-created_at'
    )
    data = [
        {
            'id': rx.pk,
            'label': f'{rx.exam_date:%Y-%m-%d} | OD: {rx.od_summary} | OS: {rx.os_summary}',
            'lens_recommendation': rx.lens_recommendation,
        }
        for rx in prescriptions
    ]
    return JsonResponse({'prescriptions': data})
