// ER-OPTIMIZE Master Application JavaScript
// Roles: Citizen, Organization, Admin
// Clean, Compact, Role-Segregated, RBAC Token Authenticated

// ============================================================================
// GLOBAL APPLICATION STATE
// ============================================================================

let activePortal = 'CITIZEN'; // 'CITIZEN', 'ORGANIZATION', 'ADMIN'
let currentEmergency = null;
let trackingInterval = null;

// Auth State (Persistent across sessions)
let citizenToken = localStorage.getItem('er_citizen_token') || null;
let citizenUser = null;
try {
    citizenUser = JSON.parse(localStorage.getItem('er_citizen_user') || 'null');
} catch (e) {
    citizenUser = null;
}

let orgToken = localStorage.getItem('er_org_token') || null;
let orgData = null;
try {
    orgData = JSON.parse(localStorage.getItem('er_org_data') || 'null');
} catch (e) {
    orgData = null;
}
let currentOrgId = orgData ? orgData.organization_id : null;

let adminToken = localStorage.getItem('er_admin_token') || null;

// Leaflet Maps
let citizenPickerMap = null;
let citizenPickerMarker = null;
let citizenTrackingMap = null;
let trackingVehicleMarker = null;
let trackingPolyline = null;
let trackingDestMarker = null;

// Citizen Emergency Draft State
let selectedCoords = [28.4615, 77.4945]; // Sector 37 Greater Noida
let selectedIncidentType = 'MEDICAL';
let locationTypeDesc = 'Default Area';

// Load saved active emergency if any
try {
    const savedEmg = localStorage.getItem('er_current_emergency');
    if (savedEmg) {
        currentEmergency = JSON.parse(savedEmg);
    }
} catch (e) {
    currentEmergency = null;
}

// ============================================================================
// TOAST NOTIFICATION UTILITY
// ============================================================================

function showToast(message, type = 'info', duration = 4000) {
    let container = document.getElementById('toast-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'toast-container';
        document.body.appendChild(container);
    }

    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;

    const icon = type === 'success' ? '✅' : (type === 'error' ? '❌' : (type === 'warning' ? '⚠️' : 'ℹ️'));

    toast.innerHTML = `
        <div class="toast-msg"><span>${icon}</span> <span>${message}</span></div>
        <button class="toast-close" onclick="this.parentElement.remove()">✕</button>
    `;

    container.appendChild(toast);

    setTimeout(() => toast.classList.add('show'), 20);

    setTimeout(() => {
        toast.classList.remove('show');
        setTimeout(() => toast.remove(), 300);
    }, duration);
}

// ============================================================================
// INITIALIZATION
// ============================================================================

document.addEventListener('DOMContentLoaded', () => {
    switchPortal('CITIZEN');
    initCitizenLocationPickerMap();
});

// ============================================================================
// 1. PORTAL MANAGEMENT & NAVIGATION (ROLE ISOLATION)
// ============================================================================

function switchPortal(portal) {
    activePortal = portal;

    // Update portal switcher buttons
    document.querySelectorAll('.portal-btn').forEach(btn => btn.classList.remove('active'));
    const btn = document.getElementById(`btn-portal-${portal.toLowerCase()}`);
    if (btn) btn.classList.add('active');

    const navContainer = document.getElementById('nav-links-container');
    const portalTitle = document.getElementById('nav-portal-title');

    // Hide all view containers
    document.querySelectorAll('.view-container').forEach(el => el.classList.remove('active'));

    if (portal === 'CITIZEN') {
        portalTitle.innerText = "Citizen Emergency Portal";
        navContainer.innerHTML = `
            <a class="nav-link active" onclick="switchCitizenView('view-citizen-home')">🏠 Home</a>
            <a class="nav-link" onclick="switchCitizenView('view-citizen-emergency')">🚨 Raise Emergency</a>
            <a class="nav-link" onclick="switchCitizenView('view-citizen-tracking')">📍 Track Emergency</a>
            <a class="nav-link" onclick="switchCitizenView('view-citizen-profile')">👤 Profile</a>
        `;
        switchCitizenView('view-citizen-home');

    } else if (portal === 'ORGANIZATION') {
        portalTitle.innerText = "Organization Dispatch Portal";
        navContainer.innerHTML = `
            <a class="nav-link active" onclick="switchOrgView()">🏢 Fleet Dashboard</a>
        `;
        const viewOrg = document.getElementById('view-org-portal');
        if (viewOrg) viewOrg.classList.add('active');

        if (orgToken && currentOrgId) {
            document.getElementById('org-auth-wrapper').style.display = 'none';
            document.getElementById('org-box-dashboard').style.display = 'block';
            loadOrgDashboard(currentOrgId);
        } else {
            document.getElementById('org-auth-wrapper').style.display = 'block';
            document.getElementById('org-box-dashboard').style.display = 'none';
            switchOrgSubTab('LOGIN');
        }

    } else if (portal === 'ADMIN') {
        portalTitle.innerText = "Administrative Governance";
        navContainer.innerHTML = `
            <a class="nav-link active" onclick="switchAdminView()">🛡️ Admin Dashboard</a>
        `;
        const viewAdmin = document.getElementById('view-admin-portal');
        if (viewAdmin) viewAdmin.classList.add('active');

        if (adminToken) {
            document.getElementById('admin-login-box').style.display = 'none';
            document.getElementById('admin-dashboard-view').style.display = 'block';
            loadAdminData();
        } else {
            document.getElementById('admin-login-box').style.display = 'block';
            document.getElementById('admin-dashboard-view').style.display = 'none';
        }
    }
}

function switchToCitizenHome() {
    switchPortal('CITIZEN');
}

function switchCitizenView(viewId) {
    document.querySelectorAll('.view-container').forEach(el => el.classList.remove('active'));
    const target = document.getElementById(viewId);
    if (target) target.classList.add('active');

    // Update nav active link
    const navLinks = document.querySelectorAll('#nav-links-container .nav-link');
    navLinks.forEach(nl => nl.classList.remove('active'));
    if (viewId === 'view-citizen-home' && navLinks[0]) navLinks[0].classList.add('active');
    if (viewId === 'view-citizen-emergency' && navLinks[1]) navLinks[1].classList.add('active');
    if (viewId === 'view-citizen-tracking' && navLinks[2]) navLinks[2].classList.add('active');
    if (viewId === 'view-citizen-profile' && navLinks[3]) navLinks[3].classList.add('active');

    setTimeout(() => {
        if (viewId === 'view-citizen-emergency' && citizenPickerMap) {
            citizenPickerMap.invalidateSize();
        }
        if (viewId === 'view-citizen-tracking') {
            renderCitizenTrackingScreen();
        }
        if (viewId === 'view-citizen-profile') {
            loadCitizenProfile();
        }
    }, 200);
}

