# workspace/apps.py
from django.apps import AppConfig

class WorkspaceConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'workspace'
    
    def ready(self):
        # Import signals to register them
        import workspace.signals