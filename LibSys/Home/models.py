from datetime import datetime, timedelta
from typing import Optional

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

class Books(models.Model):

    Bid = models.AutoField(primary_key=True)
    book_name = models.CharField(max_length=200, null=False)
    quantity = models.PositiveIntegerField()
    author = models.TextField(default='anonymous', null=False)
    genre = models.TextField(null=True, default='unknown')
    fine = models.PositiveSmallIntegerField(null=False, default=50)
    available_quantity = models.PositiveIntegerField(default=0)
    
    def __str__(self) -> str:
        return self.book_name

    def save(self, *args, **kwargs) -> None:
        if self._state.adding:
            self.available_quantity = self.quantity
        super().save(*args, **kwargs)   
        
    def is_issued_and_not_returned(self, user: User) -> bool:
        return Issued.objects.filter(book=self, user=user, submit=False).exists()

class Issued(models.Model):
    Issue_No = models.AutoField(primary_key=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True) 
    book = models.ForeignKey(Books, on_delete=models.CASCADE)
    days = models.PositiveIntegerField(default=10)
    submit = models.BooleanField(default=False)
    create = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.book.book_name

    @property
    def due_date(self) -> Optional[datetime]:
        if self.create is None:
            return None
        return self.create + timedelta(days=self.days)

    @property
    def is_overdue(self) -> bool:
        due = self.due_date
        if self.submit or due is None:
            return False
        return timezone.now() > due

    @property
    def accrued_fine(self) -> int:
        due = self.due_date
        if self.submit or due is None:
            return 0
        now = timezone.now()
        if now <= due:
            return 0
        overdue_days = max(1, (now - due).days)
        return overdue_days * self.book.fine

    class Meta:
        ordering = ['user']