function switchOrgView() {
    switchPortal('ORGANIZATION');
}

function switchAdminView() {
    switchPortal('ADMIN');
}

// ============================================================================
// 2. CITIZEN LOCATION SELECTION & MAP INTERACTION
// ============================================================================

function initCitizenLocationPickerMap() {
    const mapEl = document.getElementById('map-citizen-picker');
    if (!mapEl) return;

    if (!citizenPickerMap) {
        citizenPickerMap = L.map('map-citizen-picker').setView(selectedCoords, 13);
        L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
            attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
            subdomains: 'abcd',
            maxZoom: 19
        }).addTo(citizenPickerMap);

        citizenPickerMarker = L.marker(selectedCoords, { draggable: true }).addTo(citizenPickerMap)
            .bindPopup("📍 <b>Emergency Location</b><br>Drag marker to adjust")
            .openPopup();

        citizenPickerMarker.on('dragend', function () {
            const pos = citizenPickerMarker.getLatLng();
            updateSelectedLocation([pos.lat, pos.lng], 'Pin Selected on Map');
        });

        citizenPickerMap.on('click', function (e) {
            updateSelectedLocation([e.latlng.lat, e.latlng.lng], 'Map Click Selected');
        });
    }
}

let citizenGpsWatchId = null;
let lastGpsSyncTime = 0;

function updateSelectedLocation(coords, desc) {
    selectedCoords = coords;
    locationTypeDesc = desc;
    if (citizenPickerMarker) citizenPickerMarker.setLatLng(selectedCoords);
    if (citizenPickerMap) citizenPickerMap.setView(selectedCoords, 14);

    const coordsDisplay = `[${selectedCoords[0].toFixed(4)}, ${selectedCoords[1].toFixed(4)}]`;
    const coordsEl = document.getElementById('picker-coords-text');
    if (coordsEl) coordsEl.innerText = coordsDisplay;

    const inputLoc = document.getElementById('citizen-input-location');
    if (inputLoc) inputLoc.value = `Greater Noida (${selectedCoords[0].toFixed(4)}, ${selectedCoords[1].toFixed(4)})`;
}

function toggleCitizenLiveGps() {
    if (citizenGpsWatchId !== null) {
        stopCitizenLiveGps('User toggled off');
    } else {
        startCitizenLiveGps();
    }
}

function startCitizenLiveGps() {
    const msgEl = document.getElementById('gps-feedback-msg');
    const badgeEl = document.getElementById('gps-accuracy-badge');
    const accVal = document.getElementById('gps-accuracy-val');
    const btnToggle = document.getElementById('btn-toggle-gps');

    msgEl.style.display = 'block';
    msgEl.innerHTML = `<span style="color: #93c5fd;">Acquiring live GPS stream...</span>`;

    if (!navigator.geolocation) {
        msgEl.innerHTML = `<div style="background: rgba(239,68,68,0.12); border: 1px solid var(--accent-red); padding: 8px; border-radius: 6px; color: #fca5a5;">
            Location permission was not granted. You can enter your location manually.
        </div>`;
        locationTypeDesc = 'Manual Entry';
        return;
    }

    if (btnToggle) {
        btnToggle.innerText = '🔴 Stop Live GPS Tracking';
        btnToggle.className = 'btn btn-primary-red';
    }

    citizenGpsWatchId = navigator.geolocation.watchPosition(
        (pos) => {
            const lat = pos.coords.latitude;
            const lon = pos.coords.longitude;
            const acc = pos.coords.accuracy || 10.0;

            selectedCoords = [lat, lon];
            locationTypeDesc = 'Current Device GPS (Live)';

            if (citizenPickerMarker) citizenPickerMarker.setLatLng(selectedCoords);
            if (citizenPickerMap) citizenPickerMap.setView(selectedCoords, 15);

            const coordsEl = document.getElementById('picker-coords-text');
            if (coordsEl) coordsEl.innerText = `[${lat.toFixed(4)}, ${lon.toFixed(4)}]`;

            const inputLoc = document.getElementById('citizen-input-location');
            if (inputLoc) inputLoc.value = `Live GPS Location (${lat.toFixed(4)}, ${lon.toFixed(4)})`;

            if (badgeEl && accVal) {
                badgeEl.style.display = 'inline-flex';
                accVal.innerText = Math.round(acc);
            }

            msgEl.innerHTML = `<span style="color: #34d399;">✅ Live GPS active • Accuracy: ±${Math.round(acc)}m</span>`;

            // Throttle backend sync to once every 4 seconds if citizen is logged in
            const now = Date.now();
            if (citizenToken && (now - lastGpsSyncTime > 4000)) {
                lastGpsSyncTime = now;
                fetch('/api/citizen/location/', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'Authorization': `Bearer ${citizenToken}`
                    },
                    body: JSON.stringify({
                        latitude: lat,
                        longitude: lon,
                        accuracy: acc
                    })
                }).catch(() => {});
            }
        },
        (err) => {
            msgEl.innerHTML = `<div style="background: rgba(239,68,68,0.12); border: 1px solid var(--accent-red); padding: 8px; border-radius: 6px; color: #fca5a5;">
                Location permission was not granted. You can enter your location manually.
            </div>`;
            stopCitizenLiveGps('Permission Denied');
            locationTypeDesc = 'Manual Entry';
            const inputLoc = document.getElementById('citizen-input-location');
            if (inputLoc) inputLoc.focus();
        },
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 2000 }
    );
}

function stopCitizenLiveGps(reason = "") {
    if (citizenGpsWatchId !== null) {
        navigator.geolocation.clearWatch(citizenGpsWatchId);
        citizenGpsWatchId = null;
    }
    const btnToggle = document.getElementById('btn-toggle-gps');
    if (btnToggle) {
        btnToggle.innerText = '📍 Use My Current Location (Live GPS)';
        btnToggle.className = 'btn btn-blue';
    }
    const badgeEl = document.getElementById('gps-accuracy-badge');
    if (badgeEl && reason !== 'Permission Denied') {
        badgeEl.style.display = 'none';
    }
}

function useCitizenCurrentLocation() {
    toggleCitizenLiveGps();
}

function setCitizenPreset(lat, lon, name) {
    stopCitizenLiveGps('Preset selected');
    selectedCoords = [lat, lon];
    locationTypeDesc = name;
    if (citizenPickerMarker) citizenPickerMarker.setLatLng(selectedCoords);
    if (citizenPickerMap) citizenPickerMap.setView(selectedCoords, 14);

    const coordsEl = document.getElementById('picker-coords-text');
    if (coordsEl) coordsEl.innerText = `[${lat.toFixed(4)}, ${lon.toFixed(4)}]`;

    document.getElementById('citizen-input-location').value = name;
}

