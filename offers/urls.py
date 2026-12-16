from django.urls import path

from . import views

app_name = 'offers'

urlpatterns = [
    path('my-offers/', views.my_offers_view, name='my_offers'),
    path('submit/<int:request_id>/', views.submit_offer_view, name='submit'),
    path('<int:offer_id>/accept/', views.accept_offer_view, name='accept'),
    path('<int:offer_id>/reject/', views.reject_offer_view, name='reject'),
    path('<int:offer_id>/withdraw/', views.withdraw_offer_view, name='withdraw'),
]
