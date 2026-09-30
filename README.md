# ER-OPTIMIZE: Emergency Vehicle Route Optimization System

An intelligent, AI-powered emergency vehicle routing and fleet dispatch platform combining **OpenStreetMap (OSMnx)** road graphs, **A\* shortest travel-time routing**, and **Machine Learning travel-time prediction** with multi-role portal governance (Citizen, Organization, Admin).

---

## 🌟 Key Features

### 👤 Citizen Portal
* **One-Click Dispatch**: Raise Medical (Ambulance), Fire (Fire Truck), or Police emergencies.
* **Dual Location Selection**: Pinpoint emergency location via Live GPS (`watchPosition`) or draggable interactive Leaflet map pin with reverse geocoding.
* **Automatic Intelligent Dispatch**: Backend locks and dispatches the optimal emergency vehicle with the lowest travel time using A* routing.
* **Dedicated Live Tracking**: Real-time Leaflet tracking screen showing vehicle movements, destination marker, route corridor, live ETA, remaining distance, and in-app dispatch notification timeline.
* **Dynamic Route Recalculation**: Live rerouting under changing traffic conditions with instant travel-time savings.

### 🏢 Organization Portal (Hospitals, Fire Stations, Police)
* **Official Onboarding**: Register emergency institutions with official registration numbers and contact information.
* **Verification Gate**: Newly registered organizations start in `PENDING` status and require Admin approval before operational deployment.
* **Fleet Management**: Add units with sequential unique IDs (`AMB-000X`, `FIR-000X`, `POL-000X`) and toggle statuses (`AVAILABLE`, `BUSY`, `OFFLINE`).
* **Hospital Capacity Management**: Live tracking and real-time updates for emergency bed availability and ICU capacity.
* **Active Dispatches Overview**: Real-time view of emergency calls assigned to the organization's fleet.

### 🛡️ Admin Governance Portal
* **Application Review Queue**: Approve, reject (with mandatory justification reason), or suspend organizations.
* **District-Wide Fleet Oversight**: Live telemetry monitoring across all emergency services.
* **AI Model Validation KPIs**: Real-time evaluation metrics for the Random Forest travel-time model ($R^2$ variance, MAE, RMSE).
* **One-Click Fleet Emergency Reset**: Instant restoration of all fleet units to `AVAILABLE`.

---

## 🏗️ Architecture & Tech Stack

```
┌─────────────────────────────────────────────────────────────┐
│                    FRONTEND (SPA)                           │
│     HTML5 • CSS3 Glassmorphism • Vanilla JS • Leaflet.js    │
└──────────────────────────────┬──────────────────────────────┘
                               │ REST APIs / JSON
┌──────────────────────────────▼──────────────────────────────┐
│                    DJANGO REST BACKEND                      │
│     Emergency API • Concurrency Locks • Auth Tokens (HMAC)  │
└──────────────────────────────┬──────────────────────────────┘
                               │
       ┌───────────────────────┴───────────────────────┐
       ▼                                               ▼
┌─────────────────────────────┐         ┌─────────────────────────────┐
│    ROUTING & ROAD GRAPH     │         │   TRAFFIC PREDICTION (ML)   │
│  OSMnx • NetworkX • A* Path │         │ Random Forest • Scikit-learn│
│ Iterative Edge Penalties (k)│         │ Rush-hour & Weather Factors │
└─────────────────────────────┘         └─────────────────────────────┘
```

* **Backend**: Django 5.x, Django REST Framework, SQLite
* **Core Engine**: OSMnx, NetworkX, GeoPandas, NumPy, Pandas
* **Machine Learning**: Scikit-learn (Random Forest Regressor)
* **Frontend**: Vanilla JavaScript (ES6+), Leaflet.js, Esri World Street Map raster tiles, Modern CSS

---

## 🚀 Quickstart Guide

### 1. Prerequisites
* Python 3.10+ installed
* Git installed

### 2. Clone and Setup
```bash
# Clone the repository
git clone <your-repo-url>
cd EmergencyRouteOptimizer

# Create and activate virtual environment
python -m venv venv

# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# Linux / macOS:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Initialize & Run
```bash
# Apply database migrations
python backend/manage.py migrate

# Start the server
python backend/manage.py runserver 127.0.0.1:8000
```
Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in your browser.

---

## 🔑 Default Credentials for Testing

| Role | Email | Password |
|---|---|---|
| **Admin** | `admin@gnoida.gov.in` | `adminpassword123` |
| **Hospital** | `sharda.hospital@gnoida.gov.in` | `password123` |
| **Fire Service** | `fire.surajpur@up.gov.in` | `password123` |
| **Police** | `sho.knowledgepark@uppolice.gov.in` | `password123` |
| **Citizen** | Guest mode or register new | Any password (min 6 chars) |

---

## 🧪 Running Automated Tests
```bash
python backend/manage.py test emergency_api
```
All 20 test suites evaluate concurrency locks, routing invariants, authorization gates, and lifecycle notifications.
