# workspace/coordinator_views.py
import csv
import io
import xlsxwriter
from io import BytesIO
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.models import User
from django.contrib import messages
from django.utils import timezone
from django.db.models import Q, Count, Avg, Sum, Prefetch, Sum as SumAggregate
from django.core.paginator import Paginator
from django.http import JsonResponse, HttpResponse
from django.template.loader import get_template
from authentication.models import UserProfile, StudentCategory
from authentication.utils import send_custom_sms
from institutions.models import AcademicYear, Department
from .models import StudentGroup, Project, SentSMSLog, GroupNotification
from docx import Document
from docx.shared import Inches, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from datetime import datetime

def get_coordinator_profile(user):
    """Helper to ensure user is logged in as an authorized Coordinator."""
    if user.is_authenticated and hasattr(user, 'profile') and user.profile.role == 'COORDINATOR':
        return user.profile
    return None

def coordinator_dashboard_view(request):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator:
        messages.error(request, "Access denied. Coordinator authorization required.")
        return redirect('auth_portal:login_home')

    dept = coordinator.department
    univ = coordinator.university

    # --- SUPERVISOR ANALYTICS CARD: Get all lecturers with student counts ---
    # Get filter parameters for supervisors
    sup_search = request.GET.get('sup_search', '').strip()
    sup_year = request.GET.get('sup_year', '').strip()
    sup_category = request.GET.get('sup_category', '').strip()
    
    # Base queryset for lecturers
    lecturers_queryset = UserProfile.objects.filter(
        role='LECTURER',
        department=dept,
        user__is_active=True
    ).select_related('user', 'department')
    
    # Annotate each lecturer with total students assigned
    lecturers_queryset = lecturers_queryset.annotate(
        total_assigned_students=Count('supervised_projects__group__members', distinct=True),
        total_supervised_projects=Count('supervised_projects', distinct=True),
        total_approved_projects=Count('supervised_projects', filter=Q(supervised_projects__status='APPROVED'), distinct=True),
        total_pending_projects=Count('supervised_projects', filter=Q(supervised_projects__status='PENDING'), distinct=True)
    )
    
    # Apply filters to supervisors
    if sup_search:
        lecturers_queryset = lecturers_queryset.filter(
            Q(user__first_name__icontains=sup_search) |
            Q(user__last_name__icontains=sup_search) |
            Q(user__username__icontains=sup_search) |
            Q(phone_number__icontains=sup_search) |
            Q(index_number__icontains=sup_search)
        )
    
    # Filter by academic year
    if sup_year:
        lecturers_queryset = lecturers_queryset.filter(
            supervised_projects__group__academic_year_id=sup_year
        ).distinct()
        lecturers_queryset = lecturers_queryset.annotate(
            total_assigned_students=Count('supervised_projects__group__members', 
                                filter=Q(supervised_projects__group__academic_year_id=sup_year), 
                                distinct=True),
            total_supervised_projects=Count('supervised_projects', 
                               filter=Q(supervised_projects__group__academic_year_id=sup_year), 
                               distinct=True),
            total_approved_projects=Count('supervised_projects', 
                                  filter=Q(supervised_projects__status='APPROVED', 
                                          supervised_projects__group__academic_year_id=sup_year), 
                                  distinct=True),
            total_pending_projects=Count('supervised_projects', 
                                 filter=Q(supervised_projects__status='PENDING', 
                                         supervised_projects__group__academic_year_id=sup_year), 
                                 distinct=True)
        )
    
    # Filter by student category
    if sup_category:
        lecturers_queryset = lecturers_queryset.filter(
            supervised_projects__group__members__student_category_id=sup_category
        ).distinct()
        lecturers_queryset = lecturers_queryset.annotate(
            total_assigned_students=Count('supervised_projects__group__members', 
                                filter=Q(supervised_projects__group__members__student_category_id=sup_category), 
                                distinct=True),
            total_supervised_projects=Count('supervised_projects', distinct=True),
            total_approved_projects=Count('supervised_projects', 
                                  filter=Q(supervised_projects__status='APPROVED'), 
                                  distinct=True),
            total_pending_projects=Count('supervised_projects', 
                                 filter=Q(supervised_projects__status='PENDING'), 
                                 distinct=True)
        )
    
    # Order by total students descending
    lecturers_queryset = lecturers_queryset.order_by('-total_assigned_students', 'user__first_name')
    
    # Paginate supervisors
    supervisor_paginator = Paginator(lecturers_queryset, 10)
    supervisors_page = supervisor_paginator.get_page(request.GET.get('sup_page', 1))
    
    # Calculate supervisor statistics
    supervisor_stats = {
        'total_supervisors': lecturers_queryset.count(),
        'total_students_assigned': lecturers_queryset.aggregate(total=SumAggregate('total_assigned_students'))['total'] or 0,
        'avg_students_per_supervisor': lecturers_queryset.aggregate(avg=Avg('total_assigned_students'))['avg'] or 0,
        'total_projects_supervised': lecturers_queryset.aggregate(total=SumAggregate('total_supervised_projects'))['total'] or 0,
    }

    # --- PROJECTS: Search, Filter, Status Tracking, & Pagination ---
    project_queryset = Project.objects.filter(
        group__created_by__department=dept
    ).select_related('group').prefetch_related('supervisors', 'group__members', 'proposals').order_by('-created_at')
    
    project_queryset = project_queryset.annotate(
        total_members=Count('group__members'),
        supervisor_count=Count('supervisors')
    )
    
    p_search = request.GET.get('p_search', '').strip()
    p_status = request.GET.get('p_status', '').strip()
    p_year = request.GET.get('p_year', '').strip()
    
    if p_search:
        project_queryset = project_queryset.filter(
            Q(title__icontains=p_search) | 
            Q(description__icontains=p_search) |
            Q(group__name__icontains=p_search)
        )
    if p_status:
        project_queryset = project_queryset.filter(status=p_status)
    if p_year:
        project_queryset = project_queryset.filter(group__academic_year_id=p_year)
    
    project_paginator = Paginator(project_queryset, 10)
    projects = project_paginator.get_page(request.GET.get('p_page', 1))
    
    project_stats = {
        'total': project_queryset.count(),
        'pending': project_queryset.filter(status='PENDING').count(),
        'approved': project_queryset.filter(status='APPROVED').count(),
        'rejected': project_queryset.filter(status='REJECTED').count(),
        'avg_supervisors': project_queryset.aggregate(Avg('supervisor_count'))['supervisor_count__avg'] or 0,
    }

    # --- FIX: Prefetch notifications for ALL groups associated with projects ---
    # Get all unique group IDs from the projects queryset
    project_group_ids = set()
    for project in projects:
        if project.group_id:
            project_group_ids.add(project.group_id)
    
    if project_group_ids:
        # Get all notifications for these groups
        project_group_notifications = GroupNotification.objects.filter(
            group_id__in=project_group_ids
        ).select_related('group', 'sent_by__user').order_by('-created_at')
        
        # Group notifications by group_id
        project_notifications_by_group = {}
        for notification in project_group_notifications:
            if notification.group_id not in project_notifications_by_group:
                project_notifications_by_group[notification.group_id] = []
            project_notifications_by_group[notification.group_id].append(notification)
        
        # Attach notification_list to each project's group
        for project in projects:
            if project.group_id in project_notifications_by_group:
                project.group.notification_list = project_notifications_by_group.get(project.group_id, [])[:5]
            else:
                project.group.notification_list = []
    else:
        for project in projects:
            project.group.notification_list = []

    # --- USER PROFILES: Search, Filter, & Pagination ---
    user_queryset = UserProfile.objects.filter(department=dept, university=univ).exclude(role='COORDINATOR').order_by('user__username')
    u_search = request.GET.get('u_search', '').strip()
    u_role = request.GET.get('u_role', '').strip()
    
    if u_search:
        user_queryset = user_queryset.filter(
            Q(user__username__icontains=u_search) | 
            Q(user__first_name__icontains=u_search) |
            Q(user__last_name__icontains=u_search) |
            Q(phone_number__icontains=u_search)
        )
    if u_role:
        user_queryset = user_queryset.filter(role=u_role)

    user_paginator = Paginator(user_queryset, 10)
    profiles = user_paginator.get_page(request.GET.get('u_page', 1))

    # Get all available lecturers for the department
    all_lecturers = UserProfile.objects.filter(
        role='LECTURER', 
        department=dept,
        user__is_active=True
    ).select_related('user', 'department').order_by('user__first_name', 'user__last_name')

    # Get all coordinators for SMS targeting
    coordinators = UserProfile.objects.filter(
        role='COORDINATOR',
        department=dept,
        user__is_active=True
    ).select_related('user')

    # Get all students
    all_students = UserProfile.objects.filter(
        department=dept, 
        role='STUDENT', 
        user__is_active=True
    ).select_related('user', 'academic_year', 'student_category')

    # Get unassigned students
    unassigned_students = UserProfile.objects.filter(
        department=dept, 
        role='STUDENT', 
        project_groups__isnull=True, 
        user__is_active=True
    ).select_related('user')

    # --- STUDENT GROUPS: Search, Filter, & Pagination ---
    groups_queryset = StudentGroup.objects.filter(created_by__department=dept).order_by('-created_at')
    g_search = request.GET.get('g_search', '').strip()
    g_year = request.GET.get('g_year', '').strip()
    
    if g_search:
        groups_queryset = groups_queryset.filter(
            Q(name__icontains=g_search) |
            Q(created_by__user__username__icontains=g_search) |
            Q(created_by__user__first_name__icontains=g_search)
        )
    if g_year:
        groups_queryset = groups_queryset.filter(academic_year_id=g_year)
    
    groups_paginator = Paginator(groups_queryset, 2)
    groups = groups_paginator.get_page(request.GET.get('g_page', 1))
    
    # Prefetch notifications for student groups
    group_ids = [group.id for group in groups]
    if group_ids:
        all_notifications = GroupNotification.objects.filter(
            group_id__in=group_ids
        ).select_related('group', 'sent_by__user').order_by('-created_at')
        
        notifications_by_group = {}
        for notification in all_notifications:
            if notification.group_id not in notifications_by_group:
                notifications_by_group[notification.group_id] = []
            notifications_by_group[notification.group_id].append(notification)
        
        for group in groups:
            group.notification_list = notifications_by_group.get(group.id, [])[:5]
    else:
        for group in groups:
            group.notification_list = []

    # Get student categories
    student_categories = StudentCategory.objects.filter(
        Q(department=dept) | Q(department__isnull=True)
    ).distinct()

    all_student_categories = StudentCategory.objects.filter(
        Q(department=dept) | Q(department__isnull=True)
    ).distinct()

    context = {
        'coordinator': coordinator,
        'projects': projects,
        'project_stats': project_stats,
        'profiles': profiles,
        'groups': groups,
        'lecturers': all_lecturers,
        'coordinators': coordinators,
        'all_students': all_students,
        'unassigned_students': unassigned_students,
        'academic_years': AcademicYear.objects.all().order_by('-name'),
        'student_categories': student_categories,
        
        # Supervisor analytics data
        'supervisors': supervisors_page,
        'supervisor_stats': supervisor_stats,
        'all_student_categories': all_student_categories,
        
        # Search/filter values
        'p_search': p_search, 
        'p_status': p_status, 
        'p_year': p_year,
        'u_search': u_search, 
        'u_role': u_role,
        'g_search': g_search,
        'g_year': g_year,
        'sup_search': sup_search,
        'sup_year': sup_year,
        'sup_category': sup_category,
    }
    return render(request, 'workspace/coordinator_dashboard.html', context)

