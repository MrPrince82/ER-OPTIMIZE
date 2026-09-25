# ER-OPTIMIZE: Emergency Vehicle Route Optimization System — Final Walkthrough

The **ER-OPTIMIZE** system has been refactored and streamlined according to the latest requirements:
1. **Complete Removal of Waterlogging**: All waterlogged roads pages, navigation items, cards, markers, models, choices, and seed data have been eliminated. Road hazards are now generalized (`ACCIDENT_BLOCK`, `POTHOLE`, `CONSTRUCTION`) and managed strictly in the Admin Portal for road obstacle avoidance.
2. **Citizen Flow Redesign (Progressive Disclosure)**:
   * **Citizen Navigation**: Strictly limited to `Home`, `Raise Emergency`, `Track Emergency`, and `Profile`.
   * **Citizen Home**: Features **exactly 2 prominent action cards**: `[🚨 Raise Emergency]` and `[📍 Track Active Emergency]`.
   * **Raise Emergency Flow**: Select type (Medical 🚑, Fire 🚒, Police 🚓) $\to$ Location selection (`📍 Use My Current Location` with GPS permission check or `Enter location manually` with presets/map pin) $\to$ Simple confirmation modal $\to$ Automatic vehicle assignment (`Assigned Unit: AMB-0004`, `Status: On the Way`, `ETA: 8 min`) $\to$ Clean dedicated Tracking screen.
   * **Non-Technical Messaging**: Clean status badges and reassurance: *"Route optimized based on current road conditions."*
   * **Empty State**: Displays *"You don't have an active emergency request."* with a direct button to `[🚨 Raise Emergency Now]`.
3. **Role-Segregated Portals**:
   * **Citizen Portal**: Fast, non-technical emergency dispatch and live tracking.
   * **Organization Portal**: Role-specific dashboards for Hospitals (ambulances + bed/ICU tracker), Fire Services, and Police Divisions.
   * **Admin Portal**: Review pending organizations (Approve, Reject with Reason, Suspend) and road hazard management.
4. **Unique Sequential Vehicle IDs**: `AMB-0001`, `FIRE-0001`, `POL-0001` auto-generated sequentially without collisions.
5. **Technology Stack Preserved**: Python 3.12, Django 5.x, SQLite, OSMnx, NetworkX, Leaflet.js, and Scikit-learn Random Forest.

---

## Architectural & Role-Segregated Overview

```
 ┌────────────────────────────────────────────────────────────────────────────────────────┐
 │                           EMERGENCY HOTLINE REFERENCE BAR                              │
 │   🚨 GREATER NOIDA EMERGENCY NETWORK | 112 (National), 102 (Ambulance),                │
 │                                        101 (Fire Brigade), 100 (Police)                │
 └──────────────────────────────────────────┬─────────────────────────────────────────────┘
                                            │
               ┌────────────────────────────┼────────────────────────────┐
               ▼                            ▼                            ▼
 ┌───────────────────────────┐ ┌───────────────────────────┐ ┌───────────────────────────┐
 │      CITIZEN PORTAL       │ │    ORGANIZATION PORTAL    │ │       ADMIN PORTAL        │
 │ • Exactly 2 Cards:        │ │ • Hospital (Bed/ICU +     │ │ • Organization Approval   │
 │   1. Raise Emergency      │ │     Ambulance Fleet)      │ │   (Pending, Approve,      │
 │   2. Track Active Emerg.  │ │ • Fire Service Fleet      │ │    Reject, Suspend)       │
 │ • GPS / Landmark Presets  │ │ • Police Patrol Fleet     │ │ • Road Hazard Management  │
 │ • 2-Step Confirmation     │ │ • Sequential ID generator │ │   (Accident, Pothole,     │
 │ • Auto Nearest Dispatch   │ │   (AMB-0001, FIRE-0001)   │ │    Construction Blocks)   │
 │ • Live Map + Moving Unit  │ │ • Fleet status toggles    │ │ • Obstacle avoidance in   │
 │ • Non-Technical ETA       │ │   (Available, Busy, Off)  │ │   NetworkX graph          │
 └───────────────────────────┘ └───────────────────────────┘ └───────────────────────────┘
```

---

## Key Features & User Experience

