# authentication/views.py
import os
import time
import json
from datetime import timedelta
from django.shortcuts import render, redirect
from django.contrib.auth import login, logout
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.models import User
from django.utils import timezone
from django.core.validators import validate_email
from django.core.exceptions import ValidationError

from .models import UserProfile, OtpCode
from .utils import generate_otp, send_otp
from authentication.backend import PhoneOTPBackend

# =========================================================================
# CONFIGURATION CONSTANTS (overridable via environment variables / .env)
# =========================================================================
# OTP_EXPIRY_SECONDS: how long an issued code stays valid. Default 30 days.
OTP_EXPIRY_SECONDS = int(os.environ.get("OTP_EXPIRY_SECONDS", 30 * 24 * 60 * 60))

# TESTING_MASTER_OTP: when set (e.g. "000000"), this code bypasses real SMS
# verification and logs the user in immediately. Useful during development or
# while waiting for an SMS-gateway sender ID to be approved.
# Leave unset (or set to the literal string "None") in production.
_master_otp = os.environ.get("TESTING_MASTER_OTP")
TESTING_MASTER_OTP = None if _master_otp in (None, "", "None", "none") else _master_otp


def login_portal_view(request):
    """Renders the central unified portal interface with crash-proof routing."""
    if request.user.is_authenticated:
        if hasattr(request.user, 'profile'):
            # Check if profile is complete
            profile = request.user.profile
            if not profile.is_profile_complete:
                return render(request, 'authentication/login.html', {'show_profile_update': True, 'user': request.user})
            return redirect_to_dashboard(request.user.profile.role)
        if request.user.is_staff or request.user.is_superuser:
            return redirect('/admin/')
    return render(request, 'authentication/login.html')


def get_valid_otp(phone_number):
    """
    Check if there's a valid OTP for this phone number.
    OTPs are valid until they expire (30 days) - no is_used check.
    """
    try:
        # Get all valid OTPs (not expired) - is_used doesn't matter
        otp = OtpCode.objects.filter(
            phone_number=phone_number,
            expires_at__gt=timezone.now()
        ).order_by('-expires_at').first()
        
        if otp:
            days_left = (otp.expires_at - timezone.now()).days
            hours_left = (otp.expires_at - timezone.now()).seconds // 3600
            minutes_left = (otp.expires_at - timezone.now()).seconds // 60
            print(f"[DEBUG] Valid OTP found for {phone_number}")
            print(f"[DEBUG]   Code: {otp.code}")
            print(f"[DEBUG]   Expires in: {days_left}d {hours_left}h {minutes_left}m")
        else:
            print(f"[DEBUG] No valid OTP found for {phone_number}")
        
        return otp
    except Exception as e:
        print(f"[DEBUG] Error getting OTP: {e}")
        return None


