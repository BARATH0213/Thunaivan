from django.urls import path

from . import views

app_name = 'messaging'

urlpatterns = [
    path('', views.inbox_view, name='inbox'),
    path('<int:connection_id>/', views.conversation_view, name='conversation'),
]