def update_project_status_view(request, project_id):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator: 
        messages.error(request, "Authorization required.")
        return redirect('auth_portal:login_home')

    project = get_object_or_404(Project, id=project_id, group__created_by__department=coordinator.department)
    
    if request.method == 'POST':
        action = request.POST.get('action')
        if action in ['APPROVED', 'REJECTED', 'PENDING']:
            old_status = project.status
            project.status = action
            if action == 'APPROVED':
                project.approved_at = timezone.now()
                project.coordinator = coordinator
            project.save()
            messages.success(request, f"Project '{project.title}' status changed from {old_status} to {action}.")
        
        selected_supervisor_ids = request.POST.getlist('supervisors')
        selected_supervisor_ids = [sid for sid in selected_supervisor_ids if sid]
        
        if selected_supervisor_ids:
            supervisor_profiles = UserProfile.objects.filter(
                id__in=selected_supervisor_ids,
                role='LECTURER',
                department=coordinator.department
            )
            
            if supervisor_profiles.exists():
                project.supervisors.set(supervisor_profiles)
                messages.success(request, f"Assigned {supervisor_profiles.count()} supervisor(s).")
            else:
                messages.warning(request, "No valid supervisors found.")
        else:
            if project.supervisors.exists():
                project.supervisors.clear()
                messages.info(request, "Supervisors cleared.")
            
    return redirect('workspace:coordinator_dashboard')

