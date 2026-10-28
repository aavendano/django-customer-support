from django.urls import include, path
from rest_framework.routers import DefaultRouter

from customer_support.api import SupportCaseViewSet, SupportMessageViewSet

app_name = "customer_support"

router = DefaultRouter()
router.register(r"cases", SupportCaseViewSet, basename="case")
router.register(r"messages", SupportMessageViewSet, basename="message")

urlpatterns = [
    path("api/", include(router.urls)),
]
