from django.apps import AppConfig


class RouteApiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "route_api"

    def ready(self):
        """Pre-load fuel data into memory when Django starts."""
        from .services import load_fuel_data
        load_fuel_data()
