from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from .models import (
    EyeglassFrame,
    EyeglassOrder,
    Patient,
    Payment,
    Prescription,
    WarrantyClaim,
)


class StyledFormMixin:
    """Apply consistent CSS classes to all form widgets."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault('class', 'form-checkbox')
            elif isinstance(widget, forms.Select):
                widget.attrs.setdefault('class', 'form-select')
            elif isinstance(widget, forms.Textarea):
                widget.attrs.setdefault('class', 'form-textarea')
                widget.attrs.setdefault('rows', 3)
            else:
                widget.attrs.setdefault('class', 'form-input')


class PatientForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Patient
        fields = ['full_name', 'phone', 'email', 'date_of_birth', 'address', 'notes']
        widgets = {
            'date_of_birth': forms.DateInput(attrs={'type': 'date'}),
            'full_name': forms.TextInput(attrs={'placeholder': 'e.g. Maria Clara Santos'}),
            'phone': forms.TextInput(attrs={'placeholder': 'e.g. 09171234567'}),
            'email': forms.EmailInput(attrs={'placeholder': 'optional@email.com'}),
        }


class PrescriptionForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Prescription
        fields = [
            'exam_date',
            'optometrist_name',
            'od_sphere',
            'od_cylinder',
            'od_axis',
            'od_add',
            'os_sphere',
            'os_cylinder',
            'os_axis',
            'os_add',
            'pupillary_distance',
            'lens_recommendation',
            'clinical_notes',
        ]
        widgets = {
            'exam_date': forms.DateInput(attrs={'type': 'date'}),
            'optometrist_name': forms.TextInput(attrs={'placeholder': 'Dr. Elena Reyes, OD'}),
            'od_sphere': forms.NumberInput(attrs={'step': '0.25', 'placeholder': '-1.50'}),
            'od_cylinder': forms.NumberInput(attrs={'step': '0.25', 'placeholder': '-0.50'}),
            'od_axis': forms.NumberInput(attrs={'min': '0', 'max': '180', 'placeholder': '90'}),
            'od_add': forms.NumberInput(attrs={'step': '0.25', 'placeholder': '+1.50'}),
            'os_sphere': forms.NumberInput(attrs={'step': '0.25', 'placeholder': '-1.25'}),
            'os_cylinder': forms.NumberInput(attrs={'step': '0.25', 'placeholder': '-0.50'}),
            'os_axis': forms.NumberInput(attrs={'min': '0', 'max': '180', 'placeholder': '85'}),
            'os_add': forms.NumberInput(attrs={'step': '0.25', 'placeholder': '+1.50'}),
            'pupillary_distance': forms.NumberInput(attrs={'step': '0.5', 'placeholder': '62.0'}),
            'lens_recommendation': forms.TextInput(
                attrs={'placeholder': 'e.g. 1.56 Multi-Coated Anti-Blue Light'}
            ),
        }


class EyeglassFrameForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = EyeglassFrame
        fields = [
            'sku',
            'brand',
            'model_name',
            'color',
            'frame_type',
            'material',
            'unit_price',
            'available_quantity',
            'low_stock_threshold',
            'is_active',
        ]
        widgets = {
            'sku': forms.TextInput(attrs={'placeholder': 'FRM-001'}),
            'brand': forms.TextInput(attrs={'placeholder': 'Ray-Ban / Oakley / Metro'}),
            'model_name': forms.TextInput(attrs={'placeholder': 'RB5154 Clubmaster'}),
            'color': forms.TextInput(attrs={'placeholder': 'Matte Black / Gold'}),
            'material': forms.TextInput(attrs={'placeholder': 'Acetate / Titanium'}),
            'unit_price': forms.NumberInput(attrs={'step': '0.01', 'min': '0'}),
        }


class RestockForm(StyledFormMixin, forms.Form):
    quantity = forms.IntegerField(
        min_value=1,
        initial=5,
        label='Units to Add',
    )
    note = forms.CharField(
        max_length=200,
        required=False,
        label='Restock Note',
        widget=forms.TextInput(attrs={'placeholder': 'Supplier delivery batch #'}),
    )


class OrderCreateForm(StyledFormMixin, forms.Form):
    patient = forms.ModelChoiceField(queryset=Patient.objects.order_by('full_name'))
    prescription = forms.ModelChoiceField(
        queryset=Prescription.objects.select_related('patient').order_by('-exam_date'),
        required=False,
        help_text='Select an eye exam record for this patient (optional).',
    )
    frame = forms.ModelChoiceField(
        queryset=EyeglassFrame.objects.filter(is_active=True, available_quantity__gt=0).order_by(
            'brand', 'model_name'
        ),
        required=False,
        empty_label='Customer Own Frame (No Shop Stock Used)',
        help_text='Only frames with available stock are shown; selecting one locks 1 unit immediately.',
    )
    lens_type = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': 'e.g. 1.61 Ultra-Thin Anti-Rad + UV'}),
    )
    lab_name = forms.CharField(
        max_length=100,
        initial='Main Optical Lab',
    )
    frame_price = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.00'),
        required=False,
        help_text='Auto-filled from selected frame price if left blank.',
    )
    lens_price = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.00'),
        initial=Decimal('1200.00'),
    )
    discount_amount = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.00'),
        initial=Decimal('0.00'),
    )
    expected_pickup_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    warranty_months = forms.TypedChoiceField(
        choices=[
            (0, 'No Warranty'),
            (3, '3 Months Warranty'),
            (6, '6 Months Warranty (Standard)'),
            (12, '12 Months Warranty'),
        ],
        coerce=int,
        initial=6,
        label='Warranty Period',
    )
    warranty_coverage = forms.CharField(
        max_length=150,
        required=False,
        initial='Frame defects, hinge/nosepad repair & lens coating',
        label='Warranty Coverage',
    )
    down_payment = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.00'),
        required=False,
        initial=Decimal('0.00'),
        label='Initial Down Payment',
    )
    payment_method = forms.ChoiceField(
        choices=Payment.Method.choices,
        initial=Payment.Method.CASH,
        required=False,
    )
    payment_reference = forms.CharField(
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'OR# / GCash Ref (optional)'}),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'rows': 2, 'placeholder': 'Lab instructions or pickup notes'}),
    )

    def __init__(self, *args, patient_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        if patient_id:
            self.fields['prescription'].queryset = Prescription.objects.filter(
                patient_id=patient_id
            ).order_by('-exam_date', '-created_at')

    def clean(self):
        cleaned = super().clean()
        patient = cleaned.get('patient')
        prescription = cleaned.get('prescription')
        frame = cleaned.get('frame')
        frame_price = cleaned.get('frame_price')
        lens_price = cleaned.get('lens_price') or Decimal('0.00')
        discount = cleaned.get('discount_amount') or Decimal('0.00')
        down_payment = cleaned.get('down_payment') or Decimal('0.00')

        if prescription and patient and prescription.patient_id != patient.id:
            raise ValidationError('Selected prescription does not belong to the chosen patient.')

        resolved_frame_price = (
            frame_price
            if frame_price is not None
            else (frame.unit_price if frame is not None else Decimal('0.00'))
        )
        cleaned['resolved_frame_price'] = resolved_frame_price
        total = max(Decimal('0.00'), resolved_frame_price + lens_price - discount)
        if down_payment > total:
            raise ValidationError(
                f'Down payment ({down_payment:.2f}) cannot exceed total order amount ({total:.2f}).'
            )
        return cleaned


class PaymentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Payment
        fields = ['amount', 'payment_type', 'method', 'reference_note']
        widgets = {
            'amount': forms.NumberInput(attrs={'step': '0.01', 'min': '0.01'}),
            'reference_note': forms.TextInput(attrs={'placeholder': 'Receipt / Ref #'}),
        }


class WarrantyClaimForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = WarrantyClaim
        fields = ['issue_description', 'resolution_action', 'staff_notes']
        widgets = {
            'issue_description': forms.Textarea(
                attrs={
                    'rows': 2,
                    'placeholder': 'e.g. Broken temple hinge, loose screw, peeling anti-rad coating',
                }
            ),
            'staff_notes': forms.Textarea(
                attrs={'rows': 2, 'placeholder': 'Parts used or repair notes (optional)'}
            ),
        }
