from django.urls import path
from .views import MaterialListView, MaterialPagesMetaView, MaterialPageImageView

urlpatterns = [
    path('', MaterialListView.as_view(), name='material-list'),
    path('<str:pk>/pages/', MaterialPagesMetaView.as_view(), name='material-pages-meta'),
    path('<str:pk>/page/<int:page_number>/', MaterialPageImageView.as_view(), name='material-page-image'),
]
