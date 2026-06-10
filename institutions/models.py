from django.db import models
from django.core.exceptions import ValidationError

class University(models.Model):
    name = models.CharField(max_length=255)
    subdomain = models.CharField(max_length=50, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "Universities"

    def __str__(self):
        return self.name

class Department(models.Model):
    university = models.ForeignKey(University, on_delete=models.CASCADE, related_name='departments')
    name = models.CharField(max_length=155)

    def __str__(self):
        return f"{self.name} - {self.university.name}"

class AcademicYear(models.Model):
    name = models.CharField(max_length=20) # e.g., "2025/2026"
    is_active = models.BooleanField(default=False)

    def __str__(self):
        return self.name

class SystemControl(models.Model):
    SYSTEM_STATUS_CHOICES = [
        ('ONLINE', 'System Fully Functional'),
        ('MODERATION', 'System Under Moderation (Read-Only)'),
        ('MAINTENANCE', 'Scheduled Maintenance Mode'),
        ('OFFLINE', 'System Completely Offline'),
    ]

    config_name = models.CharField(max_length=50, default="Global Configuration", unique=True)
    status = models.CharField(max_length=20, choices=SYSTEM_STATUS_CHOICES, default='ONLINE')
    maintenance_message = models.TextField(default="The system is undergoing routine upgrades.")
    allow_proposal_uploads = models.BooleanField(default=True)
    allow_group_formation = models.BooleanField(default=True)
    blocked_universities = models.ManyToManyField('institutions.University', blank=True, related_name='system_blocks')
    blocked_departments = models.ManyToManyField('institutions.Department', blank=True, related_name='system_blocks')
    block_students = models.BooleanField(default=False)
    block_lecturers = models.BooleanField(default=False)
    block_coordinators = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Global System Control"
        verbose_name_plural = "Global System Control"

    def clean(self):
        if SystemControl.objects.exclude(pk=self.pk).exists():
            raise ValidationError("You can only maintain one active configuration row simultaneously.")

    def __str__(self):
        return f"System Control Panel ({self.status})"