def group_crud_view(request, group_id=None):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator: 
        return redirect('auth_portal:login_home')

    if request.method == 'POST':
        action = request.POST.get('action')
        group_name = request.POST.get('group_name')
        creator_id = request.POST.get('group_creator')
        academic_year_id = request.POST.get('academic_year')

        if action == 'create':
            creator_profile = get_object_or_404(UserProfile, id=creator_id, department=coordinator.department)
            ay = get_object_or_404(AcademicYear, id=academic_year_id)
            
            existing_group = StudentGroup.objects.filter(
                created_by=creator_profile,
                academic_year=ay
            ).first()
            
            if existing_group:
                messages.error(request, f"{creator_profile.user.get_full_name()} already has a group '{existing_group.name}' in {ay.name}. A student cannot create more than one group per academic year.")
                return redirect('workspace:coordinator_dashboard')
            
            new_group = StudentGroup.objects.create(name=group_name, created_by=creator_profile, academic_year=ay)
            student_ids = request.POST.getlist('members')
            if student_ids:
                members = UserProfile.objects.filter(id__in=student_ids, department=coordinator.department)
                new_group.members.add(*members)
                messages.success(request, f"Created group '{new_group.name}' with {members.count()} members")
            else:
                messages.success(request, f"Created group '{new_group.name}'")

        elif action == 'update' and group_id:
            group = get_object_or_404(StudentGroup, id=group_id, created_by__department=coordinator.department)
            ay = get_object_or_404(AcademicYear, id=academic_year_id)
            
            new_creator_id = request.POST.get('group_creator')
            if new_creator_id and str(group.created_by.id) != new_creator_id:
                new_creator = get_object_or_404(UserProfile, id=new_creator_id, department=coordinator.department)
                existing_group = StudentGroup.objects.filter(
                    created_by=new_creator,
                    academic_year=ay
                ).exclude(id=group.id).first()
                
                if existing_group:
                    messages.error(request, f"{new_creator.user.get_full_name()} already has a group '{existing_group.name}' in {ay.name}. Cannot assign as leader.")
                    return redirect('workspace:coordinator_dashboard')
                group.created_by = new_creator
            
            group.name = group_name
            group.academic_year = ay
            group.save()
            
            student_ids = request.POST.getlist('members')
            group.members.set(UserProfile.objects.filter(id__in=student_ids, department=coordinator.department))
            messages.success(request, f"Updated group '{group.name}'")

        elif action == 'delete' and group_id:
            group = get_object_or_404(StudentGroup, id=group_id, created_by__department=coordinator.department)
            group_name = group.name
            group.delete()
            messages.success(request, f"Deleted group '{group_name}'.")

    return redirect('workspace:coordinator_dashboard')

def notify_group_view(request, group_id):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator:
        messages.error(request, "Authorization required.")
        return redirect('auth_portal:login_home')
    
    group = get_object_or_404(StudentGroup, id=group_id, created_by__department=coordinator.department)
    
    if request.method == 'POST':
        message = request.POST.get('notification_message', '').strip()
        if message:
            GroupNotification.objects.create(
                group=group,
                sent_by=coordinator,
                message=message
            )
            
            sent_count = 0
            failed_count = 0
            
            for member in group.members.filter(user__is_active=True):
                if member.phone_number:
                    try:
                        send_custom_sms(member.phone_number, f"[Group: {group.name}] {message}")
                        sent_count += 1
                    except Exception as e:
                        failed_count += 1
            
            if sent_count > 0:
                messages.success(request, f"Notification sent to {sent_count} group members. Failed: {failed_count}")
            else:
                messages.warning(request, "No SMS messages were sent. Please check member phone numbers.")
        else:
            messages.error(request, "Please enter a message to send.")
    
    return redirect('workspace:coordinator_dashboard')

