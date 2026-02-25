from rest_framework import serializers
from api.models import FuelPrice


class FuelPriceSerializer(serializers.ModelSerializer):


    class Meta:
        model = FuelPrice
        fields = '__all__'


class RouteRequestSerializer(serializers.Serializer):

    start = serializers.CharField(
        max_length=255,
        required=True,
        help_text="Lieu de départ (ex: New York, NY ou 40.7128,-74.0060)"
    )
    end = serializers.CharField(
        max_length=255,
        required=True,
        help_text="Lieu d'arrivée (ex: Los Angeles, CA ou 34.0522,-118.2437)"
    )

    def validate(self, data):

        if data['start'].strip().lower() == data['end'].strip().lower():
            raise serializers.ValidationError(
                "Le point de départ et d'arrivée doivent être différents"
            )
        return data


class FuelStopSerializer(serializers.Serializer):

    # Infos de la station
    name = serializers.CharField()
    address = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()
    price = serializers.FloatField()

    # Infos de navigation
    distance_from_start_miles = serializers.FloatField(
        help_text="Distance parcourue depuis le départ en miles"
    )
    distance_from_start_km = serializers.FloatField(
        help_text="Distance parcourue depuis le départ en km"
    )



class ErrorResponseSerializer(serializers.Serializer):

    error = serializers.CharField(
        help_text="Type d'erreur"
    )
    message = serializers.CharField(
        help_text="Description détaillée de l'erreur"
    )
    status_code = serializers.IntegerField(
        help_text="Code HTTP"
    )