from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from clinic.models import (
    EyeglassFrame,
    EyeglassOrder,
    Patient,
    Payment,
    PickupNotification,
    Prescription,
    StockMovement,
    WarrantyClaim,
)
from clinic.services import (
    InsufficientStockError,
    InvalidStatusTransitionError,
    advance_order_status,
    create_eyeglass_order,
    record_payment,
    restock_frame,
)


class OpticalClinicWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user(
            username='optom',
            password='password123',
            first_name='Elena',
            last_name='Reyes',
        )
        self.patient = Patient.objects.create(
            full_name='Maria Clara Santos',
            phone='09171234567',
            email='maria@example.com',
        )
        self.prescription = Prescription.objects.create(
            patient=self.patient,
            optometrist_name='Dr. Elena Reyes',
            od_sphere=Decimal('-1.50'),
            od_cylinder=Decimal('-0.50'),
            od_axis=90,
            os_sphere=Decimal('-1.25'),
            os_cylinder=Decimal('-0.25'),
            os_axis=85,
            pupillary_distance=Decimal('62.0'),
            lens_recommendation='1.56 Anti-Rad',
        )
        self.frame = EyeglassFrame.objects.create(
            sku='FRM-TEST-01',
            brand='Ray-Ban',
            model_name='Wayfarer',
            color='Black',
            unit_price=Decimal('3500.00'),
            available_quantity=1,
            low_stock_threshold=2,
        )

    def test_patient_code_auto_generated_and_prescription_formatted(self):
        self.assertTrue(self.patient.patient_code.startswith('PAT-'))
        self.assertIn('SPH -1.50', self.prescription.od_summary)
        self.assertIn('AXIS 90°', self.prescription.od_summary)
        self.assertTrue(self.frame.is_low_stock)

    def test_frame_stock_locking_prevents_overselling_and_releases_on_cancel(self):
        order = create_eyeglass_order(
            patient=self.patient,
            prescription=self.prescription,
            frame=self.frame,
            lens_type='1.56 Anti-Rad',
            lens_price=Decimal('1000.00'),
            down_payment=Decimal('1500.00'),
            actor=self.staff,
        )
        self.frame.refresh_from_db()
        self.assertEqual(self.frame.available_quantity, 0)
        self.assertEqual(self.frame.reserved_quantity, 1)
        self.assertTrue(order.frame_locked)
        self.assertEqual(order.total_amount, Decimal('4500.00'))
        self.assertEqual(order.remaining_balance, Decimal('3000.00'))

        # Second order for the same 0-available frame must fail
        with self.assertRaises(InsufficientStockError):
            create_eyeglass_order(
                patient=self.patient,
                frame=self.frame,
                lens_type='Single Vision',
                lens_price=Decimal('1000.00'),
                actor=self.staff,
            )

        # Cancelling releases the locked frame back into available stock
        cancelled, _ = advance_order_status(order, EyeglassOrder.Status.CANCELLED, actor=self.staff)
        self.frame.refresh_from_db()
        self.assertFalse(cancelled.frame_locked)
        self.assertEqual(self.frame.available_quantity, 1)
        self.assertEqual(self.frame.reserved_quantity, 0)
        self.assertTrue(
            StockMovement.objects.filter(
                frame=self.frame,
                movement_type=StockMovement.MovementType.RELEASE,
            ).exists()
        )

    def test_lab_progression_pickup_alerts_and_claim_finalizes_stock(self):
        order = create_eyeglass_order(
            patient=self.patient,
            prescription=self.prescription,
            frame=self.frame,
            lens_type='1.56 Anti-Rad',
            lens_price=Decimal('1000.00'),
            down_payment=Decimal('1000.00'),
            actor=self.staff,
        )

        # Stage 2: Ready to Claim -> Automatically dispatches SMS + Email alerts
        order, alerts = advance_order_status(order, EyeglassOrder.Status.READY_TO_CLAIM, actor=self.staff)
        self.assertEqual(order.status, EyeglassOrder.Status.READY_TO_CLAIM)
        self.assertIsNotNone(order.ready_to_claim_at)
        self.assertEqual(len(alerts), 2)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(order.receipt_number, mail.outbox[0].subject)
        self.assertEqual(
            PickupNotification.objects.filter(order=order).count(),
            2,
        )

        # Record final payment
        record_payment(
            order,
            amount=Decimal('3500.00'),
            payment_type=Payment.PaymentType.FINAL,
            method=Payment.Method.CASH,
            actor=self.staff,
        )
        self.assertEqual(order.remaining_balance, Decimal('0.00'))
        self.assertEqual(order.payment_status, 'Fully Paid')

        # Overpayment is rejected
        with self.assertRaises(ValidationError):
            record_payment(
                order,
                amount=Decimal('100.00'),
                payment_type=Payment.PaymentType.FINAL,
                method=Payment.Method.CASH,
            )

        # Stage 3: Claimed -> releases reservation lock without returning frame to available
        order, _ = advance_order_status(order, EyeglassOrder.Status.CLAIMED, actor=self.staff)
        self.frame.refresh_from_db()
        self.assertFalse(order.frame_locked)
        self.assertEqual(self.frame.available_quantity, 0)
        self.assertEqual(self.frame.reserved_quantity, 0)

        # Cannot transition after claimed
        with self.assertRaises(InvalidStatusTransitionError):
            advance_order_status(order, EyeglassOrder.Status.IN_PROGRESS, actor=self.staff)

    def test_unclaimed_flag_and_restock(self):
        order = create_eyeglass_order(
            patient=self.patient,
            frame=self.frame,
            lens_type='1.56 Anti-Rad',
            lens_price=Decimal('500.00'),
            actor=self.staff,
        )
        advance_order_status(order, EyeglassOrder.Status.READY_TO_CLAIM, actor=self.staff)
        order.refresh_from_db()
        self.assertFalse(order.is_unclaimed)

        EyeglassOrder.objects.filter(pk=order.pk).update(
            ready_to_claim_at=timezone.now() - timedelta(days=9)
        )
        order.refresh_from_db()
        self.assertTrue(order.is_unclaimed)
        self.assertGreaterEqual(order.days_waiting_pickup, 9)

        restock_frame(self.frame, quantity=4, note='Supplier delivery', actor=self.staff)
        self.frame.refresh_from_db()
        self.assertEqual(self.frame.available_quantity, 4)

    def test_public_tracker_and_authenticated_views(self):
        order = create_eyeglass_order(
            patient=self.patient,
            prescription=self.prescription,
            frame=self.frame,
            lens_type='1.56 Anti-Rad',
            lens_price=Decimal('1000.00'),
            down_payment=Decimal('500.00'),
            actor=self.staff,
        )

        # Public receipt lookup requires no login and hides private PII / eye grades
        resp = self.client.get(reverse('clinic:public_tracker'), {'receipt': order.receipt_number.lower()})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, order.receipt_number)
        self.assertContains(resp, 'In Progress')
        self.assertContains(resp, 'M*** S***')
        self.assertNotContains(resp, 'Maria Clara Santos')
        self.assertNotContains(resp, '09171234567')
        self.assertNotContains(resp, 'SPH -1.50')

        # Staff pages require login (and login page renders while logged out)
        login_page = self.client.get(reverse('login'))
        self.assertEqual(login_page.status_code, 200)
        dash_redirect = self.client.get(reverse('clinic:dashboard'))
        self.assertEqual(dash_redirect.status_code, 302)

        self.client.force_login(self.staff)
        receipt_page = self.client.get(reverse('clinic:order_receipt', kwargs={'pk': order.pk}))
        self.assertEqual(receipt_page.status_code, 200)
        self.assertContains(receipt_page, 'M*** S***')
        self.assertNotContains(receipt_page, 'Maria Clara Santos')
        self.assertNotContains(receipt_page, '09171234567')
        self.assertNotContains(receipt_page, 'SPH -1.50')

        for url_name, kwargs in [
            ('clinic:dashboard', {}),
            ('clinic:patient_list', {}),
            ('clinic:patient_create', {}),
            ('clinic:patient_detail', {'pk': self.patient.pk}),
            ('clinic:patient_edit', {'pk': self.patient.pk}),
            ('clinic:prescription_create', {'patient_pk': self.patient.pk}),
            ('clinic:prescription_edit', {'pk': self.prescription.pk}),
            ('clinic:frame_list', {}),
            ('clinic:frame_create', {}),
            ('clinic:frame_detail', {'pk': self.frame.pk}),
            ('clinic:frame_edit', {'pk': self.frame.pk}),
            ('clinic:order_list', {}),
            ('clinic:order_create', {}),
            ('clinic:order_detail', {'pk': order.pk}),
            ('clinic:order_receipt', {'pk': order.pk}),
            ('clinic:notification_list', {}),
        ]:
            page = self.client.get(reverse(url_name, kwargs=kwargs))
            self.assertEqual(page.status_code, 200, f'Failed rendering {url_name}')

        dash_page = self.client.get(reverse('clinic:dashboard'))
        self.assertContains(dash_page, 'id="sidebarToggleBtn"')

    def test_warranty_activation_and_claim_workflow(self):
        order = create_eyeglass_order(
            patient=self.patient,
            frame=self.frame,
            lens_type='1.56 Anti-Rad',
            lens_price=Decimal('1000.00'),
            warranty_months=6,
            actor=self.staff,
        )
        self.assertIsNone(order.warranty_expires_at)
        self.assertIn('Starts on Claim', order.warranty_status_label)

        advance_order_status(order, EyeglassOrder.Status.READY_TO_CLAIM, actor=self.staff)
        order, _ = advance_order_status(order, EyeglassOrder.Status.CLAIMED, actor=self.staff)
        self.assertIsNotNone(order.warranty_expires_at)
        self.assertTrue(order.is_warranty_active)
        self.assertIn('Active until', order.warranty_status_label)

        self.client.force_login(self.staff)
        resp = self.client.post(
            reverse('clinic:order_add_warranty_claim', kwargs={'pk': order.pk}),
            {
                'issue_description': 'Broken temple hinge screw',
                'resolution_action': WarrantyClaim.Resolution.REPAIR,
                'staff_notes': 'Replaced screw and realigned frame',
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        claim = order.warranty_claims.get()
        self.assertEqual(claim.status, WarrantyClaim.ClaimStatus.OPEN)

        resp_resolve = self.client.post(
            reverse('clinic:warranty_claim_resolve', kwargs={'claim_pk': claim.pk}),
            follow=True,
        )
        self.assertEqual(resp_resolve.status_code, 200)
        claim.refresh_from_db()
        self.assertEqual(claim.status, WarrantyClaim.ClaimStatus.RESOLVED)
        self.assertIsNotNone(claim.resolved_date)