def request_otp_action(request):
    """Endpoint processing Phase 1: Validating profile and sending SMS."""
    if request.method == 'POST':
        phone_number = request.POST.get('phone_number', '').strip()
        
        print(f"\n{'='*60}")
        print(f"[OTP REQUEST] Phone: {phone_number}")
        print(f"{'='*60}")
        
        if not phone_number:
            messages.error(request, "Please enter a valid phone number.")
            return redirect('auth_portal:login_home')
        
        # Check if this is a resend request
        is_resend = request.POST.get('resend', 'false') == 'true'
        print(f"[OTP REQUEST] Is resend request: {is_resend}")
        
        # Verify user profile exists
        try:
            profile = UserProfile.objects.get(phone_number=phone_number)
            print(f"[OTP REQUEST] Profile found: {profile.user.username}")
        except UserProfile.DoesNotExist:
            print(f"[OTP REQUEST] Profile not found for {phone_number}")
            messages.error(request, "This phone number is not registered on DocuMento.")
            return redirect('auth_portal:login_home')
        
        # Check if there's a valid existing OTP (not expired)
        existing_otp = get_valid_otp(phone_number)
        
        if existing_otp and not is_resend:
            # Use existing OTP - don't send new one
            days_left = (existing_otp.expires_at - timezone.now()).days
            hours_left = (existing_otp.expires_at - timezone.now()).seconds // 3600
            minutes_left = (existing_otp.expires_at - timezone.now()).seconds // 60
            
            print(f"[OTP REQUEST] USING EXISTING OTP #{existing_otp.id}")
            print(f"[OTP REQUEST] Code: {existing_otp.code}")
            print(f"[OTP REQUEST] Expires in: {days_left}d {hours_left}h {minutes_left}m")
            
            request.session['prefilled_phone'] = phone_number
            
            if days_left > 0:
                messages.info(request, f"Your verification code is still valid for {days_left} more days.")
            elif hours_left > 0:
                messages.info(request, f"Your verification code is still valid for {hours_left} more hours.")
            else:
                messages.info(request, f"Your verification code is still valid for {minutes_left} more minutes.")
            
            return render(request, 'authentication/login.html', {
                'otp_sent': True, 
                'phone_number': phone_number, 
                'show_resend': True
            })
        
        # TESTING BYPASS CHECK
        if TESTING_MASTER_OTP is not None:
            print(f"[OTP REQUEST] Using testing bypass mode")
            request.session['prefilled_phone'] = phone_number
            messages.warning(request, f"Development Mode: Use master code: {TESTING_MASTER_OTP}")
            return render(request, 'authentication/login.html', {'otp_sent': True, 'phone_number': phone_number})

        # Generate new OTP
        otp = generate_otp()
        print(f"[OTP REQUEST] Generated new OTP: {otp}")
        
        # Only invalidate old OTPs on resend
        if is_resend:
            invalidated_count = OtpCode.objects.filter(
                phone_number=phone_number
            ).delete()  # Delete all old OTPs instead of marking used
            print(f"[OTP REQUEST] Deleted {invalidated_count[0]} old OTPs (resend mode)")
        
        # Create new OTP (expires in 30 days)
        expires_at = timezone.now() + timedelta(seconds=OTP_EXPIRY_SECONDS)
        otp_record = OtpCode.objects.create(
            phone_number=phone_number,
            code=otp,
            expires_at=expires_at,
            is_used=False  # is_used is kept but not checked in authentication
        )
        print(f"[OTP REQUEST] Created new OTP record #{otp_record.id}")
        print(f"[OTP REQUEST] Expires at: {expires_at}")
        print(f"[OTP REQUEST] Code: {otp}")
        
        # Send SMS
        sms_response = send_otp(phone_number, otp)
        print(f"[OTP REQUEST] SMS Response: {sms_response}")
        
        request.session['prefilled_phone'] = phone_number
        
        # Handle timeout - treat as success since SMS might have been sent
        if sms_response and sms_response.get('status') == 'error':
            error_msg = sms_response.get('message', 'Unknown error')
            if 'timeout' in error_msg.lower():
                print(f"[OTP REQUEST] Timeout but SMS may have been sent - treating as success")
                messages.warning(request, f"Verification code sent to {phone_number}. If you don't receive it, click 'Resend Code'.")
            else:
                print(f"[OTP REQUEST] SMS Error: {error_msg}")
                messages.error(request, f"SMS Gateway error: {error_msg}")
                return redirect('auth_portal:login_home')
        else:
            print(f"[OTP REQUEST] OTP sent successfully to {phone_number}")
            messages.success(request, f"Verification code sent to {phone_number}. Valid for 30 days.")
        
        return render(request, 'authentication/login.html', {
            'otp_sent': True, 
            'phone_number': phone_number, 
            'show_resend': True
        })

    return redirect('auth_portal:login_home')