### 1. Streamlined Citizen Experience (Progressive Disclosure)
- **Top Hotline Bar**: Always-visible critical phone numbers for rapid dialing (112, 102, 101, 100).
- **Citizen Home**: Exactly two high-contrast cards:
  - **[🚨 Raise Emergency]**: Direct pathway to request urgent assistance.
  - **[📍 Track Active Emergency]**: Direct pathway to monitor dispatched unit in real time.
- **Location Selection (Option A & Option B)**:
  - **Option A (`📍 Use My Current Location`)**: Invokes browser Geolocation API with user permission. If granted, pins coordinates and reverse-geocodes address. If denied, displays a friendly notice and opens manual selection.
  - **Option B (`✏️ Enter Location Manually`)**: Interactive Greater Noida presets (**Pari Chowk**, **Knowledge Park II**, **Sector 37**, **Sharda Hospital**, **Sector 36**) or tap-to-pin anywhere on the Leaflet map.
- **Simple Confirmation Modal**: Summarizes emergency type, address, priority, and contact before dispatching.
- **Automatic Dispatch with Sequential IDs**: Dispatches nearest approved unit matching the requested emergency type (Ambulance for Medical, Fire Truck for Fire, Police Cruiser for Police).
- **Dedicated Live Tracking Screen**:
  - Full-width Leaflet map tracking the vehicle moving along the calculated route.
  - Large non-technical status card: Unit ID, Driver Name, Contact, and Dynamic ETA countdown.
  - Informative reassurance message: *"Route optimized based on current road conditions."*
  - Empty state when no emergency is active with a prominent *"Raise Emergency Now"* button.

### 2. Complete Removal of Waterlogging
- Removed `WATERLOGGING` choice from the database model (`HazardReport`).
- Removed all waterlogging map layers, navigation links, filters, and seed data.
- Hazard reports are now strictly focused on general road hazards:
  - `ACCIDENT_BLOCK`: Severe vehicle collision blockage.
  - `POTHOLE`: Deep road crater or cave-in.
  - `CONSTRUCTION`: Active roadwork and detour obstruction.
- Hazards are managed strictly in the Admin Portal for graph-level dynamic rerouting.

### 3. Organization Fleet & Facility Management
- **Hospital Dashboard**:
  - Live Ambulance fleet (`AMB-xxxx`) management.
  - Sequential ID generator: Auto-allocates `AMB-0001`, `AMB-0002`, `AMB-0003`, etc.
  - Real-time Emergency Bed & ICU Capacity Tracker (Total, Occupied, Available).
  - List of active dispatches and incoming patients.
- **Fire Service Dashboard**:
  - Fire engines (`FIRE-0001`, `FIRE-0002`...).
  - Availability toggles (`AVAILABLE`, `DISPATCHED`, `MAINTENANCE`).
- **Police Division Dashboard**:
  - Patrol cars (`POL-0001`, `POL-0002`...).
  - Active police call assignments.

### 4. Admin Portal & Governance
- **Organization Onboarding**:
  - New organizations register via `/api/auth/register-org/` with status `PENDING`.
  - Pending organizations cannot log in or dispatch until verified.
  - Admins can Approve, Reject with Reason, or Suspend organizations.
- **Road Hazard Review**:
  - Admins review reported road hazards.
  - Approved impassable hazards dynamically apply infinite impedance to corresponding edges in NetworkX, causing the $A^*$ router to immediately calculate an alternate corridor.

---

## Automated Verification Suite

The backend automated test suite (`backend/emergency_api/tests.py`) passed all 9 comprehensive tests:

```text
Creating test database for alias 'default'...
.........
----------------------------------------------------------------------
Ran 9 tests in 0.670s

OK
Destroying test database for alias 'default'...
System check identified no issues (0 silenced).
```

### Test Case Breakdown

