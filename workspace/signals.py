# workspace/signals.py
import threading
import traceback
import re
from django.db.models.signals import post_save, post_delete, m2m_changed
from django.dispatch import receiver
from django.utils import timezone
from django.contrib.auth.models import User
from .models import (
    Project, ProjectChapter, ChapterInteraction, ProjectFeature, 
    ProjectProposalFile, StudentGroup, GroupNotification, SentSMSLog
)
from authentication.models import UserProfile
from authentication.utils import send_custom_sms

# ============================================================================
# DEBUGGING FLAG
# ============================================================================
DEBUG_SMS = True

def debug_log(message, data=None):
    """Print debug messages to console"""
    if DEBUG_SMS:
        print(f"\n[DEBUG] {message}")
        if data:
            print(f"  {data}")
        print("-" * 40)


def clean_phone_number(phone):
    """Clean and format phone number for Arkesel (233 format)"""
    if not phone:
        return None
    
    phone = str(phone).strip()
    digits = re.sub(r'[^0-9]', '', phone)
    
    if not digits:
        return None
    
    # Convert to 233 format (what Arkesel expects)
    if digits.startswith('0'):
        digits = '233' + digits[1:]
    elif digits.startswith('233'):
        pass
    elif len(digits) == 9:
        digits = '233' + digits
    
    return digits


def get_system_sender():
    """Get system user for logging"""
    try:
        system_user = User.objects.filter(is_superuser=True).first()
        if system_user and hasattr(system_user, 'profile'):
            return system_user.profile
    except:
        pass
    return None


def get_recipients(project):
    """Get up to 2 recipients: group leader + supervisor or random member"""
    recipients = []
    group = project.group
    
    if not group:
        return recipients
    
    # 1. Group leader (always)
    if group.created_by and group.created_by.phone_number:
        phone_clean = clean_phone_number(group.created_by.phone_number)
        if phone_clean:
            recipients.append({
                'profile': group.created_by,
                'phone': phone_clean,
                'name': group.created_by.user.get_full_name() or group.created_by.user.username
            })
    
    # 2. Supervisor or random member
    supervisors = list(project.supervisors.filter(phone_number__isnull=False).exclude(phone_number=''))
    if supervisors:
        sup = supervisors[0]
        phone_clean = clean_phone_number(sup.phone_number)
        if phone_clean:
            recipients.append({
                'profile': sup,
                'phone': phone_clean,
                'name': sup.user.get_full_name() or sup.user.username
            })
    else:
        # Random member (exclude leader)
        members = list(group.members.filter(
            phone_number__isnull=False
        ).exclude(
            phone_number=''
        ).exclude(
            id=group.created_by.id if group.created_by else None
        )[:1])
        
        if members:
            m = members[0]
            phone_clean = clean_phone_number(m.phone_number)
            if phone_clean:
                recipients.append({
                    'profile': m,
                    'phone': phone_clean,
                    'name': m.user.get_full_name() or m.user.username
                })
    
    return recipients[:2]


def get_brief_message(notification_type, obj, extra_data=None):
    """Generate brief, sensible SMS message using group names"""
    
    # PROJECT RELATED MESSAGES
    if isinstance(obj, Project):
        group_name = obj.group.name if obj.group else "your group"
        group_short = group_name[:20] if len(group_name) > 20 else group_name
        
        messages = {
            'project_created': f"Project submitted for {group_short}",
            'project_updated': f"Project updated for {group_short}",
            'project_approved': f" Project approved for {group_short}",
            'project_rejected': f" Project rejected for {group_short}",
            'supervisor_assigned': f" Supervisor assigned to {group_short}",
            'proposal_uploaded': f" Proposal uploaded for {group_short}",
            'feature_added': f" New feature added to {group_short}",
            'group_member_added': f" New member joined {group_short}",
            'group_member_removed': f" Member left {group_short}",
        }
        return messages.get(notification_type, f" Update for {group_short}")
    
    # CHAPTER RELATED MESSAGES
    elif isinstance(obj, ProjectChapter):
        group_name = obj.project.group.name if obj.project.group else "your group"
        group_short = group_name[:20] if len(group_name) > 20 else group_name
        chapter_short = obj.title[:15] if len(obj.title) > 15 else obj.title
        
        if notification_type == 'chapter_added':
            return f" New chapter '{chapter_short}' in {group_short}"
        elif notification_type == 'chapter_updated':
            return f" Chapter '{chapter_short}' updated in {group_short}"
        elif notification_type == 'chapter_deleted':
            return f" Chapter '{chapter_short}' removed from {group_short}"
        return f" Chapter update for {group_short}"
    
    # INTERACTION/COMMENT RELATED MESSAGES
    elif isinstance(obj, ChapterInteraction):
        group_name = obj.chapter.project.group.name if obj.chapter.project.group else "your group"
        group_short = group_name[:20] if len(group_name) > 20 else group_name
        sender = obj.sender.user.get_full_name() or obj.sender.user.username
        sender_short = sender[:12] if len(sender) > 12 else sender
        
        if notification_type == 'interaction_added':
            return f" {sender_short} commented on {group_short}"
        elif notification_type == 'interaction_deleted':
            return f" Comment removed from {group_short}"
        return f" New comment on {group_short}"
    
    return " Project update available"