def verify_otp_action(request):
    """Endpoint processing Phase 2: Validating OTP, checking profile completeness."""
    if request.method == 'POST':
        phone_number = request.POST.get('phone_number', '').strip()
        otp_code = request.POST.get('otp_code', '').strip()
        
        print(f"\n{'='*60}")
        print(f"[OTP VERIFY] Phone: {phone_number}, Code: {otp_code}")
        print(f"{'='*60}")
        
        user = None
        
        # TESTING BYPASS
        if TESTING_MASTER_OTP is not None and otp_code == TESTING_MASTER_OTP:
            print(f"[OTP VERIFY] Using testing bypass master code")
            try:
                profile = UserProfile.objects.get(phone_number=phone_number)
                user = profile.user
                print(f"[OTP VERIFY] Found user via bypass: {user.username}")
            except UserProfile.DoesNotExist:
                print(f"[OTP VERIFY] Profile not found for {phone_number}")
                messages.error(request, "Profile not found.")
                return redirect('auth_portal:login_home')
        else:
            # Verify OTP from database - DO NOT check is_used
            try:
                # Find the OTP record (not expired) - is_used doesn't matter
                otp_record = OtpCode.objects.filter(
                    phone_number=phone_number,
                    code=otp_code,
                    expires_at__gt=timezone.now()
                ).first()
                
                if otp_record:
                    print(f"[OTP VERIFY] Found valid OTP record #{otp_record.id}")
                    print(f"[OTP VERIFY] Expires at: {otp_record.expires_at}")
                    
                    # IMPORTANT: Do NOT mark as used - OTP can be reused until expiry
                    # otp_record.is_used = True  # REMOVED
                    # otp_record.save()  # REMOVED
                    print(f"[OTP VERIFY] OTP validated successfully (keeping active for future logins)")
                    
                    profile = UserProfile.objects.get(phone_number=phone_number)
                    user = profile.user
                    print(f"[OTP VERIFY] Found user: {user.username}")
                else:
                    # Check if there's an expired OTP
                    expired_otp = OtpCode.objects.filter(
                        phone_number=phone_number,
                        code=otp_code,
                        expires_at__lte=timezone.now()
                    ).first()
                    
                    if expired_otp:
                        print(f"[OTP VERIFY] OTP expired (expired at {expired_otp.expires_at})")
                        messages.error(request, "This code has expired. Please request a new one.")
                    else:
                        print(f"[OTP VERIFY] No valid OTP found for this code")
                        messages.error(request, "Invalid code. Please try again or request a new code.")
                    
                    return render(request, 'authentication/login.html', {
                        'otp_sent': True, 
                        'phone_number': phone_number, 
                        'show_resend': True
                    })
                    
            except UserProfile.DoesNotExist:
                print(f"[OTP VERIFY] Profile not found for {phone_number}")
                messages.error(request, "Profile not found.")
                return render(request, 'authentication/login.html', {'otp_sent': True, 'phone_number': phone_number})
        
        if user is not None:
            print(f"[OTP VERIFY] Logging in user: {user.username}")
            login(request, user, backend='authentication.backend.PhoneOTPBackend')
            
            if 'prefilled_phone' in request.session:
                del request.session['prefilled_phone']
            
            # Check if profile needs completion
            if hasattr(user, 'profile'):
                profile = user.profile
                if not profile.is_profile_complete:
                    print(f"[OTP VERIFY] Profile incomplete, showing update modal")
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return JsonResponse({'requires_profile_update': True, 'user_data': {
                            'first_name': user.first_name,
                            'last_name': user.last_name,
                            'email': user.email,
                            'phone': profile.phone_number,
                            'index_number': profile.index_number
                        }})
                    return render(request, 'authentication/login.html', {'show_profile_update': True, 'user': user})
            
            print(f"[OTP VERIFY] Redirecting to dashboard for role: {profile.role}")
            return redirect_to_dashboard(user.profile.role)
        else:
            print(f"[OTP VERIFY] Authentication failed")
            messages.error(request, "Authentication failed.")
            return render(request, 'authentication/login.html', {'otp_sent': True, 'phone_number': phone_number})
            
    return redirect('auth_portal:login_home')


