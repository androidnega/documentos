# authentication/backend.py
from django.contrib.auth.backends import BaseBackend
from django.contrib.auth.models import User
from django.utils import timezone
from .models import UserProfile, OtpCode

class PhoneOTPBackend(BaseBackend):
    """
    Custom authentication backend that verifies users using phone number and OTP code.
    OTP codes remain valid until they expire (30 days), not just single-use.
    """
    
    def authenticate(self, request, phone_number=None, otp_code=None, **kwargs):
        """
        Authenticate a user by phone number and OTP code.
        
        Args:
            request: The HTTP request
            phone_number: User's phone number
            otp_code: 6-digit OTP code
            
        Returns:
            User object if authentication succeeds, None otherwise
        """
        if not phone_number or not otp_code:
            print("[BACKEND] Missing phone_number or otp_code")
            return None

        print(f"[BACKEND] Authenticating phone: {phone_number}")
        
        try:
            # Find user profile by phone number
            profile = UserProfile.objects.get(phone_number=phone_number)
            print(f"[BACKEND] Found profile for: {profile.user.username}")
            
            # Look for valid OTP (not expired)
            # Note: We do NOT check is_used - OTPs can be reused until expiry
            valid_otp = OtpCode.objects.filter(
                phone_number=phone_number,
                code=otp_code,
                expires_at__gt=timezone.now()
            ).first()

            if valid_otp:
                print(f"[BACKEND] Valid OTP found - expires at {valid_otp.expires_at}")
                
                # DO NOT mark OTP as used - keep it valid for future logins
                # valid_otp.is_used = True  # REMOVED - OTP stays active
                # valid_otp.save()  # REMOVED
                
                # Mark profile as verified if not already
                if not profile.is_verified:
                    print("[BACKEND] Marking profile as verified")
                    profile.is_verified = True
                    profile.save()

                print(f"[BACKEND] Authentication successful for: {profile.user.username}")
                return profile.user
            else:
                print("[BACKEND] No valid OTP found - code may be expired or incorrect")
            
        except UserProfile.DoesNotExist:
            print(f"[BACKEND] No profile found for phone: {phone_number}")
            return None
        
        return None

    def get_user(self, user_id):
        """
        Retrieve a user by ID (required by Django).
        
        Args:
            user_id: User's primary key
            
        Returns:
            User object if found, None otherwise
        """
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None