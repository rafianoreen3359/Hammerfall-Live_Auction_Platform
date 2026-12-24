from django.conf import settings
from django.db import models


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, models.CASCADE, related_name="profile")
    city = models.CharField(max_length=80, blank=True)
    bio = models.CharField(max_length=300, blank=True)

    def __str__(self):
        return self.user.username