@csrf_exempt
def resend_otp_action(request):
    """Endpoint to resend OTP - force send new code and delete old ones"""
    if request.method == 'POST':
        phone_number = request.POST.get('phone_number', '').strip()
        
        print(f"\n[RESEND OTP] Phone: {phone_number}")
        
        if not phone_number:
            return JsonResponse({'success': False, 'error': 'Phone number required'}, status=400)
        
        try:
            profile = UserProfile.objects.get(phone_number=phone_number)
            print(f"[RESEND OTP] Profile found: {profile.user.username}")
        except UserProfile.DoesNotExist:
            return JsonResponse({'success': False, 'error': 'Profile not found'}, status=404)
        
        # Delete all existing OTPs for this phone (clean slate)
        deleted_count = OtpCode.objects.filter(phone_number=phone_number).delete()
        print(f"[RESEND OTP] Deleted {deleted_count[0]} existing OTPs")
        
        # Generate new OTP
        otp = generate_otp()
        print(f"[RESEND OTP] Generated new OTP: {otp}")
        
        # Create new OTP (expires in 30 days)
        expires_at = timezone.now() + timedelta(seconds=OTP_EXPIRY_SECONDS)
        otp_record = OtpCode.objects.create(
            phone_number=phone_number,
            code=otp,
            expires_at=expires_at,
            is_used=False
        )
        print(f"[RESEND OTP] Created new OTP record #{otp_record.id}")
        
        # Send SMS
        sms_response = send_otp(phone_number, otp)
        
        if sms_response and sms_response.get('status') == 'error':
            error_msg = sms_response.get('message', 'Unknown error')
            if 'timeout' in error_msg.lower():
                return JsonResponse({'success': True, 'warning': 'Code may have been sent. Check your phone.'})
            return JsonResponse({'success': False, 'error': error_msg}, status=500)
        
        return JsonResponse({'success': True, 'message': 'New verification code sent'})
    
    return JsonResponse({'success': False, 'error': 'Invalid request'}, status=400)


@csrf_exempt
def update_profile_action(request):
    """Endpoint to update user profile information."""
    if not request.user.is_authenticated:
        return JsonResponse({'success': False, 'error': 'Not authenticated'}, status=401)
    
    if request.method == 'POST':
        try:
            data = json.loads(request.body) if request.headers.get('Content-Type') == 'application/json' else request.POST
        except:
            data = request.POST
        
        print(f"\n[PROFILE UPDATE] User: {request.user.username}")
        
        profile = request.user.profile
        user = request.user
        
        # Update user fields
        first_name = data.get('first_name', '').strip()
        last_name = data.get('last_name', '').strip()
        email = data.get('email', '').strip()
        
        if first_name:
            user.first_name = first_name
        if last_name:
            user.last_name = last_name
        if email:
            try:
                validate_email(email)
                user.email = email
            except ValidationError:
                pass
        
        user.save()
        
        # Update profile fields
        index_number = data.get('index_number', '').strip()
        if index_number:
            profile.index_number = index_number
        
        # Mark profile as complete
        profile.is_profile_complete = True
        profile.save()
        
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'success': True, 'redirect': redirect_to_dashboard_url(profile.role)})
        
        return redirect_to_dashboard(profile.role)
    
    return JsonResponse({'success': False, 'error': 'Invalid request'}, status=400)


@csrf_exempt
def skip_profile_update_action(request):
    """Allow user to skip profile update for now."""
    if not request.user.is_authenticated:
        return JsonResponse({'success': False, 'error': 'Not authenticated'}, status=401)
    
    if request.method == 'POST':
        profile = request.user.profile
        profile.is_profile_complete = True
        profile.save()
        
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'success': True, 'redirect': redirect_to_dashboard_url(profile.role)})
        
        return redirect_to_dashboard(profile.role)
    
    return JsonResponse({'success': False, 'error': 'Invalid request'}, status=400)


def logout_view(request):
    """Logout user and redirect to login page."""
    print(f"\n[LOGOUT] User: {request.user.username if request.user.is_authenticated else 'Anonymous'}")
    logout(request)
    return redirect('auth_portal:login_home')


def redirect_to_dashboard(role):
    """Maps authorized platform roles directly onto their target application namespaces."""
    if role == 'STUDENT':
        return redirect('workspace:student_dashboard')
    elif role == 'LECTURER':
        return redirect('workspace:supervisor_dashboard')
    elif role == 'COORDINATOR':
        return redirect('workspace:coordinator_dashboard')
    return redirect('auth_portal:login_home')


def redirect_to_dashboard_url(role):
    """Returns URL for dashboard based on role."""
    if role == 'STUDENT':
        return '/workspace/student/dashboard/'
    elif role == 'LECTURER':
        return '/workspace/supervisor/dashboard/'
    elif role == 'COORDINATOR':
        return '/workspace/coordinator/dashboard/'
    return '/'