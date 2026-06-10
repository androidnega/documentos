# workspace/models.py
from django.db import models
from authentication.models import UserProfile
from institutions.models import AcademicYear

class StudentGroup(models.Model):
    name = models.CharField(max_length=100, null=True, blank=True)
    created_by = models.ForeignKey(UserProfile, on_delete=models.PROTECT, related_name='created_groups')
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    members = models.ManyToManyField(UserProfile, related_name='project_groups')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name or f"Group by {self.created_by.user.username}"

class Project(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending Approval'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
    ]
    group = models.ForeignKey(StudentGroup, on_delete=models.PROTECT, related_name='projects')
    title = models.CharField(max_length=255)
    description = models.TextField()
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='PENDING')
    supervisors = models.ManyToManyField(UserProfile, blank=True, related_name='supervised_projects')
    coordinator = models.ForeignKey(UserProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_projects')
    final_score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class GroupNotification(models.Model):
    group = models.ForeignKey(StudentGroup, on_delete=models.CASCADE, related_name='notifications')
    sent_by = models.ForeignKey(UserProfile, on_delete=models.PROTECT, related_name='sent_notifications')
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"Notification to {self.group.name} at {self.created_at}"
    

# workspace/models.py - update SentSMSLog
class SentSMSLog(models.Model):
    sender = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name='sent_sms', null=True, blank=True)
    recipient_phone = models.CharField(max_length=20)
    recipient_name = models.CharField(max_length=255, blank=True, null=True)
    recipient_role = models.CharField(max_length=20, blank=True, null=True)
    message_body = models.TextField()
    api_response = models.TextField(blank=True, null=True)
    sent_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"SMS to {self.recipient_phone} at {self.sent_at}"
    
    
class ProjectProposalFile(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='proposals')
    file = models.FileField(upload_to='proposals/%Y/%m/')
    uploaded_at = models.DateTimeField(auto_now_add=True)

class ProjectFeature(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='features')
    feature_text = models.CharField(max_length=255)

class ProjectChapter(models.Model):
    STATUS_CHOICES = [('IN_PROGRESS', 'In Progress'), ('REVIEW', 'Under Review'), ('COMPLETED', 'Completed')]
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='chapters')
    title = models.CharField(max_length=100)
    description = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='IN_PROGRESS')
    created_at = models.DateTimeField(auto_now_add=True)

class ChapterInteraction(models.Model):
    chapter = models.ForeignKey(ProjectChapter, on_delete=models.CASCADE, related_name='interactions')
    sender = models.ForeignKey(UserProfile, on_delete=models.PROTECT)
    message = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

class InteractionFile(models.Model):
    interaction = models.ForeignKey(ChapterInteraction, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(upload_to='workspace_files/%Y/%m/')
    uploaded_at = models.DateTimeField(auto_now_add=True)