# authentication/urls.py
from django.urls import path
from .views import (
    login_portal_view, 
    request_otp_action, 
    verify_otp_action, 
    logout_view,
    update_profile_action,
    skip_profile_update_action
)

app_name = 'auth_portal'

urlpatterns = [
    # Main login portal
    path('', login_portal_view, name='login_home'),
    
    # OTP actions
    path('action/request-otp/', request_otp_action, name='request_otp_action'),
    path('action/verify-otp/', verify_otp_action, name='verify_otp_action'),
    
    # Profile update actions
    path('action/update-profile/', update_profile_action, name='update_profile_action'),
    path('action/skip-profile-update/', skip_profile_update_action, name='skip_profile_update_action'),
    
    # Logout
    path('logout/', logout_view, name='logout'),
]