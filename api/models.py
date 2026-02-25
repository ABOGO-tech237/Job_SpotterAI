from django.db import models

# Create your models here.

class FuelPrice(models.Model):
    """Modèle pour stocker les prix du carburant"""
    truckstop_id = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=300)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    ract_id = models.CharField(max_length=50)
    latitude = models.FloatField(null=True,blank=True)
    longitude = models.FloatField(null=True,blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=3)
    date_updated = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['state', 'price']),
            models.Index(fields=['latitude', 'longitude']),
        ]

    def __str__(self):
        return f"{self.name} - {self.state} - ${self.price}"