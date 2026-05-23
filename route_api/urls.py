from django.urls import path
from .views import RouteView, RouteMapView, HealthView

urlpatterns = [
    path("route/", RouteView.as_view(), name="route"),
    path("route/map/", RouteMapView.as_view(), name="route-map"),
    path("health/", HealthView.as_view(), name="health"),
]
