from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    BookProductAdminViewSet,
    BookPackageAdminViewSet,
    BookOrderAdminViewSet,
    LandingShowcaseAdminSettingsView,
    LandingShowcaseAdminItemsView,
    LandingShowcaseAdminItemDetailView,
    LandingShowcaseAdminItemMoveView,
    LandingShowcaseAdminReorderView,
)

router = DefaultRouter()
router.register(r'products', BookProductAdminViewSet, basename='admin-book-products')
router.register(r'packages', BookPackageAdminViewSet, basename='admin-book-packages')
router.register(r'orders', BookOrderAdminViewSet, basename='admin-book-orders')

urlpatterns = [
    path('landing-showcase/settings/', LandingShowcaseAdminSettingsView.as_view(), name='admin-landing-showcase-settings'),
    path('landing-showcase/items/reorder/', LandingShowcaseAdminReorderView.as_view(), name='admin-landing-showcase-reorder'),
    path('landing-showcase/items/<str:item_id>/move/', LandingShowcaseAdminItemMoveView.as_view(), name='admin-landing-showcase-item-move'),
    path('landing-showcase/items/<str:item_id>/', LandingShowcaseAdminItemDetailView.as_view(), name='admin-landing-showcase-item-detail'),
    path('landing-showcase/items/', LandingShowcaseAdminItemsView.as_view(), name='admin-landing-showcase-items'),
    path('', include(router.urls)),
]
