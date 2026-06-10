from django.db import models
from django.contrib.auth.models import User
from institutions.models import University, Department, AcademicYear

class StudentCategory(models.Model):
    """Handles explicit routing tags for students scoped to a specific department."""
    # Step 1: Allow null temporarily so existing data doesn't break
    department = models.ForeignKey(
        'institutions.Department', 
        on_delete=models.CASCADE, 
        related_name='student_categories',
        null=True,
        blank=True
    )
    # unique=True is removed now
    name = models.CharField(max_length=100) 

    class Meta:
        verbose_name_plural = "Student Categories"
        # Keep this commented out for the first migration run:
        # unique_together = ('department', 'name')

    def __str__(self):
        return f"{self.name} ({self.department.name if self.department else 'Unassigned'})"
    


class UserProfile(models.Model):
    ROLE_CHOICES = [
        ('STUDENT', 'Student'),
        ('LECTURER', 'Lecturer'),
        ('COORDINATOR', 'Coordinator'),
    ]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    university = models.ForeignKey(University, on_delete=models.PROTECT)
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    phone_number = models.CharField(max_length=20, unique=True)
    index_number = models.CharField(max_length=50, unique=True, null=True, blank=True)
    role = models.CharField(max_length=15, choices=ROLE_CHOICES)
    is_verified = models.BooleanField(default=False)
    # Add to UserProfile class
    is_profile_complete = models.BooleanField(default=False)
    # Structural mappings tied exclusively to students
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, null=True, blank=True, related_name='students')
    student_category = models.ForeignKey(StudentCategory, on_delete=models.PROTECT, null=True, blank=True, related_name='students')

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.role})"

class OtpCode(models.Model):
    phone_number = models.CharField(max_length=20)
    code = models.CharField(max_length=6)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)

    def __str__(self):
        return f"OTP for {self.phone_number}"