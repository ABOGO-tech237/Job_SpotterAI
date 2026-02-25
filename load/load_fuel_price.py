import pandas as pd
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Job_Spotter.settings')
import django
django.setup()


from api.models import FuelPrice

def load_csv(csv_file_path):

    df = pd.read_csv(csv_file_path)


    df = df.rename(columns={
        'OPIS Truckstop ID': 'truckstop_id',
        'Truckstop Name': 'name',
        'Address': 'address',
        'City': 'city',
        'Rack ID' : 'ract_id',
        'State': 'state',
        'Latitude': 'latitude',
        'Longitude': 'longitude',
        'Retail Price': 'price'
    })

    # Importer en base
    records = df.to_dict('records')

    for record in records:
        FuelPrice.objects.update_or_create(
            truckstop_id=record['truckstop_id'],
            defaults=record
        )


if __name__ == "__main__":
    load_csv("../doc/fuel-prices-for-be-assessment.csv")

