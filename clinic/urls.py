from django.urls import path

from . import views

app_name = 'clinic'

urlpatterns = [
    # Public customer receipt status lookup
    path('', views.public_tracker, name='public_tracker'),
    path('track/', views.public_tracker, name='track'),

    # Staff & Optometrist workspace
    path('dashboard/', views.dashboard, name='dashboard'),

    # Patients & Digital Eye Grade Records
    path('patients/', views.patient_list, name='patient_list'),
    path('patients/new/', views.patient_create, name='patient_create'),
    path('patients/<int:pk>/', views.patient_detail, name='patient_detail'),
    path('patients/<int:pk>/edit/', views.patient_edit, name='patient_edit'),
    path('patients/<int:patient_pk>/prescriptions/new/', views.prescription_create, name='prescription_create'),
    path('prescriptions/<int:pk>/edit/', views.prescription_edit, name='prescription_edit'),

    # Frame Stock Inventory
    path('inventory/', views.frame_list, name='frame_list'),
    path('inventory/new/', views.frame_create, name='frame_create'),
    path('inventory/<int:pk>/', views.frame_detail, name='frame_detail'),
    path('inventory/<int:pk>/edit/', views.frame_edit, name='frame_edit'),

    # Lens Lab Order Tracker & Payments
    path('orders/', views.order_list, name='order_list'),
    path('orders/new/', views.order_create, name='order_create'),
    path('orders/<int:pk>/', views.order_detail, name='order_detail'),
    path('orders/<int:pk>/advance/', views.order_advance_status, name='order_advance_status'),
    path('orders/<int:pk>/payments/add/', views.order_add_payment, name='order_add_payment'),
    path('orders/<int:pk>/warranty/add/', views.order_add_warranty_claim, name='order_add_warranty_claim'),
    path('warranty-claims/<int:claim_pk>/resolve/', views.warranty_claim_resolve, name='warranty_claim_resolve'),
    path('orders/<int:pk>/resend-alert/', views.order_resend_alert, name='order_resend_alert'),
    path('orders/<int:pk>/receipt/', views.order_receipt, name='order_receipt'),

    # Automated Pickup Alerts Log
    path('notifications/', views.notification_list, name='notification_list'),

    # Internal JSON helper
    path('api/patients/<int:patient_pk>/prescriptions/', views.api_patient_prescriptions, name='api_patient_prescriptions'),
]
