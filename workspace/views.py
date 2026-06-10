# workspace/views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Prefetch
from .models import StudentGroup, Project, ProjectProposalFile, ProjectChapter, GroupNotification
from institutions.models import AcademicYear, SystemControl
from authentication.models import UserProfile

@login_required
def student_dashboard_view(request):
    """Central orchestration hub for student project workspace, deadlines, tracking, and team roster edits."""
    if not hasattr(request.user, 'profile') or request.user.profile.role != 'STUDENT':
        messages.error(request, "Access restricted. Student authorization mandatory.")
        return redirect('auth_portal:login_home')
        
    student_profile = request.user.profile
    
    system_control = SystemControl.objects.first()
    if not system_control:
        system_control = SystemControl.objects.create(config_name="Global Configuration")
        
    if system_control.block_students or system_control.status == 'OFFLINE':
        messages.error(request, "Student access is currently restricted by the administrator.")
        return redirect('auth_portal:login_home')

    my_group = student_profile.project_groups.first()
    
    project = None
    chapters = []
    proposal_files = []
    group_members = []
    available_students = []
    progress_percentage = 0
    group_notifications = []

    # Capture Chapter Filter Status query parameter
    status_filter = request.GET.get('status_filter', '').strip()

    if my_group:
        group_members = my_group.members.select_related('user').all()
        project = my_group.projects.first()
        
        # Fetch group notifications for the student's group
        group_notifications = GroupNotification.objects.filter(
            group=my_group
        ).select_related('sent_by__user').order_by('-created_at')[:10]
        
        if project:
            # Apply dynamic filtering matching choice variants
            if status_filter in ['IN_PROGRESS', 'REVIEW', 'COMPLETED']:
                chapters = project.chapters.filter(status=status_filter)
            else:
                chapters = project.chapters.all()
            
            proposal_files = project.proposals.all().order_by('-uploaded_at')
            
            total_chapters = project.chapters.count()
            if total_chapters > 0:
                completed_count = project.chapters.filter(status='COMPLETED').count()
                progress_percentage = int((completed_count / total_chapters) * 100)

        # Dynamic profile search: Find other students who don't belong to any group yet
        search_query = request.GET.get('search_student', '').strip()
        if search_query:
            # Check if group already has an approved project before querying
            is_approved = project and project.status == 'APPROVED'
            if not is_approved:
                available_students = UserProfile.objects.filter(
                    role='STUDENT',
                    project_groups__isnull=True
                ).filter(
                    Q(user__first_name__icontains=search_query) |
                    Q(user__last_name__icontains=search_query) |
                    Q(index_number__icontains=search_query)
                ).select_related('user')[:5]

    context = {
        'profile': student_profile,
        'system_control': system_control,
        'my_group': my_group,
        'group_members': group_members,
        'project': project,
        'chapters': chapters,
        'proposal_files': proposal_files,
        'progress_percentage': progress_percentage,
        'available_students': available_students,
        'status_filter': status_filter,
        'search_student': search_query if 'search_query' in locals() else '',
        'group_notifications': group_notifications,  # Add notifications to context
    }
    return render(request, 'workspace/student_dashboard.html', context)


@login_required
def add_group_member_action(request, group_id):
    """Appends an available unaffiliated student profile to the target ManyToMany group field."""
    if request.method == 'POST':
        my_group = get_object_or_404(StudentGroup, id=group_id)
        
        # Security Guard: Only the group creator can manipulate the roster
        if my_group.created_by != request.user.profile:
            messages.error(request, "Roster Modification Denied. Only the group creator can add team members.")
            return redirect('workspace:student_dashboard')

        # Core Guard Condition: Deny operational adjustments once verified and approved
        project = my_group.projects.first()
        if project and project.status == 'APPROVED':
            messages.error(request, "Operational Lock. New member registration is frozen because your project has been APPROVED.")
            return redirect('workspace:student_dashboard')

        student_id = request.POST.get('student_profile_id')
        target_student = get_object_or_404(UserProfile, id=student_id, role='STUDENT')

        if target_student.project_groups.exists():
            messages.error(request, "This student is already committed to another workspace unit.")
        else:
            my_group.members.add(target_student)
            messages.success(request, f"{target_student.user.get_full_name()} joined your team asset successfully.")
            
    return redirect('workspace:student_dashboard')


