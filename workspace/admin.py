from django.contrib import admin
from .models import (
    StudentGroup, Project, SentSMSLog, ProjectProposalFile, 
    ProjectFeature, ProjectChapter, ChapterInteraction, InteractionFile
)

# --- INLINE CONFIGURATIONS ---
# These embed nested records seamlessly inside parent model views.

class ProjectProposalFileInline(admin.TabularInline):
    model = ProjectProposalFile
    extra = 1


class ProjectFeatureInline(admin.TabularInline):
    model = ProjectFeature
    extra = 3


class ProjectChapterInline(admin.TabularInline):
    model = ProjectChapter
    extra = 5  # Fits perfectly for structural 5-chapter manuscript workflows
    show_change_link = True


class InteractionFileInline(admin.TabularInline):
    model = InteractionFile
    extra = 1


# --- PRIMARY REGISTERED MODELS ---

@admin.register(StudentGroup)
class StudentGroupAdmin(admin.ModelAdmin):
    list_display = ('name', 'created_by', 'academic_year', 'get_members_count', 'created_at')
    list_filter = ('academic_year', 'created_at')
    search_fields = ('name', 'created_by__user__username', 'created_by__user__first_name', 'created_by__user__last_name')
    filter_horizontal = ('members',)  # Makes standard ManyToMany relationships easy to assign
    raw_id_fields = ('created_by',)

    @admin.display(description='Total Roster Members')
    def get_members_count(self, obj):
        return obj.members.count()


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('title', 'group', 'status', 'coordinator', 'final_score', 'approved_at', 'created_at')
    list_filter = ('status', 'created_at', 'approved_at')
    search_fields = ('title', 'description', 'group__name')
    filter_horizontal = ('supervisors',)
    raw_id_fields = ('group', 'coordinator')
    
    # Inlines inject attached files, features, and sub-chapters directly into the interface
    inlines = [ProjectProposalFileInline, ProjectFeatureInline, ProjectChapterInline]


@admin.register(SentSMSLog)
class SentSMSLogAdmin(admin.ModelAdmin):
    list_display = ('sender', 'recipient_phone', 'get_short_message', 'sent_at')
    list_filter = ('sent_at',)
    search_fields = ('recipient_phone', 'message_body', 'sender__user__username')
    readonly_fields = ('sender', 'recipient_phone', 'message_body', 'sent_at') # Kept as immutable tracking metrics

    @admin.display(description='Message Context Snippet')
    def get_short_message(self, obj):
        return obj.message_body[:50] + "..." if len(obj.message_body) > 50 else obj.message_body


@admin.register(ProjectChapter)
class ProjectChapterAdmin(admin.ModelAdmin):
    list_display = ('title', 'project', 'status', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('title', 'project__title')
    raw_id_fields = ('project',)


@admin.register(ChapterInteraction)
class ChapterInteractionAdmin(admin.ModelAdmin):
    list_display = ('chapter', 'sender', 'get_short_msg', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('message', 'sender__user__username', 'chapter__title')
    raw_id_fields = ('chapter', 'sender')
    inlines = [InteractionFileInline]

    @admin.display(description='Interaction Segment')
    def get_short_msg(self, obj):
        if obj.message:
            return obj.message[:40] + "..." if len(obj.message) > 40 else obj.message
        return "[Attachment Only]"


# --- INDEPENDENT INTERFACE FALLBACK REGISTRATIONS ---
# Registered individually so you can still track file entries outside parent objects if needed
admin.site.register(ProjectProposalFile)
admin.site.register(ProjectFeature)
admin.site.register(InteractionFile)
