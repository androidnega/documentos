# workspace/urls.py
from django.urls import path
from . import views
from . import coordinator_views
from . import supervisor_views

app_name = 'workspace'

urlpatterns = [
    # Student routes
    path('student/dashboard/', views.student_dashboard_view, name='student_dashboard'),
    path('group/create/', views.create_student_group_action, name='create_group'),
    path('proposal/submit/', views.register_project_proposal_action, name='submit_proposal'),
    path('group/<int:group_id>/add-member/', views.add_group_member_action, name='add_member'),
    path('group/<int:group_id>/remove-member/<int:member_id>/', views.remove_group_member_action, name='remove_member'),

    # Coordinator routes
    path('coordinator/dashboard/', coordinator_views.coordinator_dashboard_view, name='coordinator_dashboard'),
    path('coordinator/project/<int:project_id>/update/', coordinator_views.update_project_status_view, name='update_project_status'),
    path('coordinator/group/crud/', coordinator_views.group_crud_view, name='group_crud'),
    path('coordinator/group/crud/<int:group_id>/', coordinator_views.group_crud_view, name='group_crud_id'),
    path('coordinator/upload/csv-chunk/', coordinator_views.upload_csv_chunk_view, name='upload_csv_chunk'),
    path('coordinator/user/<int:profile_id>/toggle/', coordinator_views.toggle_user_status_view, name='toggle_user_status'),
    path('coordinator/broadcast/sms/', coordinator_views.send_broadcast_sms_view, name='send_broadcast_sms'),
    
    # Download routes
    path('coordinator/download/projects/csv/', coordinator_views.download_projects_csv, name='download_projects_csv'),
    path('coordinator/download/projects/word/', coordinator_views.download_projects_word, name='download_projects_word'),
    path('coordinator/download/lecturer/word/', coordinator_views.download_lecturer_report_word, name='download_lecturer_report_word'),
    path('coordinator/download/full/word/', coordinator_views.download_full_report_word, name='download_full_report_word'),
    
    # API routes
    path('coordinator/api/sms/preview/', coordinator_views.get_sms_preview_api, name='get_sms_preview_api'),
    path('coordinator/api/project/<int:project_id>/details/', coordinator_views.get_project_details_api, name='get_project_details_api'),

    # Supervisor routes
    path('supervisor/dashboard/', supervisor_views.supervisor_dashboard, name='supervisor_dashboard'),
    path('project/<int:project_id>/modify/', supervisor_views.modify_project_meta, name='modify_project_meta'),
    path('project/<int:project_id>/chapter/add/', supervisor_views.add_project_chapter, name='add_project_chapter'),
    path('chapter/<int:chapter_id>/delete/', supervisor_views.delete_project_chapter, name='delete_project_chapter'),
    path('chapter/<int:chapter_id>/interaction/add/', supervisor_views.add_chapter_interaction, name='add_chapter_interaction'),
    # Add this to urlpatterns
    path('coordinator/group/<int:group_id>/notify/', coordinator_views.notify_group_view, name='notify_group'),
]