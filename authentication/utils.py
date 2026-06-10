# authentication/utils.py
import requests
import random
import time
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
from .models import OtpCode

def generate_otp():
    return str(random.randint(100000, 999999))

def send_otp(phone, otp):
    url = "https://sms.arkesel.com/api/v2/sms/send"
    headers = {
        "api-key": settings.ARKESEL_API_KEY
    }
    payload = {
        "sender": settings.ARKESEL_SENDER_ID,
        "message": f"Your DocuMento OTP is {otp}. Valid for 5 minutes.",
        "recipients": [phone]
    }

    print(f"[UTILS] Sending OTP to {phone}...")
    
    expiry_time = timezone.now() + timedelta(minutes=5)
    db_record = OtpCode.objects.create(
        phone_number=phone,
        code=otp,
        expires_at=expiry_time,
        is_used=False
    )

    try:
        # Increased timeout to 10 seconds
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        print(f"[UTILS] OTP Response: {response.status_code}")
        return response.json()
        
    except requests.exceptions.Timeout:
        print(f"[UTILS] OTP timeout for {phone}")
        return {"status": "error", "message": "Timeout"}
        
    except Exception as e:
        print(f"[UTILS] OTP error: {str(e)}")
        return {"status": "error", "message": str(e)}


def send_custom_sms(phone, message):
    """Silent SMS sender - no user-facing errors, just returns status"""
    if not phone or not message:
        return {"status": "error", "message": "Missing phone or message"}
    
    url = "https://sms.arkesel.com/api/v2/sms/send"
    headers = {
        "api-key": settings.ARKESEL_API_KEY
    }
    payload = {
        "sender": settings.ARKESEL_SENDER_ID,
        "message": message[:160],  # Ensure message is not too long
        "recipients": [phone]
    }
    
    print(f"[SMS] Sending to {phone}: {message[:50]}...")
    
    try:
        # Increased timeout to 15 seconds for better chance of delivery
        response = requests.post(url, json=payload, headers=headers, timeout=15)
        
        print(f"[SMS] Response Status: {response.status_code}")
        print(f"[SMS] Response Body: {response.text[:200]}")
        
        if response.status_code == 200:
            return {"status": "success", "message": "SMS sent"}
        else:
            return {"status": "error", "message": f"HTTP {response.status_code}"}
        
    except requests.exceptions.Timeout:
        print(f"[SMS] Timeout for {phone} - API not responding")
        return {"status": "error", "message": "Timeout"}
        
    except requests.exceptions.ConnectionError as e:
        print(f"[SMS] Connection error for {phone}: {str(e)}")
        return {"status": "error", "message": "Connection error"}
        
    except Exception as e:
        print(f"[SMS] Failed for {phone}: {str(e)}")
        return {"status": "error", "message": str(e)}