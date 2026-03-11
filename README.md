
## English

### Summary and Context
This project was developed as a technical test for the Django Developer position at Spotter IA . The API fully meets the requirements: fuel station management, geocoding, routing, distance calculations, cost estimation, and clear documentation.

### Main Tasks
- Develop a RESTful API for route planning and fuel stop optimization.
- Integrate geocoding and routing (GRAPHHOPPER).
- Manage a dataset of fuel stations with prices, coordinates, etc.
- Provide technical documentation and a data injection script.

### Features
- Geocoding and routing via GraphHopper
- Distance calculation and GeoJSON geometry output
- Selection of stations near the route corridor and optimized stop planning based on range
- Estimation of required fuel volume and total cost from station prices

### Tech Stack
- Python 3.x
- Django 5.x, Django REST Framework
- SQLite (default)
- GraphHopper for geocoding and routing

### Project Structure
- api/: Django app (views, serializers, models, urls)
- templates/api/map.html: basic UI page
- load/: dataset loading/utilities (e.g., load_fuel_price.py)
- doc/: documentation and dataset (PDF and CSV)

### Prerequisites
See requirements.txt. Install dependencies:

```
pip install -r requirements.txt
```

### Configuration
Set the GraphHopper key in Job_Spotter/settings.py (development) or via environment variables in production. The code uses:
- GRAPH_HOPPER_API_KEY: your GraphHopper API key
- GRAPH_HOPPER_BASE_URL (optional): https://graphhopper.com by default

Note: Depending on your GraphHopper plan, the Geocoding service may require a subscription level. If you get 403 Forbidden on geocoding, check your key/plan, or temporarily use a free geocoder (Nominatim) while keeping GraphHopper for routing.

### Database
SQLite is configured by default. The project includes a FuelPrice model and expects data. Use the loading script if needed:

```
python manage.py migrate
python load/load_fuel_price.py
```

### Run the server

```
python manage.py runserver
```

Open http://127.0.0.1:8000/ in your browser.

### API
Base path: /api/

- POST /api/route/
  - Body (JSON):
    - start: string (e.g., "New York, NY")
    - end: string (e.g., "Los Angeles, CA")
  - Response (JSON):
    - route: { geometry: LineString GeoJSON, distance_km: number, distance_miles: number }
    - stops: list of selected stations with price and approximate distance along the route
    - estimated: { liters_needed, estimated_cost_usd, price_used_per_liter }

Errors return: error, message, status_code. Examples: geocoding_failed, routing_failed, unreachable.

### Accuracy notes
- Reference distance comes from ORS (meters → km). Haversine distances are used for sampling and approximations.
- Station selection uses a corridor around sampled points (configurable in views.py) and an approximate distance along the route. For production, consider a spatial index and snapping logic.

### Test example

```
curl -X POST http://127.0.0.1:8000/api/route/ \
  -H "Content-Type: application/json" \
  -d '{"start":"New York, NY","end":"Los Angeles, CA"}'
```

### Troubleshooting
- 400 with geocoding_failed: locations not found or geocoding failed; check your key and try a more precise query.
- 400 with routing_failed: routing failed; try other inputs.
- 403 from ORS geocoding: check ORS_API_KEY and your plan; ORS geocoding expects the header `api-key: <key>`. Update views.py if needed.


## Français

### Résumé et contexte
Ce projet a été réalisé dans le cadre d’un test technique pour le poste de Développeur Django chez Spotter IA . L’API respecte l’ensemble des exigences du cahier des charges : gestion de stations-service, géocodage, routage, calculs de distance, estimation de coût, et documentation claire.

### Missions principales
- Développer une API RESTful pour la planification d’itinéraires et l’optimisation des arrêts carburant.
- Intégrer le géocodage et le routage (OpenRouteService).
- Gérer un dataset de stations-service avec prix, coordonnées, etc.
- Fournir une documentation technique et un script d’injection de données.

### Fonctionnalités
- Géocodage et routage via OpenRouteService (ORS)
- Calcul de la distance et retour de la géométrie en GeoJSON
- Sélection de stations proches du corridor de route et planification d’arrêts optimisés selon l’autonomie
- Estimation du volume de carburant requis et du coût total à partir des prix des stations

### Pile technique
- Python 3.x
- Django 5.x, Django REST Framework
- SQLite (par défaut)
- OpenRouteService pour le géocodage et l’itinéraire

### Structure du projet
- api/: application Django (views, serializers, models, urls)
- templates/api/map.html: page UI basique
- load/: chargement/utilitaires du dataset (ex: load_fuel_price.py)
- doc/: documentation et dataset (PDF et CSV)

### Prérequis
Voir requirements.txt. Installer les dépendances :

```
pip install -r requirements.txt
```

### Configuration
Définir la clé ORS dans Job_Spotter/settings.py (développement) ou via variables d’environnement en production. Le code utilise :
- ORS_API_KEY : votre clé OpenRouteService
- ORS_BASE_URL (optionnel) : https://api.openrouteservice.org par défaut

Remarque : selon votre plan ORS, le service de Géocodage peut nécessiter un niveau d’abonnement. En cas de 403 Forbidden sur le géocodage, vérifiez votre clé/plan, ou utilisez temporairement un geocoder gratuit (Nominatim) tout en conservant ORS pour le routage.

### Base de données
SQLite est configuré par défaut. Le projet inclut un modèle FuelPrice et attend des données. Utilisez le script de chargement si besoin :

```
python manage.py migrate
python load/load_fuel_price.py
```

### Lancer le serveur

```
python manage.py runserver
```

Ouvrir http://127.0.0.1:8000/ dans un navigateur.

### API
Chemin de base : /api/

- POST /api/route/
  - Corps (JSON):
    - start: chaîne (ex : "New York, NY")
    - end: chaîne (ex : "Los Angeles, CA")
  - Réponse (JSON):
    - route : { geometry: LineString GeoJSON, distance_km: nombre, distance_miles: nombre }
    - stops : liste des stations retenues avec prix et distance approximative le long de l’itinéraire
    - estimated : { liters_needed, estimated_cost_usd, price_used_per_liter }

Les erreurs retournent : error, message, status_code. Exemples : geocoding_failed, routing_failed, unreachable.

### Notes sur la précision
- La distance de référence provient d’ORS (mètres → km). Les distances cumulées par haversine servent à l’échantillonnage et aux approximations.
- La sélection des stations utilise un corridor autour des points échantillonnés (paramétrable dans views.py) et une distance approximative le long de la route. Pour la production, envisager un index spatial et une logique de snapping.

### Exemples de test

```
curl -X POST http://127.0.0.1:8000/api/route/ \
  -H "Content-Type: application/json" \
  -d '{"start":"New York, NY","end":"Los Angeles, CA"}'
```

### Dépannage
- 400 avec geocoding_failed : les lieux n’ont pas été trouvés ou le géocodage a échoué ; vérifier la clé et tenter une requête plus précise.
- 400 avec routing_failed : le routage a échoué ; essayer d’autres entrées.
- 403 depuis ORS geocoding : vérifier ORS_API_KEY et le plan ; ORS geocoding attend l’en‑tête `api-key: <clé>`. Mettre à jour views.py si nécessaire.

---