def upload_csv_chunk_view(request):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator:
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    if request.method == 'POST' and request.FILES.get('csv_chunk'):
        target_role = request.POST.get('target_role')
        chunk_file = request.FILES['csv_chunk']
        is_first_chunk = request.POST.get('is_first_chunk', 'false') == 'true'

        ay_profile, cat_profile = None, None
        if target_role == 'STUDENT':
            ay_id = request.POST.get('academic_year')
            cat_id = request.POST.get('student_category')
            if not ay_id or not cat_id:
                return JsonResponse({'error': 'Missing student metadata.'}, status=400)
            ay_profile = AcademicYear.objects.filter(id=ay_id).first()
            cat_profile = StudentCategory.objects.filter(id=cat_id).first()

        try:
            io_string = io.StringIO(chunk_file.read().decode('UTF-8'))
            
            if is_first_chunk:
                next(io_string, None)

            created_counter = 0
            skipped_counter = 0
            errors = []

            for row_num, row in enumerate(csv.reader(io_string, delimiter=','), start=2):
                if not row or len(row) < 4:
                    continue
                
                identifier = row[0].strip() if len(row) > 0 else ''
                phone = row[1].strip() if len(row) > 1 else ''
                first_name = row[2].strip() if len(row) > 2 else 'Imported'
                last_name = row[3].strip() if len(row) > 3 else 'User'
                
                if not identifier or not phone:
                    errors.append(f"Row {row_num}: Missing identifier or phone number")
                    continue
                
                username = phone.replace('+', '').replace('-', '').replace(' ', '')
                
                if not User.objects.filter(username=username).exists():
                    try:
                        new_user = User(
                            username=username,
                            first_name=first_name,
                            last_name=last_name
                        )
                        new_user.set_unusable_password()
                        new_user.save()
                        
                        UserProfile.objects.create(
                            user=new_user,
                            university=coordinator.university,
                            department=coordinator.department,
                            phone_number=phone,
                            index_number=identifier if target_role == 'STUDENT' else identifier,
                            role=target_role,
                            is_verified=True,
                            academic_year=ay_profile if target_role == 'STUDENT' else None,
                            student_category=cat_profile if target_role == 'STUDENT' else None
                        )
                        created_counter += 1
                    except Exception as e:
                        errors.append(f"Row {row_num}: {str(e)}")
                        skipped_counter += 1
                else:
                    skipped_counter += 1

            return JsonResponse({
                'status': 'success',
                'inserted': created_counter,
                'skipped': skipped_counter,
                'errors': errors[:10],
                'message': f"Added {created_counter} accounts. Skipped {skipped_counter}."
            }, status=200)

        except Exception as e:
            return JsonResponse({'error': f"Failed to process: {str(e)}"}, status=500)

    return JsonResponse({'error': 'Invalid request.'}, status=400)

def toggle_user_status_view(request, profile_id):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator: 
        return redirect('auth_portal:login_home')

    profile = get_object_or_404(UserProfile, id=profile_id, department=coordinator.department)
    action = request.POST.get('action')
    
    if action == 'toggle_active':
        profile.user.is_active = not profile.user.is_active
        profile.user.save()
        status = "activated" if profile.user.is_active else "deactivated"
        messages.success(request, f"User '{profile.user.username}' {status}.")
    elif action == 'delete_user':
        username = profile.user.username
        profile.user.delete()
        messages.success(request, f"Deleted user '{username}'.")
        
    return redirect('workspace:coordinator_dashboard')

def send_broadcast_sms_view(request):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator: 
        messages.error(request, "Authorization required.")
        return redirect('auth_portal:login_home')

    if request.method == 'POST':
        message_body = request.POST.get('message_body', '').strip()
        target_role = request.POST.get('target_role', 'student')
        filter_year = request.POST.get('filter_year', '')
        
        recipient_profiles = []
        
        if target_role == 'student':
            individual_id = request.POST.get('target_individual', '')
            if individual_id:
                student = UserProfile.objects.filter(
                    id=individual_id, 
                    department=coordinator.department,
                    role='STUDENT'
                ).first()
                if student:
                    recipient_profiles.append(student)
            else:
                recipients = UserProfile.objects.filter(
                    department=coordinator.department,
                    role='STUDENT',
                    user__is_active=True
                )
                if filter_year:
                    recipients = recipients.filter(academic_year_id=filter_year)
                recipient_profiles = list(recipients)
                
        elif target_role == 'lecturer':
            individual_id = request.POST.get('target_lecturer', '')
            if individual_id:
                lecturer = UserProfile.objects.filter(
                    id=individual_id,
                    department=coordinator.department,
                    role='LECTURER'
                ).first()
                if lecturer:
                    recipient_profiles.append(lecturer)
            else:
                recipient_profiles = list(UserProfile.objects.filter(
                    department=coordinator.department,
                    role='LECTURER',
                    user__is_active=True
                ))
                
        elif target_role == 'coordinator':
            individual_id = request.POST.get('target_coordinator', '')
            if individual_id:
                coordinator_user = UserProfile.objects.filter(
                    id=individual_id,
                    department=coordinator.department,
                    role='COORDINATOR'
                ).first()
                if coordinator_user:
                    recipient_profiles.append(coordinator_user)
            else:
                recipient_profiles = list(UserProfile.objects.filter(
                    department=coordinator.department,
                    role='COORDINATOR',
                    user__is_active=True
                ))
        
        sent_count = 0
        failed_count = 0
        
        for recipient in recipient_profiles:
            if recipient.phone_number:
                try:
                    send_custom_sms(recipient.phone_number, message_body)
                    sent_count += 1
                except Exception as e:
                    failed_count += 1
        
        if sent_count > 0:
            messages.success(request, f"Sent {sent_count} SMS messages to {target_role}s. Failed: {failed_count}")
        else:
            messages.warning(request, f"No SMS messages sent. Failed: {failed_count}")
            
    return redirect('workspace:coordinator_dashboard')
