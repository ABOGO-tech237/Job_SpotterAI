from django.urls import path
from api import views

urlpatterns = [
    path('route/', views.route_with_fuel_stops, name='route-with-fuel-stops'),
    path('', views.index, name='index'),
]