function selectCitizenIncidentType(type) {
    selectedIncidentType = type;
    document.querySelectorAll('.type-select-card').forEach(c => c.classList.remove('active'));
    const target = document.getElementById(`type-btn-${type.toLowerCase()}`);
    if (target) target.classList.add('active');
}

// ============================================================================
// 3. CITIZEN CONFIRMATION & AUTOMATIC ASSIGNMENT FLOW
// ============================================================================

function openEmergencyConfirmationModal() {
    const loc = document.getElementById('citizen-input-location').value || 'Greater Noida';
    const phone = document.getElementById('citizen-input-phone').value || '+91 98765 43210';
    const typeLabel = selectedIncidentType === 'MEDICAL' ? 'Medical (Ambulance)' : (selectedIncidentType === 'FIRE' ? 'Fire (Fire Engine)' : 'Police (Patrol)');

    document.getElementById('confirm-type').innerText = typeLabel;
    document.getElementById('confirm-location').innerText = loc;
    document.getElementById('confirm-loctype').innerText = locationTypeDesc;
    document.getElementById('confirm-phone').innerText = phone;

    document.getElementById('modal-emergency-confirm').classList.add('active');
}

function closeEmergencyConfirmModal() {
    document.getElementById('modal-emergency-confirm').classList.remove('active');
}

async function executeCitizenDispatch() {
    closeEmergencyConfirmModal();

    const loc = document.getElementById('citizen-input-location').value || 'Greater Noida';
    const phone = document.getElementById('citizen-input-phone').value || '+91 98765 43210';
    const desc = document.getElementById('citizen-input-desc').value;
    const priority = document.getElementById('citizen-input-priority').value || 'HIGH';

    const findModal = document.getElementById('modal-finding-vehicle');
    const findStatus = document.getElementById('finding-status-text');
    findModal.classList.add('active');
    findStatus.innerText = "Finding nearest available vehicle...";

    const headers = { 'Content-Type': 'application/json' };
    if (citizenToken) {
        headers['Authorization'] = `Bearer ${citizenToken}`;
    }

    try {
        const response = await fetch('/api/emergency/request/', {
            method: 'POST',
            headers: headers,
            body: JSON.stringify({
                emergency_type: selectedIncidentType,
                priority: priority,
                latitude: selectedCoords[0],
                longitude: selectedCoords[1],
                location_name: loc,
                description: desc,
                contact_number: phone
            })
        });

        const data = await response.json();

        if (!response.ok) {
            findModal.classList.remove('active');
            showToast(data.error || "Unable to dispatch emergency vehicle. Please contact emergency services at 112.", "error", 6000);
            return;
        }

        currentEmergency = data;
        localStorage.setItem('er_current_emergency', JSON.stringify(data));

        // Visual assignment confirmation
        setTimeout(() => {
            findStatus.innerHTML = `
                <div style="font-size: 36px; margin-bottom: 6px;">✅</div>
                <div style="color: #34d399; font-size: 18px; font-weight: 800;">${data.assigned_vehicle.type} Assigned</div>
                <div style="font-size: 14px; color: #38bdf8; margin: 4px 0;">Unit ID: ${data.assigned_vehicle.id}</div>
                <div style="font-size: 12px; color: var(--text-secondary);">Status: On the Way • ETA: ${data.assigned_vehicle.eta_minutes} min</div>
            `;
        }, 600);

        setTimeout(() => {
            findModal.classList.remove('active');
            switchCitizenView('view-citizen-tracking');
        }, 2000);

    } catch (e) {
        findModal.classList.remove('active');
        showToast("Emergency dispatch communication error: " + e, "error", 6000);
    }
}

// ============================================================================
// 4. CITIZEN DEDICATED TRACKING SCREEN
// ============================================================================

function renderCitizenTrackingScreen() {
    const emptyState = document.getElementById('tracking-empty-state');
    const activeState = document.getElementById('tracking-active-state');

    if (!currentEmergency) {
        emptyState.style.display = 'block';
        activeState.style.display = 'none';
        return;
    }

    emptyState.style.display = 'none';
    activeState.style.display = 'block';

    const v = currentEmergency.assigned_vehicle;
    const r = currentEmergency.selected_route;

    // Unit icon
    const icon = v.type.includes('Fire') ? '🚒' : (v.type.includes('Police') ? '🚓' : '🚑');
    document.getElementById('track-unit-icon').innerText = icon;
    document.getElementById('track-unit-id').innerText = `${v.type} ${v.id}`;
    document.getElementById('track-status-pill').innerText = (currentEmergency.status_code || currentEmergency.status || 'ON THE WAY').toUpperCase();
    document.getElementById('track-eta-val').innerText = `${v.eta_minutes} min`;
    document.getElementById('track-dist-val').innerText = `${r.distance_km} km`;
    document.getElementById('track-dest-address').innerText = currentEmergency.location_name;

    const noteEl = document.getElementById('track-route-note');
    if (noteEl) {
        noteEl.innerText = "Route optimized via OpenStreetMap road graph. Telemetry simulated along road network nodes.";
    }

    initCitizenTrackingMap();
    fetchAndRenderEmergencyNotifications(currentEmergency.emergency_id);
}

async function fetchAndRenderEmergencyNotifications(emergencyId) {
    if (!emergencyId) return;
    const box = document.getElementById('tracking-notifications-box');
    if (!box) return;

    try {
        const resp = await fetch(`/api/emergency/${emergencyId}/notifications/`);
        if (!resp.ok) return;
        const notes = await resp.json();

        if (notes.length === 0) {
            box.innerHTML = `<div style="color: var(--text-muted); font-size: 11px;">No notifications yet. Waiting for dispatch updates...</div>`;
            return;
        }

        box.innerHTML = notes.map(n => `
            <div style="background: rgba(255,255,255,0.04); border-left: 3px solid #38bdf8; padding: 6px 10px; border-radius: 4px;">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <strong style="color: #f8fafc; font-size: 11px;">${n.title}</strong>
                    <span style="color: var(--text-muted); font-size: 10px;">${new Date(n.created_at).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})}</span>
                </div>
                <div style="color: #94a3b8; font-size: 11px; margin-top: 2px;">${n.message}</div>
            </div>
        `).join('');
    } catch (e) {
        console.error("Notifications fetch error", e);
    }
}

