from django.urls import path

from . import views

app_name = 'reviews'

urlpatterns = [
    path('', views.reviews_hub_view, name='hub'),
    path('leave/<int:connection_id>/', views.leave_review_view, name='leave'),
]
