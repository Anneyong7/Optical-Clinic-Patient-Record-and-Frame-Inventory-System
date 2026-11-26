from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from clinic.models import (
    EyeglassFrame,
    EyeglassOrder,
    Patient,
    Payment,
    Prescription,
)
from clinic.services import advance_order_status, create_eyeglass_order


class Command(BaseCommand):
    help = 'Seed sample patients, digital eye grades, frame stock, lab orders, and demo staff accounts.'

    def handle(self, *args, **options):
        User = get_user_model()

        admin_user, created = User.objects.get_or_create(
            username='admin',
            defaults={
                'first_name': 'Dr. Elena',
                'last_name': 'Reyes',
                'email': 'admin@clearviewoptical.local',
                'is_staff': True,
                'is_superuser': True,
            },
        )
        if created:
            admin_user.set_password('clinic1234')
            admin_user.save()
            self.stdout.write(self.style.SUCCESS('Created staff user: admin / clinic1234'))

        staff_user, staff_created = User.objects.get_or_create(
            username='staff',
            defaults={
                'first_name': 'Clinic',
                'last_name': 'Reception',
                'email': 'staff@clearviewoptical.local',
                'is_staff': True,
            },
        )
        if staff_created:
            staff_user.set_password('clinic1234')
            staff_user.save()
            self.stdout.write(self.style.SUCCESS('Created staff user: staff / clinic1234'))

        if Patient.objects.exists() or EyeglassFrame.objects.exists():
            self.stdout.write(self.style.WARNING('Clinic data already exists; skipping sample records.'))
            return

        # Frames
        frames_data = [
            {
                'sku': 'FRM-RB5154',
                'brand': 'Ray-Ban',
                'model_name': 'Clubmaster Classic',
                'color': 'Black / Gold',
                'frame_type': EyeglassFrame.FrameType.HALF_RIM,
                'material': 'Acetate / Metal',
                'unit_price': Decimal('4500.00'),
                'available_quantity': 6,
                'low_stock_threshold': 3,
            },
            {
                'sku': 'FRM-OAK8156',
                'brand': 'Oakley',
                'model_name': 'Holbrook RX',
                'color': 'Matte Black',
                'frame_type': EyeglassFrame.FrameType.FULL_RIM,
                'material': 'O-Matter',
                'unit_price': Decimal('5200.00'),
                'available_quantity': 2,
                'low_stock_threshold': 3,
            },
            {
                'sku': 'FRM-MET204',
                'brand': 'MetroOptics',
                'model_name': 'Slim Titanium',
                'color': 'Silver',
                'frame_type': EyeglassFrame.FrameType.RIMLESS,
                'material': 'Titanium',
                'unit_price': Decimal('2800.00'),
                'available_quantity': 1,
                'low_stock_threshold': 2,
            },
            {
                'sku': 'FRM-SUN901',
                'brand': 'SunCraft',
                'model_name': 'Aviator Polar',
                'color': 'Tortoise',
                'frame_type': EyeglassFrame.FrameType.SUNGLASSES,
                'material': 'Metal',
                'unit_price': Decimal('3400.00'),
                'available_quantity': 5,
                'low_stock_threshold': 2,
            },
        ]
        frames = [EyeglassFrame.objects.create(**item) for item in frames_data]

        # Patients & Eye Grades
        p1 = Patient.objects.create(
            full_name='Maria Clara Santos',
            phone='09171234567',
            email='maria.santos@example.com',
            date_of_birth=date(1996, 5, 14),
            address='124 Rizal Ave, Quezon City',
        )
        rx1 = Prescription.objects.create(
            patient=p1,
            exam_date=timezone.localdate() - timedelta(days=2),
            optometrist_name='Dr. Elena Reyes, OD',
            od_sphere=Decimal('-1.75'),
            od_cylinder=Decimal('-0.50'),
            od_axis=90,
            os_sphere=Decimal('-1.50'),
            os_cylinder=Decimal('-0.25'),
            os_axis=85,
            pupillary_distance=Decimal('62.0'),
            lens_recommendation='1.56 Multi-Coated Anti-Blue Light',
            clinical_notes='Mild astigmatism; advised annual checkup.',
        )

        p2 = Patient.objects.create(
            full_name='Juan Miguel Dela Torre',
            phone='09189876543',
            email='juan.delatorre@example.com',
            date_of_birth=date(1988, 11, 3),
            address='45 Mabini St, Makati City',
        )
        rx2 = Prescription.objects.create(
            patient=p2,
            exam_date=timezone.localdate() - timedelta(days=12),
            optometrist_name='Dr. Elena Reyes, OD',
            od_sphere=Decimal('-3.25'),
            od_cylinder=Decimal('-1.00'),
            od_axis=175,
            os_sphere=Decimal('-3.00'),
            os_cylinder=Decimal('-0.75'),
            os_axis=180,
            pupillary_distance=Decimal('64.5'),
            lens_recommendation='1.67 Ultra-Thin Photochromic',
        )

        p3 = Patient.objects.create(
            full_name='Sofia Mendoza',
            phone='09205551234',
            email='sofia.mendoza@example.com',
            date_of_birth=date(1975, 3, 21),
            address='88 Bonifacio Rd, Pasig City',
        )
        rx3 = Prescription.objects.create(
            patient=p3,
            exam_date=timezone.localdate() - timedelta(days=5),
            optometrist_name='Dr. Elena Reyes, OD',
            od_sphere=Decimal('+0.75'),
            od_cylinder=Decimal('-0.50'),
            od_axis=95,
            od_add=Decimal('+1.75'),
            os_sphere=Decimal('+1.00'),
            os_cylinder=Decimal('-0.25'),
            os_axis=80,
            os_add=Decimal('+1.75'),
            pupillary_distance=Decimal('61.0'),
            lens_recommendation='Progressive Anti-Glare',
        )

        # Sample Orders across every stage
        o1 = create_eyeglass_order(
            patient=p1,
            prescription=rx1,
            frame=frames[0],
            lens_type='1.56 Multi-Coated Anti-Blue Light',
            lens_price=Decimal('1500.00'),
            expected_pickup_date=timezone.localdate() + timedelta(days=3),
            down_payment=Decimal('2500.00'),
            payment_method=Payment.Method.GCASH,
            payment_reference='GCASH-88312',
            actor=admin_user,
        )

        o2 = create_eyeglass_order(
            patient=p2,
            prescription=rx2,
            frame=frames[1],
            lens_type='1.67 Ultra-Thin Photochromic',
            lens_price=Decimal('2800.00'),
            expected_pickup_date=timezone.localdate() - timedelta(days=8),
            down_payment=Decimal('3000.00'),
            payment_method=Payment.Method.CASH,
            actor=admin_user,
        )
        advance_order_status(o2, EyeglassOrder.Status.READY_TO_CLAIM, actor=admin_user)
        # Backdate ready_to_claim_at by 10 days to showcase Unclaimed Eyeglasses flag
        EyeglassOrder.objects.filter(pk=o2.pk).update(
            ready_to_claim_at=timezone.now() - timedelta(days=10)
        )

        o3 = create_eyeglass_order(
            patient=p3,
            prescription=rx3,
            frame=frames[2],
            lens_type='Progressive Anti-Glare',
            lens_price=Decimal('3600.00'),
            expected_pickup_date=timezone.localdate() + timedelta(days=5),
            down_payment=Decimal('2000.00'),
            payment_method=Payment.Method.CARD,
            actor=admin_user,
        )
        advance_order_status(o3, EyeglassOrder.Status.READY_TO_CLAIM, actor=admin_user)

        self.stdout.write(
            self.style.SUCCESS(
                f'Seeded 3 patients, 4 frames, and 3 lab orders ({o1.receipt_number}, {o2.receipt_number}, {o3.receipt_number}).'
            )
        )