async function requestDynamicRouteRecalculation() {
    if (!currentEmergency || !currentEmergency.emergency_id) {
        showToast("No active emergency to recalculate route for.", "warning");
        return;
    }

    const btn = document.getElementById('btn-recalculate-route');
    if (btn) {
        btn.innerText = "⏳ Recalculating...";
        btn.disabled = true;
    }

    try {
        const resp = await fetch(`/api/emergency/${currentEmergency.emergency_id}/recalculate-route/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({})
        });
        const data = await resp.json();

        if (!resp.ok) {
            showToast(data.error || "Route recalculation failed.", "error");
            return;
        }

        if (data.is_rerouted) {
            // Update local state with new corridor
            currentEmergency.selected_route.coordinates = data.selected_route.coordinates;
            currentEmergency.selected_route.distance_km = data.selected_route.distance_km;
            currentEmergency.selected_route.eta_minutes = data.selected_route.eta_minutes;
            currentEmergency.assigned_vehicle.eta_minutes = data.selected_route.eta_minutes;
            localStorage.setItem('er_current_emergency', JSON.stringify(currentEmergency));

            // Update Map Polyline
            if (trackingPolyline && citizenTrackingMap && data.selected_route.coordinates) {
                trackingPolyline.setLatLngs(data.selected_route.coordinates);
                const b = trackingPolyline.getBounds();
                if (b.isValid() && data.selected_route.coordinates.length > 1) {
                    citizenTrackingMap.fitBounds(b, { padding: [40, 40], maxZoom: 16 });
                }
            }

            document.getElementById('track-eta-val').innerText = `${data.selected_route.eta_minutes} min`;
            document.getElementById('track-dist-val').innerText = `${data.selected_route.distance_km} km`;
            showToast(`Faster corridor found! Saved ${data.time_difference_min} min.`, "success");
        } else {
            showToast(`Current corridor remains optimal (ETA: ${data.current_eta_min} min).`, "info");
        }

        fetchAndRenderEmergencyNotifications(currentEmergency.emergency_id);

    } catch (e) {
        showToast("Recalculation error: " + e, "error");
    } finally {
        if (btn) {
            btn.innerText = "🔄 Recalculate Route";
            btn.disabled = false;
        }
    }
}

function initCitizenTrackingMap() {
    const mapEl = document.getElementById('map-citizen-tracking');
    if (!mapEl || !currentEmergency) return;

    const defaultCenter = [28.4615, 77.4945];

    if (!citizenTrackingMap) {
        citizenTrackingMap = L.map('map-citizen-tracking').setView(defaultCenter, 14);
        L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
            attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
            subdomains: 'abcd',
            maxZoom: 19
        }).addTo(citizenTrackingMap);
    }

    // Resolve coordinates safely with robust fallbacks
    let coords = (currentEmergency.selected_route && Array.isArray(currentEmergency.selected_route.coordinates))
        ? currentEmergency.selected_route.coordinates
        : [];

    const v = currentEmergency.assigned_vehicle;
    const destLat = Number(currentEmergency.latitude || (currentEmergency.destination_coords ? currentEmergency.destination_coords[0] : defaultCenter[0]));
    const destLon = Number(currentEmergency.longitude || (currentEmergency.destination_coords ? currentEmergency.destination_coords[1] : defaultCenter[1]));

    let vLat = destLat;
    let vLon = destLon;
    if (v && v.coords && v.coords.length >= 2) {
        vLat = Number(v.coords[0]);
        vLon = Number(v.coords[1]);
    } else if (v && v.latitude && v.longitude) {
        vLat = Number(v.latitude);
        vLon = Number(v.longitude);
    }

    if (!coords || coords.length === 0) {
        coords = [[vLat, vLon], [destLat, destLon]];
    } else if (coords.length === 1) {
        coords = [coords[0], [destLat, destLon]];
    }

    if (trackingPolyline) citizenTrackingMap.removeLayer(trackingPolyline);
    trackingPolyline = L.polyline(coords, {
        color: '#10b981',
        weight: 6,
        opacity: 0.95
    }).addTo(citizenTrackingMap);

    const vehicleIcon = (v && v.type && v.type.includes('Fire')) ? '🚒' : ((v && v.type && v.type.includes('Police')) ? '🚓' : '🚑');

    if (trackingVehicleMarker) citizenTrackingMap.removeLayer(trackingVehicleMarker);
    trackingVehicleMarker = L.circleMarker(coords[0], {
        radius: 11,
        fillColor: '#38bdf8',
        color: '#ffffff',
        weight: 3,
        fillOpacity: 1
    }).addTo(citizenTrackingMap).bindPopup(`${vehicleIcon} <b>${v ? (v.id || v.type) : 'Emergency Unit'}</b><br>Status: Dispatched`).openPopup();

    if (trackingDestMarker) citizenTrackingMap.removeLayer(trackingDestMarker);
    trackingDestMarker = L.circleMarker(coords[coords.length - 1], {
        radius: 10,
        fillColor: '#ef4444',
        color: '#ffffff',
        weight: 3,
        fillOpacity: 1
    }).addTo(citizenTrackingMap).bindPopup(`📍 <b>Emergency Location</b><br>${currentEmergency.location_name || ''}`);

    setTimeout(() => {
        if (!citizenTrackingMap) return;
        citizenTrackingMap.invalidateSize();
        try {
            const bounds = trackingPolyline.getBounds();
            if (bounds.isValid() && coords.length > 1 && (coords[0][0] !== coords[coords.length - 1][0] || coords[0][1] !== coords[coords.length - 1][1])) {
                citizenTrackingMap.fitBounds(bounds, { padding: [50, 50], maxZoom: 16 });
            } else {
                citizenTrackingMap.setView(coords[0], 15);
            }
        } catch (e) {
            citizenTrackingMap.setView(coords[0] || defaultCenter, 14);
        }
    }, 150);

    // Start tracking telemetry loop
    if (trackingInterval) clearInterval(trackingInterval);
    trackingInterval = setInterval(stepCitizenTracking, 2000);
}

let trackingStepCounter = 0;
let trackingConsecutiveErrors = 0;

async function stepCitizenTracking() {
    if (!currentEmergency || !currentEmergency.emergency_id) return;

    try {
        const response = await fetch(`/api/emergency/${currentEmergency.emergency_id}/step/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ step_size: 2 })
        });

        if (!response.ok) {
            trackingConsecutiveErrors++;
            if (trackingConsecutiveErrors >= 10) {
                clearInterval(trackingInterval);
                console.warn("Tracking paused due to consecutive connection failures.");
            }
            return;
        }

        trackingConsecutiveErrors = 0;
        const d = await response.json();

        if (d.current_position && trackingVehicleMarker) {
            trackingVehicleMarker.setLatLng(d.current_position);
        }
        if (d.remaining_distance_km !== undefined) {
            const distEl = document.getElementById('track-dist-val');
            if (distEl) distEl.innerText = `${d.remaining_distance_km} km`;
        }
        if (d.remaining_eta_min !== undefined) {
            const etaEl = document.getElementById('track-eta-val');
            if (etaEl) etaEl.innerText = `${d.remaining_eta_min} min`;
        }
        if (d.status) {
            const pillEl = document.getElementById('track-status-pill');
            if (pillEl) pillEl.innerText = d.status.toUpperCase();
        }

        // Periodically refresh notifications
        trackingStepCounter++;
        if (trackingStepCounter % 3 === 0) {
            fetchAndRenderEmergencyNotifications(currentEmergency.emergency_id);
        }

        if (d.status_code === 'COMPLETED' || d.status_code === 'ARRIVED') {
            clearInterval(trackingInterval);
            const pillEl = document.getElementById('track-status-pill');
            if (pillEl) {
                pillEl.className = 'badge badge-green';
                pillEl.innerText = 'ARRIVED ON SCENE';
            }
            const etaEl = document.getElementById('track-eta-val');
            if (etaEl) etaEl.innerText = '0 min';
            const distEl = document.getElementById('track-dist-val');
            if (distEl) distEl.innerText = '0.0 km';
            fetchAndRenderEmergencyNotifications(currentEmergency.emergency_id);
        }
    } catch (e) {
        trackingConsecutiveErrors++;
        console.warn("Tracking telemetry temporary sync error", e);
    }
}