@login_required
def remove_group_member_action(request, group_id, member_id):
    """Removes a target user from the team array. Blocks interface commands if the tracking project status is APPROVED."""
    my_group = get_object_or_404(StudentGroup, id=group_id)
    target_member = get_object_or_404(UserProfile, id=member_id)

    # Security Guard: Creator privilege or self-removal sequence optimization
    if my_group.created_by != request.user.profile and request.user.profile != target_member:
        messages.error(request, "Authorization structural fault. You cannot dismiss this user profile.")
        return redirect('workspace:student_dashboard')

    if my_group.created_by == target_member:
        messages.error(request, "Operational lock. The group creator cannot be removed. Dissolve the group structure entirely instead.")
        return redirect('workspace:student_dashboard')

    # Core Guard Condition: Deny structural roster changes if project status is checked out as APPROVED
    project = my_group.projects.first()
    if project and project.status == 'APPROVED':
        messages.error(request, "Operational Lock. Team membership controls are frozen because your project has been APPROVED.")
        return redirect('workspace:student_dashboard')

    my_group.members.remove(target_member)
    messages.success(request, f"Roster synchronized. Member tracking disconnected successfully.")
    return redirect('workspace:student_dashboard')


@login_required
def create_student_group_action(request):
    if request.method == 'POST':
        student_profile = request.user.profile
        sys_control = SystemControl.objects.first()
        if sys_control and not sys_control.allow_group_formation:
            messages.error(request, "Group registration has been frozen by administration.")
            return redirect('workspace:student_dashboard')

        if student_profile.project_groups.exists():
            messages.error(request, "You are already a member of an existing project group.")
            return redirect('workspace:student_dashboard')

        group_name = request.POST.get('group_name', '').strip()
        if not group_name:
            messages.error(request, "Please enter a valid group workspace name.")
            return redirect('workspace:student_dashboard')

        active_year = AcademicYear.objects.filter(is_active=True).first()
        if not active_year:
            messages.error(request, "No active academic year configuration found. Contact Admin.")
            return redirect('workspace:student_dashboard')

        new_group = StudentGroup.objects.create(name=group_name, created_by=student_profile, academic_year=active_year)
        new_group.members.add(student_profile)
        messages.success(request, f"Successfully created group: '{group_name}'")
    return redirect('workspace:student_dashboard')


@login_required
def register_project_proposal_action(request):
    if request.method == 'POST':
        student_profile = request.user.profile
        my_group = student_profile.project_groups.first()
        if not my_group:
            messages.error(request, "You must create or join a group before initiating a proposal layout.")
            return redirect('workspace:student_dashboard')

        sys_control = SystemControl.objects.first()
        if sys_control and not sys_control.allow_proposal_uploads:
            messages.error(request, "The submission window for tracking proposal uploads is locked.")
            return redirect('workspace:student_dashboard')

        title = request.POST.get('title', '').strip()
        description = request.POST.get('description', '').strip()
        proposal_file = request.FILES.get('proposal_file')

        if not title or not description:
            messages.error(request, "Project title and core description fields cannot be blank.")
            return redirect('workspace:student_dashboard')

        project, created = Project.objects.get_or_create(group=my_group, defaults={'title': title, 'description': description, 'status': 'PENDING'})
        if not created:
            project.title = title
            project.description = description
            if project.status == 'REJECTED': 
                project.status = 'PENDING'
            project.save()

        if proposal_file:
            ProjectProposalFile.objects.create(project=project, file=proposal_file)
        messages.success(request, "Project details and proposal attachments captured successfully.")
    return redirect('workspace:student_dashboard')


@login_required
def mark_notification_read_api(request, notification_id):
    """API endpoint to mark a notification as read (for future implementation)."""
    if request.method == 'POST':
        notification = get_object_or_404(GroupNotification, id=notification_id)
        student_profile = request.user.profile
        my_group = student_profile.project_groups.first()
        
        if my_group and notification.group == my_group:
            # This can be extended to add a 'read' field to GroupNotification model
            # For now, just return success
            return JsonResponse({'status': 'success', 'message': 'Notification marked as read'})
        else:
            return JsonResponse({'status': 'error', 'message': 'Unauthorized'}, status=403)
    
    return JsonResponse({'status': 'error', 'message': 'Invalid request'}, status=400)