# core/middleware.py
from django.http import JsonResponse
from django.urls import reverse
from institutions.models import SystemControl

class SystemGuardMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # 1. Fetch our active system configurations safely
        config = SystemControl.objects.first()
        if not config:
            return self.get_response(request)

        # 2. Bypass restrictions for the Django Admin panel (so you don't lock yourself out)
        if request.path.startswith('/admin') or request.path.startswith('/api/auth/otp'):
            return self.get_response(request)

        # 3. Handle System States
        if config.status == 'OFFLINE':
            return JsonResponse({'status': 'critical', 'message': 'System is completely offline.'}, status=503)
            
        if config.status == 'MAINTENANCE':
            return JsonResponse({'status': 'maintenance', 'message': config.maintenance_message}, status=503)

        # Check if user is authenticated for deep inspection
        if request.user.is_authenticated and hasattr(request.user, 'profile'):
            profile = request.user.profile
            user_role = profile.role

            # 4. Handle Role-Based System Bans
            if config.block_students and user_role == 'STUDENT':
                return JsonResponse({'status': 'blocked', 'message': 'Access for students is suspended.'}, status=403)
            if config.block_lecturers and user_role == 'LECTURER':
                return JsonResponse({'status': 'blocked', 'message': 'Access for lecturers is suspended.'}, status=403)
            if config.block_coordinators and user_role == 'COORDINATOR':
                return JsonResponse({'status': 'blocked', 'message': 'Access for coordinators is suspended.'}, status=403)

            # 5. Handle Multi-Tenancy Blocks (Universities and Departments)
            if config.blocked_universities.filter(id=profile.university_id).exists():
                return JsonResponse({'status': 'restricted', 'message': 'Your institution has been temporarily locked out.'}, status=403)
                
            if config.blocked_departments.filter(id=profile.department_id).exists():
                return JsonResponse({'status': 'restricted', 'message': 'Your department has been temporarily locked out.'}, status=403)

            # 6. Intercept Actions (Read-Only Moderation Mode or Specific Feature Drops)
            if config.status == 'MODERATION' and request.method not in ['GET', 'HEAD', 'OPTIONS']:
                return JsonResponse({'status': 'moderation', 'message': 'System is under structural moderation. Write commands are currently rejected.'}, status=403)

            # Target Upload Constraints explicitly
            if 'upload' in request.path.lower() and not config.allow_proposal_uploads:
                if request.method == 'POST' and user_role == 'STUDENT':
                    return JsonResponse({'status': 'frozen', 'message': 'The deadline has passed or uploads have been paused by management.'}, status=400)

            # Target Group Creation constraints explicitly
            if 'group' in request.path.lower() and not config.allow_group_formation:
                if request.method == 'POST':
                    return JsonResponse({'status': 'frozen', 'message': 'Group formations are locked out right now.'}, status=400)

        return self.get_response(request)