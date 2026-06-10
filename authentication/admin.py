from django.contrib import admin
from .models import StudentCategory, UserProfile, OtpCode

@admin.register(StudentCategory)
class StudentCategoryAdmin(admin.ModelAdmin):
    list_display = ('id', 'name')
    search_fields = ('name',)
    ordering = ('name',)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    # Organizes rows into readable table columns
    list_display = (
        'get_username', 
        'get_full_name', 
        'role', 
        'phone_number', 
        'index_number', 
        'department', 
        'is_verified'
    )
    
    # Adds a filter sidebar on the right
    list_filter = ('role', 'is_verified', 'university', 'department', 'student_category', 'academic_year')
    
    # Enables quick structural database lookups
    search_fields = (
        'user__username', 
        'user__first_name', 
        'user__last_name', 
        'phone_number', 
        'index_number'
    )
    
    # Optimizes DB loading for ForeignKeys instead of heavy dropdown rendering
    raw_id_fields = ('user',)

    # Custom methods to safely extract authentication attributes into columns
    @admin.display(description='Username')
    def get_username(self, obj):
        return obj.user.username

    @admin.display(description='Full Name')
    def get_full_name(self, obj):
        return obj.user.get_full_name() or "—"


@admin.register(OtpCode)
class OtpCodeAdmin(admin.ModelAdmin):
    list_display = ('phone_number', 'code', 'expires_at', 'is_used')
    list_filter = ('is_used', 'expires_at')
    search_fields = ('phone_number', 'code')
    ordering = ('-expires_at',)  # Shows latest OTP verification streams first