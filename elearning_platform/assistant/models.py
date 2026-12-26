from django.db import models


class Usage(models.Model):
    """How many AI requests a user, visitor or pool made on a day (for daily limits)."""

    key = models.CharField(max_length=80)
    day = models.DateField()
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["key", "day"], name="assistant_usage_key_day")]
        indexes = [models.Index(fields=["day"])]

    def __str__(self):
        return f"{self.key} on {self.day}: {self.count}"
