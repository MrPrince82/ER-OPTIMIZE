# 🚑 ER-OPTIMIZE
## Emergency Vehicle Route Optimization & Response Management System

**ER-OPTIMIZE** is an intelligent emergency vehicle dispatch and route optimization platform designed to improve emergency response coordination through GPS-based vehicle tracking, automated fleet assignment, and optimized road-network routing.

The system integrates **OpenStreetMap (OSMnx), NetworkX, A* pathfinding, Django REST Framework, PostgreSQL, and interactive Leaflet maps** to support emergency request management and coordination between citizens, emergency organizations, drivers, and administrators.

> **Project Type:** Academic Software Prototype  
> **Primary Focus:** Emergency Ambulance & Response Management  
> **Repository:** https://github.com/MrPrince82/ER-OPTIMIZE

---

## 📌 Table of Contents

- [Overview](#-overview)
- [Key Features](#-key-features)
- [System Architecture](#-system-architecture)
- [Technology Stack](#-technology-stack)
- [Project Structure](#-project-structure)
- [Installation and Setup](#-installation-and-setup)
- [Environment Configuration](#-environment-configuration)
- [Database Setup](#-database-setup)
- [Running the Application](#-running-the-application)
- [Automated Testing](#-automated-testing)
- [Routing and Optimization](#-routing-and-optimization)
- [Security](#-security)
- [Current Limitations](#-current-limitations)
- [Future Enhancements](#-future-enhancements)
- [Disclaimer](#-disclaimer)

---

## 🌟 Overview

Emergency situations require fast coordination, accurate location information, and efficient allocation of available emergency vehicles.

ER-OPTIMIZE provides a centralized platform where citizens can submit emergency requests, organizations can manage their fleets, drivers can receive dispatch information and share their GPS locations, and administrators can monitor emergency operations.

The system aims to reduce manual coordination and improve vehicle assignment using road-network-based travel-time estimates.

---

## 🚨 Key Features

### 👤 1. Citizen Portal

- **Emergency Request Submission:** Raise Medical, Fire, and Police emergency requests.
- **Live GPS Location:** Detect the user's current location through the browser Geolocation API.
- **Interactive Location Selection:** Select an emergency location using a draggable Leaflet map marker.
- **Intelligent Vehicle Assignment:** Find and assign an eligible emergency vehicle based on availability and route estimates.
- **Emergency Status Tracking:** Monitor the progress of submitted emergency requests.
- **Live Vehicle Tracking:** View the assigned vehicle's reported GPS location on an interactive map.
- **Dispatch Notifications:** View emergency and dispatch status updates.

### 🏢 2. Organization Portal

Designed for hospitals, fire stations, and police organizations.

- **Organization Registration:** Register emergency institutions with official organizational details.
- **Admin Verification:** Newly registered organizations require administrative approval.
- **Fleet Management:** Register and manage emergency vehicles.
- **Vehicle Status Management:** Monitor vehicle availability using `AVAILABLE`, `BUSY`, and `OFFLINE` statuses.
- **Hospital Capacity Management:** Maintain emergency bed and ICU availability information.
- **Active Dispatch Monitoring:** View emergency requests assigned to organizational vehicles.

### 🚑 3. Driver Portal

- **Secure Driver Login:** Authenticate drivers using their registered vehicle ID and PIN.
- **Assigned Emergency Details:** View dispatch information associated with the authenticated vehicle.
- **Response Status Updates:** Update the progress of assigned emergency operations.
- **Live GPS Sharing:** Share actual device coordinates using browser geolocation.
- **Location Updates:** Send vehicle location information to the backend.
- **Operational Status:** View relevant vehicle and dispatch information.

### 🛡️ 4. Admin Governance Portal

- **Organization Approval:** Review and manage organization registration applications.
- **Organization Management:** Approve, reject, or suspend organizations.
- **Fleet Oversight:** Monitor registered emergency vehicles and their operational status.
- **Emergency Management:** Monitor and manage emergency requests.
- **Dispatch Monitoring:** Review vehicle assignments and emergency response operations.
- **System Statistics:** Access operational information and dashboard statistics.

---

## 🏗️ System Architecture

ER-OPTIMIZE follows a frontend-backend architecture with REST API communication.

```text
┌───────────────────────────────────────────────────────────┐
│                     FRONTEND (SPA)                        │
│                                                           │
│        HTML5 • CSS3 • JavaScript • Leaflet.js             │
└────────────────────────────┬──────────────────────────────┘
                             │
                       REST APIs / JSON
                             │
┌────────────────────────────▼──────────────────────────────┐
│                    DJANGO BACKEND                         │
│                                                           │
│    Django REST Framework • Emergency API                  │
│    Authentication • Fleet Management • Dispatch Logic     │
└────────────────────────────┬──────────────────────────────┘
                             │
                 ┌───────────┴───────────┐
                 │                       │
                 ▼                       ▼
┌─────────────────────────┐  ┌──────────────────────────────┐
│   ROUTING ENGINE        │  │       DATABASE               │
│                         │  │                              │
│   OSMnx                 │  │   PostgreSQL                 │
│   NetworkX              │  │                              │
│   A* Pathfinding        │  │   Emergency Requests         │
│   Travel-time Costs     │  │   Vehicle Records            │
│                         │  │   Organizations               │
└─────────────────────────┘  │   GPS Location Records       │
                             └──────────────────────────────┘
```

---

## 💻 Technology Stack

| Component | Technologies |
|---|---|
| Programming Language | Python |
| Backend Framework | Django, Django REST Framework |
| Database | PostgreSQL |
| Frontend | HTML5, CSS3, JavaScript (ES6+) |
| Interactive Maps | Leaflet.js |
| Map Tiles | Esri World Street Map |
| Road Network | OpenStreetMap, OSMnx |
| Graph Processing | NetworkX |
| Routing Algorithm | A* Search |
| GPS Tracking | Browser Geolocation API |
| Testing | Django Automated Test Framework |
| Version Control | Git and GitHub |

---

## 📂 Project Structure

```text
ER-OPTIMIZE/
│
├── backend/
│   ├── backend/
│   │   ├── settings.py
│   │   ├── urls.py
│   │   └── ...
│   │
│   ├── emergency_api/
│   │   ├── migrations/
│   │   ├── admin.py
│   │   ├── models.py
│   │   ├── services.py
│   │   ├── tests.py
│   │   ├── urls.py
│   │   └── views.py
│   │
│   ├── manage.py
│   └── migrate_to_postgres.py
│
├── core_engine/
│   ├── astar_routing.py
│   └── traffic_provider.py
│
├── frontend/
│   ├── css/
│   │   └── style.css
│   │
│   ├── js/
│   │   ├── app.js
│   │   └── libphonenumber-min.js
│   │
│   └── index.html
│
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## 🚀 Installation and Setup

### 1. Prerequisites

Install the following software:

- Python 3.10 or compatible version
- PostgreSQL
- Git
- pip package manager

### 2. Clone the Repository

```bash
git clone https://github.com/MrPrince82/ER-OPTIMIZE.git

cd ER-OPTIMIZE
```

### 3. Create a Virtual Environment

**Windows PowerShell:**

```powershell
python -m venv venv

.\venv\Scripts\Activate.ps1
```

**Linux / macOS:**

```bash
python -m venv venv

source venv/bin/activate
```

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

---

## ⚙️ Environment Configuration

Create a local `.env` file using the provided example:

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
```

**Linux / macOS:**

```bash
cp .env.example .env
```

Configure the following settings in `.env`:

```env
DJANGO_DEBUG=False

DJANGO_SECRET_KEY=your-secure-secret-key

ALLOWED_HOSTS=127.0.0.1,localhost

DB_ENGINE=postgres

DB_NAME=er_optimize_db
DB_USER=postgres
DB_PASSWORD=your-postgresql-password
DB_HOST=localhost
DB_PORT=5432

ADMIN_EMAIL=your-admin-email
ADMIN_PASSWORD=your-private-admin-password
```

Use your own secure credentials and ensure the environment variable names match the application's settings.

**Important:** Never commit `.env`, database passwords, secret keys, or private API credentials to GitHub.

---

## 🗄️ Database Setup

### 1. Create PostgreSQL Database

Open PostgreSQL or pgAdmin and create a database:

```sql
CREATE DATABASE er_optimize_db;
```

Configure the database connection details in `.env`.

### 2. Apply Database Migrations

From the project root:

```bash
python backend/manage.py migrate
```

### 3. Create a Django Superuser

```bash
python backend/manage.py createsuperuser
```

Follow the prompts to create an administrator account for Django's built-in administration interface.

Application-specific operator credentials may require separate environment configuration.

---

## ▶️ Running the Application

Start the Django development server:

```bash
python backend/manage.py runserver 127.0.0.1:8000
```

Open the application in your browser:

**http://127.0.0.1:8000**

Keep the development server running while using the application.

---

## 🧪 Automated Testing

Run the backend test suite:

```bash
python backend/manage.py test emergency_api
```

The automated tests are intended to validate areas such as:

- Emergency request workflows.
- Vehicle assignment and availability.
- Backend API behavior.
- Authentication and authorization.
- Routing-related logic.
- Emergency status transitions.
- Dispatch and fleet management operations.

Test results may vary depending on the current code version and database configuration.

---

## 🗺️ Routing and Optimization

The routing engine uses road-network information and graph-based pathfinding.

### A* Pathfinding

The A* algorithm searches for a suitable route through the available road graph using a cost function and heuristic.

The system uses travel-time-oriented route estimation to support emergency vehicle assignment and route selection.

### Road Network Processing

- OpenStreetMap provides road-network data.
- OSMnx supports road graph acquisition and processing.
- NetworkX provides graph operations and pathfinding support.
- A* calculates routes over the available road graph.

### GPS-Based Tracking

The browser Geolocation API is used to obtain device location updates, subject to user permission and device capabilities.

Reported vehicle coordinates are sent to the backend and can be displayed on the operator's map.

---

## 🔐 Security

The project includes security-related mechanisms such as:

- Environment-based configuration.
- Hashed driver PIN storage.
- Authenticated driver access.
- Role-based API access controls.
- Protected emergency and vehicle operations.
- Backend validation of emergency and dispatch requests.

For deployment, configure HTTPS, secure cookies, strong credentials, restricted hosts, and appropriate production security settings.

---

## ⚠️ Current Limitations

- The available road graph currently covers a limited area around Greater Noida.
- Route calculation outside the available graph coverage may not be supported.
- A live third-party traffic data provider is not currently configured.
- Travel-time estimates are prototype estimates and are not guaranteed real-world response times.
- Browser GPS accuracy depends on device hardware, permissions, and network conditions.
- Production deployment and integration with official emergency service providers require additional work and validation.

---

## 🔮 Future Enhancements

Potential future improvements include:

- Integration with live traffic data providers.
- Expanded road graph coverage.
- Improved ETA prediction using validated historical travel data.
- Advanced fleet analytics and reporting.
- Push notifications for emergency updates.
- Dedicated Android and iOS applications.
- Production-grade cloud deployment.
- Integration with official emergency response organizations.

---

## 🎓 Project Purpose

ER-OPTIMIZE is an academic software prototype developed to demonstrate the application of web technologies, GPS tracking, database management, emergency fleet coordination, and graph-based route optimization.

Its purpose is to explore how intelligent software systems can support emergency response coordination.

---

## ⚖️ Disclaimer

ER-OPTIMIZE is an academic prototype and is not a certified emergency dispatch service.

It must not be used as a substitute for official emergency services. Vehicle availability, GPS accuracy, routing estimates, and system uptime are not guaranteed for real-world emergency operations.

---

## 👨‍💻 Repository

**GitHub:** https://github.com/MrPrince82/ER-OPTIMIZE

Contributions, suggestions, and feedback are welcome.