| Test Name | Feature Tested | Result |
| :--- | :--- | :---: |
| `test_citizen_flow_and_auto_dispatch` | Citizen requests emergency; system auto-assigns matching unit with sequential ID, ETA, and reassurance message | ✅ PASS |
| `test_citizen_no_matching_vehicle_graceful_response` | When requested vehicle type is unavailable, returns HTTP 503 with emergency 112 helpline instruction | ✅ PASS |
| `test_sequential_vehicle_id_generation` | Sequential IDs (`AMB-0003`, `FIRE-0001`, `POL-0001`) auto-generated without collisions | ✅ PASS |
| `test_organization_registration_and_admin_approval` | Registration starts as `PENDING`, blocks unauthorized access, admin approval enables full access | ✅ PASS |
| `test_organization_add_vehicle_flow` | Approved organization registers vehicle and receives auto-generated unique ID (`AMB-0003`) | ✅ PASS |
| `test_citizen_tracking_progression` | Dispatched emergency transitions from `DISPATCHED` to `ON_THE_WAY` and `ARRIVED` with decreasing distance | ✅ PASS |
| `test_road_hazards_avoidance_no_waterlogging` | General hazards (`ACCIDENT_BLOCK`, `POTHOLE`) are handled; waterlogging is absent | ✅ PASS |
| `test_traffic_prediction_rush_hour_vs_off_peak` | Random Forest predicts higher travel times during rush hours vs off-peak hours | ✅ PASS |
| `test_roadblock_and_restoration` | Roadblock obstruction triggers dynamic A* bypass; unblocking restores optimal corridor | ✅ PASS |

---

## API Endpoints Reference

| Endpoint | Method | Purpose | Status |
| :--- | :---: | :--- | :---: |
| `GET /` | `GET` | Single-Page Application (Citizen, Org, Admin) | `200 OK` |
| `POST /api/emergency/request/` | `POST` | Citizen emergency creation & auto-dispatch | `201 CREATED` |
| `GET /api/emergency/<id>/status/` | `GET` | Citizen live tracking status & vehicle telemetry | `200 OK` |
| `GET /api/hazards/verified/` | `GET` | Verified hazards for admin road avoidance | `200 OK` |
| `POST /api/auth/register-org/` | `POST` | Organization registration (`PENDING` status) | `201 CREATED` |
| `POST /api/auth/login-org/` | `POST` | Organization authentication (checks verified status) | `200 OK / 403` |
| `GET /api/admin/organizations/` | `GET` | Admin organization review list | `200 OK` |
| `POST /api/admin/verify-org/` | `POST` | Admin approve/reject/suspend organization | `200 OK` |
| `POST /api/admin/verify-hazard/` | `POST` | Admin hazard verification & graph blockage | `200 OK` |
| `GET /api/org/<id>/dashboard/` | `GET` | Hospital/Fire/Police dedicated dashboard | `200 OK` |
| `POST /api/org/<id>/add-vehicle/` | `POST` | Auto-assign unique sequential ID & register vehicle | `201 CREATED` |
| `GET /api/vehicles/` | `GET` | Fleet overview with unique IDs & live coordinates | `200 OK` |

---

## How to Verify in Browser

1. Navigate to:
   ```text
   http://127.0.0.1:8000/
   ```
2. **Citizen Experience**:
   * Inspect the emergency hotline bar at the top (`112`, `102`, `101`, `100`).
   * Observe the clean dashboard with **exactly two cards**: `[🚨 Raise Emergency]` and `[📍 Track Active Emergency]`. Notice that "Waterlogging" and "Report Hazard" are absent from the citizen interface.
   * Click **"🚨 Raise Emergency"**.
   * Test **Option A (`📍 Use My Current Location`)** or **Option B (`✏️ Enter Location Manually`)** with Greater Noida landmark presets.
   * Click **"🚨 Request Emergency Help"**, review the confirmation modal, and confirm.
   * Verify the auto-dispatch assignment banner displaying the unit (e.g. `AMB-0002`), driver name, and message: *"Route optimized based on current road conditions."*
   * Click **"📍 Live Tracking"** to watch the vehicle progress on the Leaflet map with live countdown.
3. **Organization Portal**:
   * Click **"🏢 Organization"** in the top-right portal switcher.
   * Switch between **Hospital**, **Fire Service**, and **Police Division** tabs.
   * Click **"+ Add Emergency Vehicle"** to verify sequential ID generation (`AMB-0004`, `FIRE-0002`, etc.).
   * Adjust ICU/Emergency bed capacity on the Hospital tab.
4. **Admin Portal**:
   * Click **"🛡️ Admin"** in the top-right portal switcher.
   * Review pending organization applications and click **Approve** or **Reject**.
   * Review road hazard reports and verify dynamic route avoidance on the road network.
