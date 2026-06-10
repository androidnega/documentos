# workspace/supervisor_views.py
import os
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Count
from authentication.models import UserProfile, StudentCategory
from institutions.models import AcademicYear
from .models import Project, ProjectChapter, ChapterInteraction, InteractionFile, ProjectProposalFile

@login_required
def supervisor_dashboard(request):
    # 1. Resolve supervisor identity
    try:
        supervisor_profile = request.user.profile
        if supervisor_profile.role != 'LECTURER':
            messages.error(request, "Access Denied: Specialized credentials required.")
            return redirect('auth_portal:login_home')
    except UserProfile.DoesNotExist:
        messages.error(request, "Profile configuration mismatch detected.")
        return redirect('auth_portal:login_home')

    # 2. Extract GET control parameters
    search_query = request.GET.get('search', '').strip()
    selected_year = request.GET.get('academic_year', '').strip()
    selected_category = request.GET.get('student_category', '').strip()
    sort_by = request.GET.get('sort_by', '-created_at')

    if sort_by not in ['title', '-created_at', 'status']:
        sort_by = '-created_at'

    # 3. Formulate structural data filters
    dept_filter = Q(department=supervisor_profile.department, role='LECTURER')
    
    # Dynamic annotation filters
    annotation_filters = {}
    if selected_year:
        annotation_filters['supervised_projects__group__academic_year_id'] = selected_year
    if selected_category:
        annotation_filters['supervised_projects__group__members__student_category_id'] = selected_category

    # Get department supervisors with annotated counts
    department_supervisors = UserProfile.objects.filter(dept_filter).annotate(
        total_projects=Count('supervised_projects', filter=Q(**annotation_filters), distinct=True),
        total_students=Count('supervised_projects__group__members', filter=Q(**annotation_filters), distinct=True)
    ).prefetch_related('supervised_projects__group__members__user')

    # Existing project queryset logic
    project_queryset = Project.objects.filter(supervisors=supervisor_profile).prefetch_related(
        'group__members__user', 
        'chapters__interactions__sender__user',
        'proposals'  # Add this to prefetch proposal files
    )

    if search_query:
        project_queryset = project_queryset.filter(
            Q(title__icontains=search_query) | 
            Q(group__members__user__first_name__icontains=search_query) |
            Q(group__members__index_number__icontains=search_query)
        ).distinct()
    if selected_year:
        project_queryset = project_queryset.filter(group__academic_year_id=selected_year)
    if selected_category:
        project_queryset = project_queryset.filter(group__members__student_category_id=selected_category).distinct()

    context = {
        'projects': project_queryset.order_by(sort_by),
        'department_supervisors': department_supervisors,
        'academic_years': AcademicYear.objects.all(),
        'student_categories': StudentCategory.objects.filter(Q(department=supervisor_profile.department) | Q(department__isnull=True)),
        'search_query': search_query,
        'selected_year': selected_year,
        'selected_category': selected_category,
        'sort_by': sort_by,
        'supervisor': supervisor_profile,
    }
    return render(request, 'workspace/supervisor_dashboard.html', context)


@login_required
def modify_project_meta(request, project_id):
    if request.method == 'POST':
        supervisor_profile = get_object_or_404(UserProfile, user=request.user, role='LECTURER')
        project = get_object_or_404(Project, id=project_id, supervisors=supervisor_profile)

        # Allow modifications for PENDING and REJECTED projects only
        if project.status in ['APPROVED']:
            messages.error(request, f"Project is in locked state ({project.status}). Modifications rejected.")
            return redirect('workspace:supervisor_dashboard')

        title = request.POST.get('title', '').strip()
        description = request.POST.get('description', '').strip()

        if title:
            project.title = title
        if description:
            project.description = description
        project.save()
        messages.success(request, f"Project metadata updated successfully for: {project.title}")

    return redirect('workspace:supervisor_dashboard')


@login_required
def add_project_chapter(request, project_id):
    if request.method == 'POST':
        supervisor_profile = get_object_or_404(UserProfile, user=request.user, role='LECTURER')
        project = get_object_or_404(Project, id=project_id, supervisors=supervisor_profile)

        title = request.POST.get('chapter_title', '').strip()
        description = request.POST.get('chapter_description', '').strip()

        if title:
            ProjectChapter.objects.create(
                project=project,
                title=title,
                description=description,
                status='IN_PROGRESS'
            )
            messages.success(request, f"Created new chapter: '{title}'")
        else:
            messages.error(request, "Chapter title is required.")

    return redirect('workspace:supervisor_dashboard')


@login_required
def delete_project_chapter(request, chapter_id):
    if request.method == 'POST':
        supervisor_profile = get_object_or_404(UserProfile, user=request.user, role='LECTURER')
        chapter = get_object_or_404(ProjectChapter, id=chapter_id, project__supervisors=supervisor_profile)

        if chapter.interactions.exists():
            messages.error(request, f"Cannot delete '{chapter.title}' - contains interaction history.")
        else:
            title_cache = chapter.title
            chapter.delete()
            messages.success(request, f"Deleted chapter: '{title_cache}'")

    return redirect('workspace:supervisor_dashboard')


@login_required
def add_chapter_interaction(request, chapter_id):
    if request.method == 'POST':
        supervisor_profile = get_object_or_404(UserProfile, user=request.user, role='LECTURER')
        chapter = get_object_or_404(ProjectChapter, id=chapter_id, project__supervisors=supervisor_profile)

        message_body = request.POST.get('message', '').strip()

        if message_body or request.FILES.getlist('interaction_files'):
            interaction = ChapterInteraction.objects.create(
                chapter=chapter,
                sender=supervisor_profile,
                message=message_body
            )

            upload_files = request.FILES.getlist('interaction_files')
            for f in upload_files:
                InteractionFile.objects.create(
                    interaction=interaction,
                    file=f
                )
            
            messages.success(request, f"Feedback added to chapter: {chapter.title}")
        else:
            messages.error(request, "Please enter a message or attach a file.")

    return redirect('workspace:supervisor_dashboard')