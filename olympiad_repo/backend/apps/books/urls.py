from django.urls import path, re_path
from .views import (
    BookProductListView,
    BookClassListView,
    BookAllClassesListView,
    BookProductDetailView,
    BookPackageListView,
    BookPackageDetailView,
    LandingShowcasePublicView,
    BookOrderCreateView,
    BookOrderVerifyView,
    BookWebhookView,
    BookOrderDownloadView,
    BookOrderStatusView,
)

urlpatterns = [
    # Catalog
    path('', BookProductListView.as_view(), name='book-list'),
    path('classes/', BookClassListView.as_view(), name='book-classes'),
    path('all-classes/', BookAllClassesListView.as_view(), name='book-all-classes'),
    path('packages/', BookPackageListView.as_view(), name='book-package-list'),
    path('packages/<slug:slug>/', BookPackageDetailView.as_view(), name='book-package-detail'),
    path('landing-showcase/', LandingShowcasePublicView.as_view(), name='book-landing-showcase'),
    
    # Orders & Checkout
    path('orders/', BookOrderCreateView.as_view(), name='book-order-create'),
    path('orders/verify/', BookOrderVerifyView.as_view(), name='book-order-verify'),
    path('webhook/', BookWebhookView.as_view(), name='book-webhook'),
    
    # Order Status & Download
    path('orders/<uuid:public_id>/download/', BookOrderDownloadView.as_view(), name='book-order-download'),
    path('orders/<str:public_id>/download/', BookOrderDownloadView.as_view(), name='book-order-download-str'),
    path('orders/<uuid:public_id>/', BookOrderStatusView.as_view(), name='book-order-status'),
    path('orders/<str:public_id>/', BookOrderStatusView.as_view(), name='book-order-status-str'),

    # Detail by slug (placed last so it doesn't collide with static subpaths)
    path('<slug:slug>/', BookProductDetailView.as_view(), name='book-detail'),
]