# ============================================================================
# DOWNLOAD FUNCTIONS
# ============================================================================

def download_projects_csv(request):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator:
        return redirect('auth_portal:login_home')
    
    filter_year = request.GET.get('year', '')
    filter_status = request.GET.get('status', '')
    filter_supervisor = request.GET.get('supervisor', '')
    
    projects = Project.objects.filter(group__created_by__department=coordinator.department)
    
    if filter_year:
        projects = projects.filter(group__academic_year_id=filter_year)
    if filter_status:
        projects = projects.filter(status=filter_status)
    if filter_supervisor:
        projects = projects.filter(supervisors__id=filter_supervisor)
    
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="projects_report_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv"'
    
    writer = csv.writer(response)
    writer.writerow([
        'Project Title', 'Group Name', 'Status', 'Created Date', 'Approved Date',
        'Supervisors', 'Group Members Count', 'Group Members List', 'Academic Year',
        'Student Categories'
    ])
    
    for project in projects:
        members_list = ', '.join([f"{m.user.get_full_name()} ({m.index_number})" for m in project.group.members.all()])
        supervisors_list = ', '.join([s.user.get_full_name() for s in project.supervisors.all()])
        categories = ', '.join(set([m.student_category.name for m in project.group.members.all() if m.student_category]))
        
        writer.writerow([
            project.title,
            project.group.name,
            project.get_status_display(),
            project.created_at.strftime('%Y-%m-%d %H:%M'),
            project.approved_at.strftime('%Y-%m-%d %H:%M') if project.approved_at else '',
            supervisors_list,
            project.group.members.count(),
            members_list,
            project.group.academic_year.name,
            categories
        ])
    
    return response


