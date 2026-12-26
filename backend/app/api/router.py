from fastapi import APIRouter

from app.api.routes.auth import router as auth_router
from app.api.routes.bookings import router as bookings_router
from app.api.routes.booking_drafts import router as booking_drafts_router
from app.api.routes.client_photos import router as client_photos_router
from app.api.routes.customers import router as customers_router
from app.api.routes.forms import router as forms_router
from app.api.routes.health import router as health_router
from app.api.routes.packages import router as packages_router
from app.api.routes.payment_processors import router as payment_processors_router
from app.api.routes.payments import router as payments_router
from app.api.routes.sales import router as sales_router
from app.api.routes.reports import router as reports_router
from app.api.routes.ad_tracking import router as ad_tracking_router
from app.api.routes.marketing import router as marketing_router
from app.api.routes.resources import router as resources_router
from app.api.routes.service_add_ons import router as service_add_ons_router
from app.api.routes.tenants import router as tenants_router
from app.api.routes.testing import router as testing_router
from app.api.routes.uploads import router as uploads_router
from app.core.config import get_settings


api_router = APIRouter()


@api_router.get("/")
async def api_root() -> dict[str, str]:
	settings = get_settings()
	return {
		"message": "Booking Platform API is running",
		"environment": settings.app_env,
		"version": "v1",
	}


api_router.include_router(auth_router)
api_router.include_router(tenants_router)
api_router.include_router(bookings_router)
api_router.include_router(booking_drafts_router)
api_router.include_router(customers_router)
api_router.include_router(client_photos_router)
api_router.include_router(forms_router)
api_router.include_router(packages_router)
api_router.include_router(payments_router)
api_router.include_router(sales_router)
api_router.include_router(payment_processors_router)
api_router.include_router(reports_router)
api_router.include_router(marketing_router)
api_router.include_router(ad_tracking_router)
api_router.include_router(resources_router)
api_router.include_router(service_add_ons_router)
api_router.include_router(health_router)
api_router.include_router(testing_router)
api_router.include_router(uploads_router)