# institutions/admin.py
from django.contrib import admin
from .models import University, Department, AcademicYear, SystemControl

class DepartmentInline(admin.TabularInline):
    model = Department
    extra = 1

@admin.register(University)
class UniversityAdmin(admin.ModelAdmin):
    list_display = ('name', 'subdomain', 'created_at')
    search_fields = ('name', 'subdomain')
    inlines = [DepartmentInline]

@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'university')
    list_filter = ('university',)
    search_fields = ('name',)

@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active')
    list_editable = ('is_active',)

@admin.register(SystemControl)
class SystemControlAdmin(admin.ModelAdmin):
    list_display = ('config_name', 'status', 'allow_proposal_uploads', 'allow_group_formation', 'block_students', 'block_lecturers')
    filter_horizontal = ('blocked_universities', 'blocked_departments')

    # Prevent creating multiple configuration rows
    def has_add_permission(self, request):
        if self.model.objects.exists():
            return False
        return super().has_add_permission(request)