// ============================================================================
// 5. CITIZEN PROFILE & AUTHENTICATION
// ============================================================================

function openCitizenAuthModal(mode) {
    switchCitizenAuthTab(mode || 'LOGIN');
    document.getElementById('modal-citizen-auth').classList.add('active');
}

function closeCitizenAuthModal() {
    document.getElementById('modal-citizen-auth').classList.remove('active');
}

function switchCitizenAuthTab(tab) {
    const fLog = document.getElementById('cit-form-login');
    const fReg = document.getElementById('cit-form-reg');
    const btnLog = document.getElementById('tab-cit-login');
    const btnReg = document.getElementById('tab-cit-reg');

    if (tab === 'LOGIN') {
        fLog.style.display = 'block';
        fReg.style.display = 'none';
        btnLog.className = 'btn btn-blue';
        btnReg.className = 'btn btn-outline';
    } else {
        fLog.style.display = 'none';
        fReg.style.display = 'block';
        btnLog.className = 'btn btn-outline';
        btnReg.className = 'btn btn-blue';
    }
}

async function submitCitizenLogin() {
    const email = document.getElementById('cit-login-email').value.trim();
    const pwd = document.getElementById('cit-login-pwd').value.trim();
    const errEl = document.getElementById('cit-login-err');
    errEl.style.display = 'none';

    if (!email || !pwd) {
        errEl.style.display = 'block';
        errEl.innerText = "Please enter email and password.";
        return;
    }

    try {
        const resp = await fetch('/api/auth/login-citizen/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: email, password: pwd })
        });
        const data = await resp.json();

        if (!resp.ok) {
            errEl.style.display = 'block';
            errEl.innerText = data.error || "Login failed.";
            return;
        }

        citizenToken = data.token;
        citizenUser = data.user;
        localStorage.setItem('er_citizen_token', citizenToken);
        localStorage.setItem('er_citizen_user', JSON.stringify(citizenUser));

        closeCitizenAuthModal();
        loadCitizenProfile();
        showToast(`Welcome back, ${citizenUser.full_name}!`, "success");
    } catch (e) {
        errEl.style.display = 'block';
        errEl.innerText = "Connection error: " + e;
    }
}

async function submitCitizenRegister() {
    const name = document.getElementById('cit-reg-name').value.trim();
    const email = document.getElementById('cit-reg-email').value.trim();
    const phone = document.getElementById('cit-reg-phone').value.trim();
    const pwd = document.getElementById('cit-reg-pwd').value.trim();
    const errEl = document.getElementById('cit-reg-err');
    errEl.style.display = 'none';

    if (!name || !email || !phone || !pwd) {
        errEl.style.display = 'block';
        errEl.innerText = "Please fill all required fields.";
        return;
    }

    try {
        const resp = await fetch('/api/auth/register-citizen/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ full_name: name, email: email, phone: phone, password: pwd })
        });
        const data = await resp.json();

        if (!resp.ok) {
            errEl.style.display = 'block';
            errEl.innerText = data.error || "Registration failed.";
            return;
        }

        citizenToken = data.token;
        citizenUser = data.user;
        localStorage.setItem('er_citizen_token', citizenToken);
        localStorage.setItem('er_citizen_user', JSON.stringify(citizenUser));

        closeCitizenAuthModal();
        loadCitizenProfile();
        showToast(`Registration successful! Welcome, ${citizenUser.full_name}.`, "success");
    } catch (e) {
        errEl.style.display = 'block';
        errEl.innerText = "Connection error: " + e;
    }
}

function logoutCitizen() {
    citizenToken = null;
    citizenUser = null;
    localStorage.removeItem('er_citizen_token');
    localStorage.removeItem('er_citizen_user');
    loadCitizenProfile();
    showToast("You have logged out from your citizen account.", "info");
}

async function loadCitizenProfile() {
    const actContainer = document.getElementById('citizen-auth-actions');
    const nameInput = document.getElementById('citizen-prof-name');
    const emailInput = document.getElementById('citizen-prof-email');
    const phoneInput = document.getElementById('citizen-prof-phone');
    const histSection = document.getElementById('citizen-history-section');
    const histTbody = document.getElementById('citizen-history-tbody');

    if (!citizenToken) {
        // Guest mode
        nameInput.value = "Citizen Guest";
        emailInput.value = "guest@gnoida.citizen.in";
        phoneInput.value = "+91 98765 43210";
        actContainer.innerHTML = `
            <button class="btn btn-blue" style="padding: 4px 10px; font-size: 11px;" onclick="openCitizenAuthModal('LOGIN')">Login</button>
            <button class="btn btn-outline" style="padding: 4px 10px; font-size: 11px;" onclick="openCitizenAuthModal('REGISTER')">Register</button>
        `;
        histSection.style.display = 'none';
        return;
    }

    actContainer.innerHTML = `
        <button class="btn btn-outline" style="padding: 4px 10px; font-size: 11px;" onclick="logoutCitizen()">Logout</button>
    `;

    try {
        const resp = await fetch('/api/citizen/profile/', {
            headers: { 'Authorization': `Bearer ${citizenToken}` }
        });

        if (!resp.ok) {
            logoutCitizen();
            return;
        }

        const data = await resp.json();
        const cit = data.citizen;
        nameInput.value = cit.full_name;
        emailInput.value = cit.email;
        phoneInput.value = cit.phone || '+91 98765 43210';

        // Auto-fill phone on emergency form
        const callInput = document.getElementById('citizen-input-phone');
        if (callInput && cit.phone) callInput.value = cit.phone;

        if (data.recent_emergencies && data.recent_emergencies.length > 0) {
            histSection.style.display = 'block';
            histTbody.innerHTML = data.recent_emergencies.map(r => `
                <tr>
                    <td>#${r.id}</td>
                    <td><strong>${r.incident_type}</strong></td>
                    <td>${r.location_name}</td>
                    <td><span class="badge ${r.status === 'Completed' ? 'badge-green' : 'badge-blue'}">${r.status}</span></td>
                    <td>${r.eta_minutes} min</td>
                </tr>
            `).join('');
        } else {
            histSection.style.display = 'none';
        }
    } catch (e) {
        console.error("Error loading citizen profile", e);
    }
}