def send_silent_sms(phone, message, recipient_name, project_id, notification_type):
    """Send SMS silently in background thread"""
    
    def _send():
        try:
            debug_log(f"Sending to {recipient_name} ({phone})")
            debug_log(f"Message: {message}")
            
            response = send_custom_sms(phone, message)
            debug_log(f"Response: {response}")
            
            # Log attempt
            system_sender = get_system_sender()
            try:
                SentSMSLog.objects.create(
                    sender=system_sender,
                    recipient_phone=phone,
                    recipient_name=recipient_name,
                    recipient_role='SYSTEM_NOTIFICATION',
                    message_body=message,
                    api_response=str(response),
                    sent_at=timezone.now()
                )
            except Exception as e:
                debug_log(f"Log error: {e}")
                
        except Exception as e:
            debug_log(f"Error: {e}")
    
    thread = threading.Thread(target=_send)
    thread.daemon = True
    thread.start()


def trigger_notification(notification_type, obj, extra_data=None):
    """Main notification trigger"""
    debug_log(f"TRIGGER: {notification_type}")
    
    try:
        # Determine project
        if isinstance(obj, Project):
            project = obj
        elif hasattr(obj, 'project'):
            project = obj.project
        else:
            return
        
        if not project or not project.group:
            return
        
        # Get recipients
        recipients = get_recipients(project)
        if not recipients:
            debug_log("No recipients found")
            return
        
        # Get message
        message = get_brief_message(notification_type, obj, extra_data)
        if len(message) > 160:
            message = message[:157] + "..."
        
        debug_log(f"Message: {message}")
        
        # Send to recipients
        for recipient in recipients:
            send_silent_sms(
                phone=recipient['phone'],
                message=message,
                recipient_name=recipient['name'],
                project_id=project.id,
                notification_type=notification_type
            )
            
            # Create in-app notification
            try:
                GroupNotification.objects.create(
                    group=project.group,
                    sent_by=recipient['profile'],
                    message=message
                )
            except Exception as e:
                debug_log(f"In-app error: {e}")
                
    except Exception as e:
        debug_log(f"Error: {e}")


# ============================================================================
# SIGNAL HANDLERS
# ============================================================================

@receiver(post_save, sender=Project)
def project_post_save(sender, instance, created, **kwargs):
    """Project created or updated"""
    if created:
        trigger_notification('project_created', instance)
    else:
        # Check for status change
        try:
            old = sender.objects.get(pk=instance.pk)
            if old.status != instance.status:
                if instance.status == 'APPROVED':
                    trigger_notification('project_approved', instance)
                elif instance.status == 'REJECTED':
                    trigger_notification('project_rejected', instance)
                else:
                    trigger_notification('project_updated', instance)
            elif old.title != instance.title or old.description != instance.description:
                trigger_notification('project_updated', instance)
        except:
            pass


@receiver(m2m_changed, sender=Project.supervisors.through)
def supervisors_changed(sender, instance, action, **kwargs):
    """Supervisor assigned to project"""
    if action == 'post_add':
        trigger_notification('supervisor_assigned', instance)


@receiver(post_save, sender=ProjectProposalFile)
def proposal_post_save(sender, instance, created, **kwargs):
    """Proposal file uploaded"""
    if created:
        trigger_notification('proposal_uploaded', instance.project)


@receiver(post_save, sender=ProjectFeature)
def feature_post_save(sender, instance, created, **kwargs):
    """Feature added to project"""
    if created:
        trigger_notification('feature_added', instance.project)


@receiver(post_save, sender=ProjectChapter)
def chapter_post_save(sender, instance, created, **kwargs):
    """Chapter added or updated"""
    if created:
        trigger_notification('chapter_added', instance)
    else:
        trigger_notification('chapter_updated', instance)


@receiver(post_delete, sender=ProjectChapter)
def chapter_post_delete(sender, instance, **kwargs):
    """Chapter deleted"""
    trigger_notification('chapter_deleted', instance)


@receiver(post_save, sender=ChapterInteraction)
def interaction_post_save(sender, instance, created, **kwargs):
    """New comment/interaction added"""
    if created:
        trigger_notification('interaction_added', instance)


@receiver(post_delete, sender=ChapterInteraction)
def interaction_post_delete(sender, instance, **kwargs):
    """Comment/interaction deleted"""
    trigger_notification('interaction_deleted', instance)


@receiver(m2m_changed, sender=StudentGroup.members.through)
def group_members_changed(sender, instance, action, pk_set, **kwargs):
    """Member added or removed from group"""
    project = instance.projects.first()
    if not project:
        return
    
    if action == 'post_add':
        trigger_notification('group_member_added', project)
    elif action == 'post_remove':
        trigger_notification('group_member_removed', project)


# ============================================================================
# TEST FUNCTIONS
# ============================================================================

def test_sms(phone_number, test_message="Test from DocuMento"):
    """Test SMS to a specific number"""
    phone_clean = clean_phone_number(phone_number)
    if not phone_clean:
        print(f"Invalid phone number: {phone_number}")
        return False
    
    result = send_custom_sms(phone_clean, test_message)
    print(f"Result: {result}")
    return result.get('status') == 'success'


def trigger_manual(project_id, notification_type):
    """Manually trigger a notification for testing"""
    try:
        project = Project.objects.get(id=project_id)
        trigger_notification(notification_type, project)
        print(f" Triggered {notification_type} for project {project.title}")
    except Project.DoesNotExist:
        print(f"Project {project_id} not found")
    except Exception as e:
        print(f"Error: {e}")