def download_projects_word(request):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator:
        return redirect('auth_portal:login_home')
    
    filter_year = request.GET.get('year', '')
    filter_status = request.GET.get('status', '')
    filter_supervisor = request.GET.get('supervisor', '')
    
    projects = Project.objects.filter(group__created_by__department=coordinator.department)
    
    if filter_year:
        projects = projects.filter(group__academic_year_id=filter_year)
    if filter_status:
        projects = projects.filter(status=filter_status)
    if filter_supervisor:
        projects = projects.filter(supervisors__id=filter_supervisor)
    
    document = Document()
    
    style = document.styles['Normal']
    style.paragraph_format.space_before = Pt(0)
    style.paragraph_format.space_after = Pt(0)
    style.paragraph_format.line_spacing = 1
    
    title = document.add_heading(f'Projects Report - {coordinator.department.name}', 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    document.add_paragraph(f'Generated on: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
    document.add_paragraph(f'University: {coordinator.university.name}')
    document.add_paragraph(f'Department: {coordinator.department.name}')
    
    document.add_heading('Summary', level=1)
    document.add_paragraph(f'Total Projects: {projects.count()}')
    document.add_paragraph(f'Pending: {projects.filter(status="PENDING").count()}')
    document.add_paragraph(f'Approved: {projects.filter(status="APPROVED").count()}')
    document.add_paragraph(f'Rejected: {projects.filter(status="REJECTED").count()}')
    
    document.add_heading('Project Details', level=1)
    
    table = document.add_table(rows=1, cols=8)
    table.style = 'Table Grid'
    
    header_cells = table.rows[0].cells
    headers = ['No.', 'Title', 'Group', 'Status', 'Created', 'Supervisors', 'Members', 'Categories']
    for i, header in enumerate(headers):
        header_cells[i].text = header
        header_cells[i].paragraphs[0].runs[0].font.bold = True
    
    for idx, project in enumerate(projects, 1):
        row_cells = table.add_row().cells
        row_cells[0].text = str(idx)
        row_cells[1].text = project.title
        row_cells[2].text = project.group.name
        row_cells[3].text = project.get_status_display()
        row_cells[4].text = project.created_at.strftime('%Y-%m-%d')
        row_cells[5].text = ', '.join([s.user.get_full_name() for s in project.supervisors.all()])
        row_cells[6].text = str(project.group.members.count())
        categories = ', '.join(set([m.student_category.name for m in project.group.members.all() if m.student_category]))
        row_cells[7].text = categories
    
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
    response['Content-Disposition'] = f'attachment; filename="projects_report_{datetime.now().strftime("%Y%m%d_%H%M%S")}.docx"'
    document.save(response)
    return response


def download_lecturer_report_word(request):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator:
        return redirect('auth_portal:login_home')
    
    filter_lecturer = request.GET.get('lecturer', '')
    
    if filter_lecturer:
        lecturers = UserProfile.objects.filter(id=filter_lecturer, department=coordinator.department, role='LECTURER')
    else:
        lecturers = UserProfile.objects.filter(department=coordinator.department, role='LECTURER')
    
    document = Document()
    
    style = document.styles['Normal']
    style.paragraph_format.space_before = Pt(0)
    style.paragraph_format.space_after = Pt(0)
    style.paragraph_format.line_spacing = 1
    
    for lecturer_idx, lecturer in enumerate(lecturers, 1):
        projects = Project.objects.filter(supervisors=lecturer, group__created_by__department=coordinator.department)
        
        total_students = 0
        for project in projects:
            total_students += project.group.members.count()
        
        document.add_heading(f'{lecturer_idx}. {lecturer.user.get_full_name()}', level=1)
        
        document.add_heading('Statistics', level=2)
        document.add_paragraph(f'Total Projects Supervised: {projects.count()}')
        document.add_paragraph(f'Total Students: {total_students}')
        document.add_paragraph(f'Approved Projects: {projects.filter(status="APPROVED").count()}')
        document.add_paragraph(f'Pending Projects: {projects.filter(status="PENDING").count()}')
        
        if projects.exists():
            document.add_heading('Supervised Projects', level=2)
            table = document.add_table(rows=1, cols=6)
            table.style = 'Table Grid'
            
            header_cells = table.rows[0].cells
            headers = ['No.', 'Project Title', 'Group', 'Status', 'Members', 'Created']
            for i, header in enumerate(headers):
                header_cells[i].text = header
                header_cells[i].paragraphs[0].runs[0].font.bold = True
            
            for project_idx, project in enumerate(projects, 1):
                row_cells = table.add_row().cells
                row_cells[0].text = str(project_idx)
                row_cells[1].text = project.title
                row_cells[2].text = project.group.name
                row_cells[3].text = project.get_status_display()
                row_cells[4].text = str(project.group.members.count())
                row_cells[5].text = project.created_at.strftime('%Y-%m-%d')
        
        document.add_heading('Signatures', level=2)
        
        sig_table = document.add_table(rows=2, cols=2)
        sig_table.style = 'Table Grid'
        
        sup_sig_cell = sig_table.cell(0, 0)
        sup_sig_cell.text = 'SUPERVISOR SIGNATURE'
        sup_sig_cell.paragraphs[0].runs[0].font.bold = True
        sup_sig_cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        sup_sig_cell.add_paragraph('_________________________')
        sup_sig_cell.add_paragraph(f'Name: {lecturer.user.get_full_name()}')
        sup_sig_cell.add_paragraph('Date: ___________')
        
        hod_sig_cell = sig_table.cell(0, 1)
        hod_sig_cell.text = 'HEAD OF DEPARTMENT SIGNATURE'
        hod_sig_cell.paragraphs[0].runs[0].font.bold = True
        hod_sig_cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        hod_sig_cell.add_paragraph('_________________________')
        hod_sig_cell.add_paragraph('Name: ')
        hod_sig_cell.add_paragraph('Date: ___________')
        
        if lecturer_idx < lecturers.count():
            document.add_page_break()
    
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
    response['Content-Disposition'] = f'attachment; filename="lecturer_report_{datetime.now().strftime("%Y%m%d_%H%M%S")}.docx"'
    document.save(response)
    return response


def download_full_report_word(request):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator:
        return redirect('auth_portal:login_home')
    
    document = Document()
    
    # Set paragraph spacing to 0 for tighter layout
    style = document.styles['Normal']
    style.paragraph_format.space_before = Pt(0)
    style.paragraph_format.space_after = Pt(0)
    style.paragraph_format.line_spacing = 1
    
    heading_style = document.styles['Heading 1']
    heading_style.paragraph_format.space_before = Pt(6)
    heading_style.paragraph_format.space_after = Pt(6)
    
    heading2_style = document.styles['Heading 2']
    heading2_style.paragraph_format.space_before = Pt(4)
    heading2_style.paragraph_format.space_after = Pt(4)
    
    # ========================================================================
    # PAGE 1: COVER PAGE & CLAIM FORM
    # ========================================================================
    
    uni_title = document.add_heading(coordinator.university.name.upper(), 0)
    uni_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    dept_title = document.add_heading(coordinator.department.name.upper(), 1)
    dept_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    report_title = document.add_heading('SUPERVISOR ALLOCATION CLAIM FORM', 2)
    report_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
   
    
    # ========================================================================
    # CLAIM FORM SECTION
    # ========================================================================
    
    lecturers = UserProfile.objects.filter(
        department=coordinator.department, 
        role='LECTURER'
    ).order_by('user__first_name')
    
    supervisor_data = []
    for lecturer in lecturers:
        projects = Project.objects.filter(
            supervisors=lecturer, 
            group__created_by__department=coordinator.department
        )
        
        category_counts = {}
        total_students = 0
        
        for project in projects:
            for member in project.group.members.all():
                total_students += 1
                cat_name = member.student_category.name if member.student_category else 'Uncategorized'
                category_counts[cat_name] = category_counts.get(cat_name, 0) + 1
        
        supervisor_data.append({
            'lecturer': lecturer,
            'total_students': total_students,
            'category_counts': category_counts,
            'projects_count': projects.count()
        })
    
    claim_table = document.add_table(rows=1, cols=4)
    claim_table.style = 'Table Grid'
    
    header_cells = claim_table.rows[0].cells
    header_cells[0].text = 'No.'
    header_cells[0].paragraphs[0].runs[0].font.bold = True
    header_cells[1].text = 'SUPERVISOR NAME'
    header_cells[1].paragraphs[0].runs[0].font.bold = True
    header_cells[2].text = 'TOTAL STUDENTS'
    header_cells[2].paragraphs[0].runs[0].font.bold = True
    header_cells[3].text = 'STUDENTS PER CATEGORY'
    header_cells[3].paragraphs[0].runs[0].font.bold = True
    
    grand_total = 0
    for idx, data in enumerate(supervisor_data, 1):
        row_cells = claim_table.add_row().cells
        row_cells[0].text = str(idx)
        row_cells[1].text = data['lecturer'].user.get_full_name() or data['lecturer'].user.username
        row_cells[2].text = str(data['total_students'])
        grand_total += data['total_students']
        
        cat_text = ', '.join([f"{cat}: {count}" for cat, count in data['category_counts'].items()])
        row_cells[3].text = cat_text if cat_text else 'No students'
    
    total_row = claim_table.add_row()
    total_cells = total_row.cells
    total_cells[0].text = 'TOTAL'
    total_cells[0].paragraphs[0].runs[0].font.bold = True
    total_cells[1].text = ''
    total_cells[2].text = str(grand_total)
    total_cells[2].paragraphs[0].runs[0].font.bold = True
    total_cells[3].text = ''
    
    document.add_paragraph()
    document.add_paragraph(f'Total Number of Supervisors: {len(supervisor_data)}')
    document.add_paragraph(f'Total Students Allocated: {grand_total}')
    
    document.add_page_break()
    
    # ========================================================================
    # SUBSEQUENT PAGES: DETAILED LECTURER RECORDS
    # ========================================================================
    
    for sup_idx, data in enumerate(supervisor_data, 1):
        lecturer = data['lecturer']
        projects = Project.objects.filter(
            supervisors=lecturer,
            group__created_by__department=coordinator.department
        ).select_related('group', 'group__academic_year').prefetch_related('group__members', 'group__members__user')
        
        lecturer_name = lecturer.user.get_full_name() or lecturer.user.username
        name_para = document.add_heading(f'{sup_idx}. {lecturer_name.upper()}', 1)
        name_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        
        # ====================================================================
        # TABLE WITH STUDENTS GROUPED BY PROJECT TITLE
        # Same project titles appear together row after row
        # ====================================================================
        
        if projects.exists():
            # Group students by project title
            project_groups = {}
            for project in projects:
                if project.title not in project_groups:
                    project_groups[project.title] = []
                for member in project.group.members.all():
                    project_groups[project.title].append({
                        'name': member.user.get_full_name() or member.user.username,
                        'index': member.index_number or 'N/A'
                    })
            
            # Create table with 4 columns
            student_table = document.add_table(rows=1, cols=4)
            student_table.style = 'Table Grid'
            
            headers = student_table.rows[0].cells
            headers[0].text = 'No.'
            headers[0].paragraphs[0].runs[0].font.bold = True
            headers[1].text = 'STUDENT NAME'
            headers[1].paragraphs[0].runs[0].font.bold = True
            headers[2].text = 'INDEX NUMBER'
            headers[2].paragraphs[0].runs[0].font.bold = True
            headers[3].text = 'PROJECT TITLE'
            headers[3].paragraphs[0].runs[0].font.bold = True
            
            student_counter = 1
            # Sort project titles alphabetically for consistent ordering
            for project_title in sorted(project_groups.keys()):
                students = project_groups[project_title]
                # Sort students by name within each project
                students.sort(key=lambda x: x['name'])
                
                for student in students:
                    row = student_table.add_row().cells
                    row[0].text = str(student_counter)
                    row[1].text = student['name']
                    row[2].text = student['index']
                    row[3].text = project_title
                    student_counter += 1
        
        # ====================================================================
        # CERTIFICATION AND SIGNATURES
        # ====================================================================
        
        document.add_paragraph()
        
        sup_sig_para = document.add_paragraph()
        sup_sig_para.add_run('SUPERVISOR SIGNATURE:\n').bold = True
        sup_sig_para.add_run('_________________________\n')
        sup_sig_para.add_run(f'Name: {lecturer.user.get_full_name() or lecturer.user.username}\n')
        sup_sig_para.add_run('Date: ___________\n')
        
        hod_sig_para = document.add_paragraph()
        hod_sig_para.add_run('HEAD OF DEPARTMENT SIGNATURE:\n').bold = True
        hod_sig_para.add_run('_________________________\n')
        hod_sig_para.add_run('Name: \n')
        hod_sig_para.add_run('Date: ___________\n')
        
        if sup_idx < len(supervisor_data):
            document.add_page_break()
    
    # ========================================================================
    # FINAL PAGE: COORDINATOR SUMMARY
    # ========================================================================
    document.add_page_break()
    
    summary_title = document.add_heading('DEPARTMENT SUMMARY', 1)
    summary_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    total_students = UserProfile.objects.filter(department=coordinator.department, role='STUDENT', user__is_active=True).count()
    total_lecturers = UserProfile.objects.filter(department=coordinator.department, role='LECTURER', user__is_active=True).count()
    total_groups = StudentGroup.objects.filter(created_by__department=coordinator.department).count()
    total_projects = Project.objects.filter(group__created_by__department=coordinator.department).count()
    
    summary_table = document.add_table(rows=1, cols=2)
    summary_table.style = 'Table Grid'
    
    header_row = summary_table.rows[0].cells
    header_row[0].text = 'METRIC'
    header_row[0].paragraphs[0].runs[0].font.bold = True
    header_row[1].text = 'COUNT'
    header_row[1].paragraphs[0].runs[0].font.bold = True
    
    metrics = [
        ('Total Students', total_students),
        ('Total Supervisors/Lecturers', total_lecturers),
        ('Total Groups', total_groups),
        ('Total Projects', total_projects),
    ]
    
    for metric, value in metrics:
        row = summary_table.add_row().cells
        row[0].text = metric
        row[1].text = str(value)
    
    document.add_paragraph()
    
    coord_para = document.add_paragraph()
    coord_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    coord_para.add_run('COORDINATOR APPROVAL\n').bold = True
    coord_para.add_run('_________________________\n')
    coord_para.add_run(f'{coordinator.user.get_full_name() or coordinator.user.username}\n')
    coord_para.add_run(f'{coordinator.department.name} Coordinator\n')
    coord_para.add_run('Date: ___________')
    
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
    response['Content-Disposition'] = f'attachment; filename="full_department_report_{datetime.now().strftime("%Y%m%d_%H%M%S")}.docx"'
    document.save(response)
    return response

def get_sms_preview_api(request):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator:
        return JsonResponse({'error': 'Unauthorized'}, status=403)
    
    target_role = request.GET.get('target_role', 'student')
    individual_id = request.GET.get('individual_id', '')
    filter_year = request.GET.get('filter_year', '')
    
    recipients = []
    
    if target_role == 'student':
        if individual_id:
            student = UserProfile.objects.filter(
                id=individual_id, 
                department=coordinator.department, 
                role='STUDENT'
            ).first()
            if student:
                recipients.append({
                    'id': student.id,
                    'name': student.user.get_full_name(),
                    'phone': student.phone_number,
                    'index': student.index_number
                })
        else:
            query = UserProfile.objects.filter(
                department=coordinator.department, 
                role='STUDENT', 
                user__is_active=True
            )
            if filter_year:
                query = query.filter(academic_year_id=filter_year)
            
            for student in query.select_related('user')[:50]:
                recipients.append({
                    'id': student.id,
                    'name': student.user.get_full_name(),
                    'phone': student.phone_number,
                    'index': student.index_number
                })
    elif target_role == 'lecturer':
        if individual_id:
            lecturer = UserProfile.objects.filter(
                id=individual_id, 
                department=coordinator.department, 
                role='LECTURER'
            ).first()
            if lecturer:
                recipients.append({
                    'id': lecturer.id,
                    'name': lecturer.user.get_full_name(),
                    'phone': lecturer.phone_number,
                    'staff_id': lecturer.index_number
                })
        else:
            for lecturer in UserProfile.objects.filter(
                department=coordinator.department, 
                role='LECTURER', 
                user__is_active=True
            ).select_related('user')[:50]:
                recipients.append({
                    'id': lecturer.id,
                    'name': lecturer.user.get_full_name(),
                    'phone': lecturer.phone_number,
                    'staff_id': lecturer.index_number
                })
    elif target_role == 'coordinator':
        if individual_id:
            coordinator_user = UserProfile.objects.filter(
                id=individual_id, 
                department=coordinator.department, 
                role='COORDINATOR'
            ).first()
            if coordinator_user:
                recipients.append({
                    'id': coordinator_user.id,
                    'name': coordinator_user.user.get_full_name(),
                    'phone': coordinator_user.phone_number
                })
        else:
            for coordinator_user in UserProfile.objects.filter(
                department=coordinator.department, 
                role='COORDINATOR', 
                user__is_active=True
            ).select_related('user')[:50]:
                recipients.append({
                    'id': coordinator_user.id,
                    'name': coordinator_user.user.get_full_name(),
                    'phone': coordinator_user.phone_number
                })
    
    has_phones = len([r for r in recipients if r.get('phone')]) > 0
    
    return JsonResponse({
        'count': len(recipients),
        'recipients': recipients[:20],
        'has_phones': has_phones
    })

def get_project_details_api(request, project_id):
    coordinator = get_coordinator_profile(request.user)
    if not coordinator:
        return JsonResponse({'error': 'Unauthorized'}, status=403)
    
    project = get_object_or_404(
        Project, 
        id=project_id, 
        group__created_by__department=coordinator.department
    )
    
    total_chapters = project.chapters.count()
    completed_chapters = project.chapters.filter(status='COMPLETED').count()
    
    proposal_files = []
    for proposal in project.proposals.all():
        proposal_files.append({
            'name': proposal.file.name.split('/')[-1],
            'url': proposal.file.url,
            'uploaded_at': proposal.uploaded_at.strftime('%Y-%m-%d %H:%M')
        })
    
    return JsonResponse({
        'id': project.id,
        'title': project.title,
        'description': project.description,
        'status': project.status,
        'created_at': project.created_at.isoformat(),
        'approved_at': project.approved_at.isoformat() if project.approved_at else None,
        'supervisors': [
            {
                'id': sup.id,
                'name': sup.user.get_full_name() or sup.user.username,
                'department': sup.department.name if sup.department else None
            } for sup in project.supervisors.all()
        ],
        'group_name': project.group.name,
        'group_members': project.group.members.count(),
        'has_proposals': project.proposals.exists(),
        'proposal_files': proposal_files,
        'chapters_count': total_chapters,
        'completed_chapters': completed_chapters,
        'progress_percentage': (completed_chapters / total_chapters * 100) if total_chapters > 0 else 0
    })