// ============================================================================
// 6. ORGANIZATION PORTAL (HOSPITAL / FIRE / POLICE)
// ============================================================================

function switchOrgSubTab(tab) {
    const boxLogin = document.getElementById('org-box-login');
    const boxReg = document.getElementById('org-box-reg');
    const btnLog = document.getElementById('btn-org-sub-login');
    const btnReg = document.getElementById('btn-org-sub-reg');

    if (tab === 'LOGIN') {
        boxLogin.style.display = 'block';
        boxReg.style.display = 'none';
        btnLog.className = 'btn btn-blue';
        btnReg.className = 'btn btn-outline';
    } else {
        boxLogin.style.display = 'none';
        boxReg.style.display = 'block';
        btnLog.className = 'btn btn-outline';
        btnReg.className = 'btn btn-blue';
    }
}

function fillOrgSample(type) {
    if (type === 'HOSPITAL') {
        document.getElementById('org-email-input').value = 'sharda.hospital@gnoida.gov.in';
        document.getElementById('org-pwd-input').value = 'password123';
    } else if (type === 'FIRE') {
        document.getElementById('org-email-input').value = 'fire.surajpur@up.gov.in';
        document.getElementById('org-pwd-input').value = 'password123';
    } else if (type === 'POLICE') {
        document.getElementById('org-email-input').value = 'sho.knowledgepark@uppolice.gov.in';
        document.getElementById('org-pwd-input').value = 'password123';
    }
}

async function submitOrgLogin() {
    const email = document.getElementById('org-email-input').value.trim();
    const pwd = document.getElementById('org-pwd-input').value.trim();
    const errEl = document.getElementById('org-login-err');
    errEl.style.display = 'none';

    try {
        const response = await fetch('/api/auth/login-org/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: email, password: pwd })
        });
        const data = await response.json();

        if (!response.ok) {
            errEl.style.display = 'block';
            errEl.innerText = data.error || "Login failed.";
            return;
        }

        orgToken = data.token;
        currentOrgId = data.organization_id;
        orgData = data;
        localStorage.setItem('er_org_token', orgToken);
        localStorage.setItem('er_org_data', JSON.stringify(orgData));

        document.getElementById('org-auth-wrapper').style.display = 'none';
        document.getElementById('org-box-dashboard').style.display = 'block';
        loadOrgDashboard(currentOrgId);
    } catch (e) {
        errEl.style.display = 'block';
        errEl.innerText = "Connection error: " + e;
    }
}

async function submitOrgRegistration() {
    const name = document.getElementById('reg-name').value.trim();
    const type = document.getElementById('reg-type').value;
    const email = document.getElementById('reg-email').value.trim();
    const phone = document.getElementById('reg-phone').value.trim();
    const addr = document.getElementById('reg-address').value.trim();
    const lic = document.getElementById('reg-lic').value.trim();
    const officer = document.getElementById('reg-officer').value.trim();
    const pwd = document.getElementById('reg-pwd').value.trim();
    const feed = document.getElementById('org-reg-feedback');

    if (!name || !email || !lic || !pwd) {
        showToast("Please fill all required organization registration fields.", "warning");
        return;
    }

    try {
        const response = await fetch('/api/auth/register-org/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name: name,
                org_type: type,
                email: email,
                phone: phone,
                address: addr,
                registration_number: lic,
                contact_person: officer,
                password: pwd
            })
        });
        const res = await response.json();
        if (response.ok) {
            feed.innerHTML = `<div style="color: #34d399; background: rgba(16,185,129,0.1); padding: 12px; border-radius: 6px; border: 1px solid #10b981;">
                ✅ <strong>Registration Submitted!</strong><br>Status: <strong>PENDING APPROVAL</strong>.<br>
                Under administrative verification. You cannot log in until approved.
            </div>`;
            showToast("Registration submitted! Pending admin review.", "success");
        } else {
            feed.innerHTML = `<div style="color: #f87171;">⚠️ ${res.error || "Registration error."}</div>`;
            showToast(res.error || "Registration failed.", "error");
        }
    } catch (e) {
        feed.innerHTML = `<div style="color: #f87171;">Error: ${e}</div>`;
        showToast("Connection error: " + e, "error");
    }
}

async function loadOrgDashboard(orgId) {
    if (!orgToken) {
        logoutOrg();
        return;
    }

    try {
        const response = await fetch(`/api/org/${orgId}/dashboard/`, {
            headers: { 'Authorization': `Bearer ${orgToken}` }
        });

        if (!response.ok) {
            if (response.status === 401 || response.status === 403) {
                showToast("Session expired or access unauthorized. Please login again.", "warning");
                logoutOrg();
            }
            return;
        }

        const data = await response.json();
        const org = data.organization;

        document.getElementById('org-view-name').innerText = org.name;
        document.getElementById('org-view-badge').innerText = org.verification_status;
        document.getElementById('org-view-sub').innerText = `${org.address} • Reg: ${org.registration_number} • Incharge: ${org.contact_person} (${org.phone})`;

        // KPI Counts
        const fleet = data.fleet || [];
        const totalCount = fleet.length;
        const availCount = fleet.filter(v => v.status === 'AVAILABLE').length;
        const busyCount = fleet.filter(v => v.status === 'BUSY').length;
        const offCount = fleet.filter(v => v.status === 'OFFLINE').length;

        document.getElementById('org-kpi-total').innerText = totalCount;
        document.getElementById('org-kpi-avail').innerText = availCount;
        document.getElementById('org-kpi-busy').innerText = busyCount;
        document.getElementById('org-kpi-off').innerText = offCount;

        // Capacity Section (Hospitals)
        const bedRow = document.getElementById('org-hospital-beds-row');
        if (data.capacity) {
            bedRow.style.display = 'block';
            const inEmg = document.getElementById('input-hosp-bed-count');
            const inIcu = document.getElementById('input-hosp-icu-count');
            if (inEmg) inEmg.value = data.capacity.emergency_beds;
            if (inIcu) inIcu.value = data.capacity.icu_beds;
            const trauma = document.getElementById('hosp-trauma-status');
            if (trauma) trauma.innerText = data.capacity.has_trauma_center ? "Trauma Center Active" : "Standard Emergency Unit";
        } else {
            bedRow.style.display = 'none';
        }

        // Fleet table
        const tbody = document.getElementById('org-fleet-table-body');
        if (fleet.length === 0) {
            tbody.innerHTML = `<tr><td colspan="7" style="text-align: center; color: var(--text-muted); padding: 14px;">No vehicles currently registered in your fleet.</td></tr>`;
        } else {
            tbody.innerHTML = fleet.map(v => `
                <tr>
                    <td><strong style="color: #38bdf8;">${v.vehicle_id}</strong></td>
                    <td>${v.type}</td>
                    <td>${v.plate_number || 'UP 16 --'}</td>
                    <td>${v.driver_name} <br><small style="color: var(--text-muted);">${v.driver_phone}</small></td>
                    <td><span class="badge ${v.status === 'AVAILABLE' ? 'badge-green' : (v.status === 'BUSY' ? 'badge-blue' : 'badge-muted')}">${v.status}</span></td>
                    <td>${v.current_speed_kmh} km/h</td>
                    <td>
                        <select class="form-control" style="width: 105px; padding: 4px; font-size: 11px;" onchange="updateOrgVehicleStatus(${v.id}, this.value)">
                            <option value="AVAILABLE" ${v.status === 'AVAILABLE' ? 'selected' : ''}>Available</option>
                            <option value="BUSY" ${v.status === 'BUSY' ? 'selected' : ''}>Busy</option>
                            <option value="OFFLINE" ${v.status === 'OFFLINE' ? 'selected' : ''}>Offline</option>
                        </select>
                    </td>
                </tr>
            `).join('');
        }

        // Dispatches table
        const dtbody = document.getElementById('org-dispatches-table-body');
        if (!data.active_emergencies || data.active_emergencies.length === 0) {
            dtbody.innerHTML = `<tr><td colspan="6" style="text-align: center; color: var(--text-muted); padding: 16px;">No active emergency dispatches currently assigned to your fleet.</td></tr>`;
        } else {
            dtbody.innerHTML = data.active_emergencies.map(emg => `
                <tr>
                    <td>#${emg.id}</td>
                    <td><strong style="color: #f87171;">${emg.incident_type}</strong></td>
                    <td>${emg.location_name}</td>
                    <td><strong style="color: #38bdf8;">${emg.vehicle_id}</strong></td>
                    <td>${emg.eta_minutes} min</td>
                    <td><span class="badge badge-blue">${emg.status}</span></td>
                </tr>
            `).join('');
        }
    } catch (e) {
        console.error("Org dashboard load error", e);
    }
}

function logoutOrg() {
    orgToken = null;
    orgData = null;
    currentOrgId = null;
    localStorage.removeItem('er_org_token');
    localStorage.removeItem('er_org_data');
    document.getElementById('org-box-dashboard').style.display = 'none';
    document.getElementById('org-auth-wrapper').style.display = 'block';
    switchOrgSubTab('LOGIN');
}

function openAddVehicleModal() {
    document.getElementById('modal-add-vehicle').classList.add('active');
}

function closeAddVehicleModal() {
    document.getElementById('modal-add-vehicle').classList.remove('active');
}

async function submitAddVehicle() {
    if (!currentOrgId || !orgToken) return;
    const name = document.getElementById('add-v-driver').value.trim();
    const phone = document.getElementById('add-v-phone').value.trim();
    const plate = document.getElementById('add-v-plate').value.trim();

    if (!name || !phone) {
        showToast("Please enter driver name and phone.", "warning");
        return;
    }

    try {
        const response = await fetch(`/api/org/${currentOrgId}/add-vehicle/`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${orgToken}`
            },
            body: JSON.stringify({ driver_name: name, driver_phone: phone, plate_number: plate })
        });
        const res = await response.json();
        if (response.ok) {
            showToast(`✅ ${res.message}`, "success");
            closeAddVehicleModal();
            document.getElementById('add-v-driver').value = '';
            document.getElementById('add-v-phone').value = '';
            document.getElementById('add-v-plate').value = '';
            loadOrgDashboard(currentOrgId);
        } else {
            showToast(res.error || "Failed to add vehicle.", "error");
        }
    } catch (e) {
        showToast("Error adding vehicle: " + e, "error");
    }
}

async function updateOrgVehicleStatus(vId, newStatus) {
    if (!orgToken) return;
    try {
        await fetch(`/api/org/vehicle/${vId}/status/`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${orgToken}`
            },
            body: JSON.stringify({ status: newStatus })
        });
        showToast(`Vehicle status updated to ${newStatus}.`, "info");
        loadOrgDashboard(currentOrgId);
    } catch (e) {
        showToast("Status update error: " + e, "error");
    }
}

async function saveHospitalCapacity() {
    if (!currentOrgId || !orgToken) return;
    const emgInput = document.getElementById('input-hosp-bed-count');
    const icuInput = document.getElementById('input-hosp-icu-count');
    const emgBeds = emgInput ? parseInt(emgInput.value) || 0 : 0;
    const icuBeds = icuInput ? parseInt(icuInput.value) || 0 : 0;

    try {
        const resp = await fetch(`/api/org/${currentOrgId}/update-capacity/`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${orgToken}`
            },
            body: JSON.stringify({ emergency_beds: emgBeds, icu_beds: icuBeds })
        });
        const res = await resp.json();
        if (resp.ok) {
            showToast(`✅ ${res.message}`, "success");
        } else {
            showToast(res.error || "Failed to update hospital capacity.", "error");
        }
    } catch (e) {
        showToast("Capacity update error: " + e, "error");
    }
}

// ============================================================================
// 7. ADMIN VERIFICATION PANEL & GOVERNANCE
// ============================================================================

async function submitAdminLogin() {
    const email = document.getElementById('admin-login-email').value.trim();
    const pwd = document.getElementById('admin-login-pwd').value.trim();
    const errEl = document.getElementById('admin-login-err');
    errEl.style.display = 'none';

    try {
        const response = await fetch('/api/auth/login-admin/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: email, password: pwd })
        });
        const data = await response.json();

        if (!response.ok) {
            errEl.style.display = 'block';
            errEl.innerText = data.error || "Admin authentication failed.";
            return;
        }

        adminToken = data.token;
        localStorage.setItem('er_admin_token', adminToken);

        document.getElementById('admin-login-box').style.display = 'none';
        document.getElementById('admin-dashboard-view').style.display = 'block';
        showToast("Admin session authenticated.", "success");
        loadAdminData();
    } catch (e) {
        errEl.style.display = 'block';
        errEl.innerText = "Connection error: " + e;
    }
}

function logoutAdmin() {
    adminToken = null;
    localStorage.removeItem('er_admin_token');
    document.getElementById('admin-dashboard-view').style.display = 'none';
    document.getElementById('admin-login-box').style.display = 'block';
    showToast("Admin logged out.", "info");
}

async function loadAdminData() {
    if (!adminToken) {
        logoutAdmin();
        return;
    }

    const headers = { 'Authorization': `Bearer ${adminToken}` };

    try {
        // 1. Pending organizations
        const pResp = await fetch('/api/admin/organizations/?status=PENDING', { headers });
        if (pResp.status === 401 || pResp.status === 403) {
            logoutAdmin();
            return;
        }
        const pOrgs = await pResp.json();
        const pBody = document.getElementById('admin-pending-table-body');
        document.getElementById('admin-kpi-pending').innerText = pOrgs.length;

        if (pBody) {
            if (pOrgs.length === 0) {
                pBody.innerHTML = `<tr><td colspan="6" style="text-align: center; color: var(--text-muted); padding: 14px;">No pending organization applications.</td></tr>`;
            } else {
                pBody.innerHTML = pOrgs.map(o => `
                    <tr>
                        <td><strong>${o.name}</strong><br><small style="color: var(--text-muted);">${o.address}</small></td>
                        <td><span class="badge badge-blue">${o.org_type_display}</span></td>
                        <td><code>${o.registration_number}</code></td>
                        <td>${o.contact_person}</td>
                        <td>${o.phone}</td>
                        <td>
                            <div style="display: flex; gap: 6px;">
                                <button class="btn btn-green" style="padding: 4px 8px; font-size: 11px;" onclick="adminVerifyOrg(${o.id}, 'APPROVE')">Approve</button>
                                <button class="btn btn-primary-red" style="padding: 4px 8px; font-size: 11px;" onclick="adminRejectOrg(${o.id})">Reject</button>
                            </div>
                        </td>
                    </tr>
                `).join('');
            }
        }

        // 2. Approved organizations
        const aResp = await fetch('/api/admin/organizations/?status=APPROVED', { headers });
        const aOrgs = await aResp.json();
        const aBody = document.getElementById('admin-approved-table-body');
        document.getElementById('admin-kpi-approved').innerText = aOrgs.length;

        if (aBody) {
            aBody.innerHTML = aOrgs.map(o => `
                <tr>
                    <td><strong>${o.name}</strong></td>
                    <td>${o.org_type_display}</td>
                    <td><code>${o.registration_number}</code></td>
                    <td><strong style="color: #38bdf8;">${o.vehicle_count} units</strong></td>
                    <td><span class="badge badge-approved">APPROVED</span></td>
                    <td>
                        <button class="btn btn-outline" style="padding: 4px 8px; font-size: 11px;" onclick="adminVerifyOrg(${o.id}, 'SUSPEND')">Suspend</button>
                    </td>
                </tr>
            `).join('');
        }

        // 3. AI/ML Travel-Time Model Metrics
        const mResp = await fetch('/api/traffic/model-metrics/', { headers });
        if (mResp.ok) {
            const m = await mResp.json();
            const kpiMl = document.getElementById('admin-kpi-ml');
            if (kpiMl && m.r2_score !== undefined) {
                kpiMl.innerText = `${(m.r2_score * 100).toFixed(1)}%`;
            }
            const maeEl = document.getElementById('ml-metric-mae');
            if (maeEl && m.mae_seconds !== undefined) maeEl.innerText = `${m.mae_seconds.toFixed(2)} sec`;
            const rmseEl = document.getElementById('ml-metric-rmse');
            if (rmseEl && m.rmse_seconds !== undefined) rmseEl.innerText = `${m.rmse_seconds.toFixed(2)} sec`;
            const r2El = document.getElementById('ml-metric-r2');
            if (r2El && m.r2_score !== undefined) r2El.innerText = `${m.r2_score.toFixed(4)}`;
            const nameEl = document.getElementById('ml-metric-name');
            if (nameEl && m.model_name) nameEl.innerText = m.model_name;
            const noteEl = document.getElementById('ml-metric-note');
            if (noteEl && m.note) noteEl.innerText = `${m.dataset}. ${m.note}`;
        }

    } catch (e) {
        console.error("Admin data load error", e);
    }
}

async function adminVerifyOrg(orgId, action, reason = "") {
    if (!adminToken) return;
    try {
        const resp = await fetch('/api/admin/verify-org/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${adminToken}`
            },
            body: JSON.stringify({ organization_id: orgId, action: action, reason: reason })
        });
        const res = await resp.json();
        showToast(res.message, "success");
        loadAdminData();
    } catch (e) {
        showToast("Verification error: " + e, "error");
    }
}

function adminRejectOrg(orgId) {
    const hiddenId = document.getElementById('reject-org-id');
    const reasonInput = document.getElementById('reject-org-reason');
    const modal = document.getElementById('modal-admin-reject');
    if (hiddenId) hiddenId.value = orgId;
    if (reasonInput) reasonInput.value = "Documentation does not meet official emergency verification criteria.";
    if (modal) modal.classList.add('active');
}

function closeAdminRejectModal() {
    const modal = document.getElementById('modal-admin-reject');
    if (modal) modal.classList.remove('active');
}

function confirmAdminRejectOrg() {
    const hiddenId = document.getElementById('reject-org-id');
    const reasonInput = document.getElementById('reject-org-reason');
    const orgId = hiddenId ? hiddenId.value : null;
    const reason = (reasonInput && reasonInput.value.trim()) ? reasonInput.value.trim() : "Documentation does not meet official emergency verification criteria.";
    closeAdminRejectModal();
    if (orgId) {
        adminVerifyOrg(orgId, 'REJECT', reason);
    }
}

async function resetOrgFleetAvailable() {
    if (!currentOrgId || !orgToken) return;
    try {
        const resp = await fetch(`/api/org/${currentOrgId}/reset-fleet/`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${orgToken}`
            }
        });
        const data = await resp.json();
        showToast(data.message || 'Fleet reset to available.', "success");
        loadOrgDashboard(currentOrgId);
    } catch (e) {
        showToast('Error resetting fleet: ' + e, "error");
    }
}

async function adminResetAllFleet() {
    if (!adminToken) return;
    try {
        const resp = await fetch('/api/admin/reset-fleet/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${adminToken}`
            }
        });
        const data = await resp.json();
        showToast(data.message || 'All fleet vehicles reset to available.', "success");
        loadAdminData();
    } catch (e) {
        showToast('Error resetting fleet: ' + e, "error");
    }
}
