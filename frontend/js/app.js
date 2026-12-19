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
let operatorToken = localStorage.getItem('er_operator_token') || adminToken;
let driverToken = localStorage.getItem('er_driver_token') || null;
let driverVehicleId = localStorage.getItem('er_driver_vid') || null;

// Leaflet Maps
let citizenPickerMap = null;
let citizenPickerMarker = null;
let citizenTrackingMap = null;
let trackingVehicleMarker = null;
let trackingPolyline = null;
let trackingDestMarker = null;
let trackingHospitalPolyline = null;
let trackingHospitalMarker = null;

let driverDispatchMap = null;
let driverLeg1Polyline = null;
let driverLeg2Polyline = null;
let driverVehicleMarker = null;
let driverIncidentMarker = null;
let driverHospitalMarker = null;

let operatorLiveMap = null;
let operatorLiveLayerGroup = null;
let operatorLiveMapFitted = false;
let operatorLivePollInterval = null;

let driverGpsWatchId = null;
let lastDriverGpsSyncTime = 0;

// Citizen Emergency Draft State
let selectedCoords = [28.4615, 77.4945]; // Map viewport initial center
let citizenLocationSelected = false;
let selectedIncidentType = 'MEDICAL';
let locationTypeDesc = 'Manual Entry';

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
// GLOBAL APPLICATION-WIDE THEME SYSTEM
// ============================================================================

function initGlobalTheme() {
    const savedTheme = localStorage.getItem('er_theme') || 'dark';
    applyGlobalTheme(savedTheme, false);
}

function setTheme(theme) {
    if (theme !== 'light' && theme !== 'dark') theme = 'dark';
    localStorage.setItem('er_theme', theme);
    applyGlobalTheme(theme, true);
}

function toggleTheme() {
    const currentTheme = document.documentElement.getAttribute('data-theme') || 'dark';
    setTheme(currentTheme === 'dark' ? 'light' : 'dark');
}

function applyGlobalTheme(theme, notify = false) {
    document.documentElement.setAttribute('data-theme', theme);
    if (document.body) {
        document.body.setAttribute('data-theme', theme);
    }

    const btnDark = document.getElementById('btn-theme-dark');
    const btnLight = document.getElementById('btn-theme-light');
    if (btnDark && btnLight) {
        if (theme === 'light') {
            btnLight.classList.add('active');
            btnDark.classList.remove('active');
        } else {
            btnDark.classList.add('active');
            btnLight.classList.remove('active');
        }
    }

    if (notify && typeof showToast === 'function') {
        showToast(`Theme switched to ${theme === 'light' ? '☀️ Light' : '🌙 Dark'} Mode`, 'info', 2000);
    }
}

// ============================================================================
// INITIALIZATION
// ============================================================================

document.addEventListener('DOMContentLoaded', () => {
    initGlobalTheme();
    initAllIndianMobileInputs();
    switchPortal('CITIZEN');
    initCitizenLocationPickerMap();
});

// ============================================================================
// STRICT INDIAN MOBILE NUMBER VALIDATION (+91 + 10 DIGITS, libphonenumber-js)
// ============================================================================

const INDIAN_MOBILE_REGEX = /^[6-9][0-9]{9}$/;
const _indianPhoneBindings = {};

function validateIndianMobileDigits(rawInput) {
    const digits = String(rawInput || '').replace(/\D/g, '');
    if (!digits) {
        return {
            valid: false,
            digits: '',
            normalized: null,
            error: 'Mobile number is required (10 digits starting with 6, 7, 8, or 9).'
        };
    }
    if (!/^[6-9]/.test(digits)) {
        return {
            valid: false,
            digits: digits,
            normalized: null,
            error: 'Indian mobile numbers must start with 6, 7, 8, or 9.'
        };
    }
    if (digits.length !== 10) {
        return {
            valid: false,
            digits: digits,
            normalized: null,
            error: `Enter exactly 10 digits after +91 (${digits.length}/10).`
        };
    }
    if (!INDIAN_MOBILE_REGEX.test(digits)) {
        return {
            valid: false,
            digits: digits,
            normalized: null,
            error: 'Invalid Indian mobile number format.'
        };
    }

    const e164 = `+91${digits}`;
    if (window.libphonenumber && typeof window.libphonenumber.parsePhoneNumberFromString === 'function') {
        try {
            const parsed = window.libphonenumber.parsePhoneNumberFromString(e164, 'IN');
            if (!parsed || !parsed.isValid() || parsed.country !== 'IN') {
                return {
                    valid: false,
                    digits: digits,
                    normalized: null,
                    error: 'Number could not be validated for India (+91).'
                };
            }
            return { valid: true, digits: digits, normalized: parsed.number, error: '' };
        } catch (err) {
            return {
                valid: false,
                digits: digits,
                normalized: null,
                error: 'Invalid Indian mobile number.'
            };
        }
    }

    return { valid: true, digits: digits, normalized: e164, error: '' };
}

function updateIndianMobileFieldState(inputId, showEmptyError = false) {
    const cfg = _indianPhoneBindings[inputId];
    if (!cfg) return { valid: false, normalized: null };
    const input = document.getElementById(inputId);
    const wrap = document.getElementById(cfg.wrapId);
    const errEl = document.getElementById(cfg.errId);
    const btn = cfg.submitBtnId ? document.getElementById(cfg.submitBtnId) : null;
    if (!input) return { valid: false, normalized: null };

    // Clean numeric-only max 10 digits in-place
    const cleanDigits = String(input.value || '').replace(/\D/g, '').slice(0, 10);
    if (input.value !== cleanDigits) {
        input.value = cleanDigits;
    }

    const res = validateIndianMobileDigits(cleanDigits);
    const shouldShowError = !res.valid && (cleanDigits.length > 0 || showEmptyError || input.dataset.touched === '1');

    if (wrap) {
        wrap.classList.toggle('is-valid', res.valid);
        wrap.classList.toggle('is-invalid', shouldShowError);
    }
    if (errEl) {
        if (shouldShowError) {
            errEl.style.display = 'block';
            errEl.innerText = res.error;
        } else {
            errEl.style.display = 'none';
            errEl.innerText = '';
        }
    }
    if (btn) {
        if (inputId === 'citizen-input-phone' && typeof updateEmergencySubmitState === 'function') {
            updateEmergencySubmitState();
        } else {
            btn.disabled = !res.valid;
        }
    }
    return res;
}

function bindIndianMobileInput(inputId, wrapId, errId, submitBtnId) {
    const input = document.getElementById(inputId);
    if (!input) return;

    _indianPhoneBindings[inputId] = { wrapId, errId, submitBtnId };

    input.addEventListener('paste', (e) => {
        const pasted = (e.clipboardData || window.clipboardData)?.getData('text') || '';
        const trimmed = pasted.trim();
        let cleaned = trimmed.replace(/\D/g, '');
        if (trimmed.startsWith('+91') && cleaned.length >= 12) {
            cleaned = cleaned.slice(2);
        }
        e.preventDefault();
        input.value = cleaned.slice(0, 10);
        input.dataset.touched = '1';
        updateIndianMobileFieldState(inputId, true);
    });

    input.addEventListener('input', () => {
        input.dataset.touched = '1';
        updateIndianMobileFieldState(inputId, true);
    });

    input.addEventListener('blur', () => {
        input.dataset.touched = '1';
        updateIndianMobileFieldState(inputId, true);
    });

    updateIndianMobileFieldState(inputId, false);
}

function setIndianPhoneInput(inputId, phoneValue) {
    const input = document.getElementById(inputId);
    if (!input) return;
    let digits = String(phoneValue || '').replace(/\D/g, '');
    if (digits.length >= 12 && digits.startsWith('91')) {
        digits = digits.slice(2);
    }
    input.value = digits.slice(0, 10);
    input.dataset.touched = '0';
    updateIndianMobileFieldState(inputId, false);
}

function getNormalizedIndianPhone(inputId) {
    const res = updateIndianMobileFieldState(inputId, true);
    return res.valid ? res.normalized : null;
}

function initAllIndianMobileInputs() {
    bindIndianMobileInput('citizen-input-phone', 'wrap-citizen-input-phone', 'err-citizen-input-phone', 'btn-citizen-submit-emergency');
    bindIndianMobileInput('citizen-prof-phone', 'wrap-citizen-prof-phone', 'err-citizen-prof-phone', 'btn-cit-prof-save');
    bindIndianMobileInput('cit-reg-phone', 'wrap-cit-reg-phone', 'err-cit-reg-phone', 'btn-cit-reg-submit');
    bindIndianMobileInput('reg-phone', 'wrap-reg-phone', 'err-reg-phone', 'btn-org-reg-submit');
    bindIndianMobileInput('add-v-phone', 'wrap-add-v-phone', 'err-add-v-phone', 'btn-add-vehicle-submit');
    if (typeof handleInjuredPeopleChange === 'function') {
        handleInjuredPeopleChange();
    }
}

// ============================================================================
// 1. PORTAL MANAGEMENT & NAVIGATION (ROLE ISOLATION)
// ============================================================================

function switchPortal(portal) {
    if (portal !== 'OPERATOR' && operatorLivePollInterval) {
        clearInterval(operatorLivePollInterval);
        operatorLivePollInterval = null;
    }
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
            <a class="nav-link" onclick="switchCitizenView('view-citizen-requests')">📋 My Requests</a>
            <a class="nav-link" onclick="switchCitizenView('view-citizen-profile')">👤 Profile</a>
        `;
        switchCitizenView('view-citizen-home');

    } else if (portal === 'OPERATOR') {
        portalTitle.innerText = "Emergency Operations Command Center";
        navContainer.innerHTML = `
            <a class="nav-link active" onclick="loadOperatorDashboard()">🚨 Command Center</a>
        `;
        const viewOp = document.getElementById('view-operator-portal');
        if (viewOp) viewOp.classList.add('active');

        const detailOp = document.getElementById('operator-incident-detail-view');
        if (detailOp) detailOp.style.display = 'none';

        if (operatorToken || adminToken) {
            document.getElementById('operator-login-box').style.display = 'none';
            document.getElementById('operator-dashboard-view').style.display = 'block';
            loadOperatorDashboard();
        } else {
            document.getElementById('operator-login-box').style.display = 'block';
            document.getElementById('operator-dashboard-view').style.display = 'none';
        }

    } else if (portal === 'DRIVER') {
        portalTitle.innerText = "Emergency Driver Console";
        navContainer.innerHTML = `
            <a class="nav-link active" onclick="loadDriverDispatch()">🚒 Active Dispatch</a>
        `;
        const viewDriver = document.getElementById('view-driver-portal');
        if (viewDriver) viewDriver.classList.add('active');

        if (driverToken && driverVehicleId) {
            document.getElementById('driver-login-box').style.display = 'none';
            document.getElementById('driver-dispatch-view').style.display = 'block';
            const gpsBtn = document.getElementById('btn-driver-gps-toggle');
            if (gpsBtn) {
                gpsBtn.innerText = driverGpsWatchId !== null ? '⏹ Stop Live GPS' : '📡 Start Live GPS';
                gpsBtn.className = driverGpsWatchId !== null ? 'btn btn-primary-red' : 'btn btn-green';
            }
            loadDriverDispatch();
        } else {
            document.getElementById('driver-login-box').style.display = 'block';
            document.getElementById('driver-dispatch-view').style.display = 'none';
        }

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
    if (viewId === 'view-citizen-requests' && navLinks[3]) navLinks[3].classList.add('active');
    if (viewId === 'view-citizen-profile' && navLinks[4]) navLinks[4].classList.add('active');

    setTimeout(() => {
        if (viewId === 'view-citizen-emergency' && citizenPickerMap) {
            citizenPickerMap.invalidateSize();
        }
        if (viewId === 'view-citizen-tracking') {
            renderCitizenTrackingScreen();
        }
        if (viewId === 'view-citizen-requests') {
            loadCitizenMyRequests();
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
        L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {
            attribution: '&copy; Esri &mdash; OpenStreetMap contributors',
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

function markCitizenLocationEntered() {
    citizenLocationSelected = true;
    locationTypeDesc = 'Manual Entry';
}

function updateSelectedLocation(coords, desc) {
    selectedCoords = coords;
    citizenLocationSelected = true;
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
            citizenLocationSelected = true;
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
    citizenLocationSelected = true;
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
// 3. EVIDENCE MEDIA UPLOAD & CITIZEN DISPATCH FLOW
// ============================================================================

const EVIDENCE_ALLOWED_IMAGE_EXTS = ['.jpg', '.jpeg', '.png', '.webp'];
const EVIDENCE_ALLOWED_VIDEO_EXTS = ['.mp4', '.mov', '.webm'];
const EVIDENCE_MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const EVIDENCE_MAX_VIDEO_BYTES = 50 * 1024 * 1024;
const EVIDENCE_MAX_FILES = 10;

let selectedEvidenceFiles = []; // [{ id, file, mediaType, previewUrl }]

function escapeHtml(str) {
    return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function formatFileSize(bytes) {
    if (!bytes || bytes < 1024) return `${bytes || 0} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function showEvidenceError(msg) {
    const errEl = document.getElementById('evidence-upload-error');
    if (errEl) {
        if (msg) {
            errEl.style.display = 'block';
            errEl.innerText = msg;
        } else {
            errEl.style.display = 'none';
            errEl.innerText = '';
        }
    }
}

function triggerEvidenceFilePicker() {
    const input = document.getElementById('citizen-input-evidence-files');
    if (input) input.click();
}

function handleEvidenceDragOver(event) {
    event.preventDefault();
    const dz = document.getElementById('evidence-dropzone');
    if (dz) dz.classList.add('drag-over');
}

function handleEvidenceDragLeave(event) {
    event.preventDefault();
    const dz = document.getElementById('evidence-dropzone');
    if (dz) dz.classList.remove('drag-over');
}

function handleEvidenceDrop(event) {
    event.preventDefault();
    const dz = document.getElementById('evidence-dropzone');
    if (dz) dz.classList.remove('drag-over');
    if (event.dataTransfer && event.dataTransfer.files) {
        handleEvidenceFileInput(event.dataTransfer.files);
    }
}

function handleEvidenceFileInput(fileList) {
    if (!fileList || fileList.length === 0) return;
    showEvidenceError('');
    const errors = [];

    for (const file of Array.from(fileList)) {
        if (selectedEvidenceFiles.length >= EVIDENCE_MAX_FILES) {
            errors.push(`Maximum ${EVIDENCE_MAX_FILES} files allowed per request.`);
            break;
        }
        const nameLower = (file.name || '').toLowerCase();
        const dotIdx = nameLower.lastIndexOf('.');
        const ext = dotIdx >= 0 ? nameLower.slice(dotIdx) : '';

        let mediaType = null;
        let maxBytes = EVIDENCE_MAX_IMAGE_BYTES;
        if (EVIDENCE_ALLOWED_IMAGE_EXTS.includes(ext)) {
            mediaType = 'IMAGE';
            maxBytes = EVIDENCE_MAX_IMAGE_BYTES;
        } else if (EVIDENCE_ALLOWED_VIDEO_EXTS.includes(ext)) {
            mediaType = 'VIDEO';
            maxBytes = EVIDENCE_MAX_VIDEO_BYTES;
        } else {
            errors.push(`Unsupported format "${file.name}". Allowed: JPG, JPEG, PNG, WEBP, MP4, MOV, WEBM.`);
            continue;
        }

        if (file.size <= 0) {
            errors.push(`File "${file.name}" is empty.`);
            continue;
        }
        if (file.size > maxBytes) {
            const limitMb = Math.round(maxBytes / (1024 * 1024));
            errors.push(`"${file.name}" (${formatFileSize(file.size)}) exceeds the ${limitMb} MB limit.`);
            continue;
        }

        const previewUrl = URL.createObjectURL(file);
        selectedEvidenceFiles.push({
            id: `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
            file: file,
            mediaType: mediaType,
            previewUrl: previewUrl
        });
    }

    const inputEl = document.getElementById('citizen-input-evidence-files');
    if (inputEl) inputEl.value = '';

    if (errors.length > 0) {
        showEvidenceError(errors.join(' '));
        showToast(errors[0], 'error', 5000);
    }

    renderEvidencePreviews();
    updateEmergencySubmitState();
}

function removeEvidenceFile(index) {
    if (index < 0 || index >= selectedEvidenceFiles.length) return;
    const removed = selectedEvidenceFiles.splice(index, 1)[0];
    if (removed && removed.previewUrl) {
        try { URL.revokeObjectURL(removed.previewUrl); } catch (e) {}
    }
    showEvidenceError('');
    renderEvidencePreviews();
    updateEmergencySubmitState();
}

function clearEvidenceSelection() {
    for (const item of selectedEvidenceFiles) {
        if (item.previewUrl) {
            try { URL.revokeObjectURL(item.previewUrl); } catch (e) {}
        }
    }
    selectedEvidenceFiles = [];
    showEvidenceError('');
    setEvidenceUploadProgress(false, 0, '');
    renderEvidencePreviews();
    updateEmergencySubmitState();
}

function getValidatedInjuredPeopleCount() {
    const el = document.getElementById('citizen-input-people');
    if (!el) return { valid: true, count: 1, error: '' };
    const raw = String(el.value || '').trim();
    if (raw === '' || !/^\d+$/.test(raw)) {
        return { valid: false, count: null, error: 'Please enter a valid whole number (0 or greater).' };
    }
    const parsed = parseInt(raw, 10);
    if (Number.isNaN(parsed) || parsed < 0 || parsed > 999) {
        return { valid: false, count: null, error: 'Number of injured people must be between 0 and 999.' };
    }
    return { valid: true, count: parsed, error: '' };
}

function handleInjuredPeopleChange() {
    const res = getValidatedInjuredPeopleCount();
    const errEl = document.getElementById('err-citizen-input-people');
    const noticeEl = document.getElementById('evidence-mandatory-notice');
    const labelEl = document.getElementById('evidence-upload-label');
    const fileInput = document.getElementById('citizen-input-evidence-files');
    const dropzone = document.getElementById('evidence-dropzone');

    if (errEl) {
        if (!res.valid) {
            errEl.style.display = 'block';
            errEl.innerText = res.error;
        } else {
            errEl.style.display = 'none';
            errEl.innerText = '';
        }
    }

    const isMandatory = res.valid && res.count > 2;
    if (noticeEl) {
        noticeEl.style.display = isMandatory ? 'block' : 'none';
    }
    if (labelEl) {
        labelEl.innerHTML = isMandatory
            ? 'Upload Photos / Videos <span style="color: #ef4444; font-weight: 800;">* (Required)</span>'
            : 'Upload Photos / Videos (Optional)';
    }
    if (fileInput) {
        fileInput.required = isMandatory;
    }
    if (dropzone) {
        dropzone.classList.toggle('is-required', isMandatory && selectedEvidenceFiles.length === 0);
    }
    if (!isMandatory) {
        const currentErr = document.getElementById('evidence-upload-error');
        if (currentErr && currentErr.innerText.includes('more than 2 injured people')) {
            showEvidenceError('');
        }
    }

    updateEmergencySubmitState();
}

function updateEmergencySubmitState() {
    const btn = document.getElementById('btn-citizen-submit-emergency');
    const dropzone = document.getElementById('evidence-dropzone');
    const phoneInput = document.getElementById('citizen-input-phone');
    const phoneOk = phoneInput ? validateIndianMobileDigits(phoneInput.value).valid : true;
    const injuredRes = getValidatedInjuredPeopleCount();
    const evidenceRequired = injuredRes.valid && injuredRes.count > 2;
    const hasEvidence = selectedEvidenceFiles.length > 0;

    if (dropzone) {
        dropzone.classList.toggle('is-required', evidenceRequired && !hasEvidence);
    }
    if (btn) {
        btn.disabled = !(phoneOk && injuredRes.valid && (!evidenceRequired || hasEvidence));
    }
}

function setEvidenceUploadProgress(visible, pct, label) {
    const wrap = document.getElementById('evidence-upload-progress-wrap');
    const bar = document.getElementById('evidence-upload-progress-bar');
    const txt = document.getElementById('evidence-upload-progress-text');
    const pctEl = document.getElementById('evidence-upload-progress-pct');
    if (!wrap) return;
    wrap.style.display = visible ? 'block' : 'none';
    if (bar) bar.style.width = `${Math.min(100, Math.max(0, pct))}%`;
    if (txt && label) txt.innerText = label;
    if (pctEl) pctEl.innerText = `${Math.round(pct)}%`;
}

function renderEvidencePreviews() {
    const grid = document.getElementById('evidence-preview-grid');
    if (!grid) return;

    if (selectedEvidenceFiles.length === 0) {
        grid.innerHTML = '';
        return;
    }

    grid.innerHTML = selectedEvidenceFiles.map((item, idx) => {
        const mediaEl = item.mediaType === 'IMAGE'
            ? `<img src="${item.previewUrl}" alt="${escapeHtml(item.file.name)}" class="evidence-preview-thumb" />`
            : `<video src="${item.previewUrl}" class="evidence-preview-thumb" controls muted preload="metadata"></video>`;

        return `
            <div class="evidence-preview-card">
                <button type="button" class="evidence-remove-btn" title="Remove file" onclick="removeEvidenceFile(${idx})">✕</button>
                ${mediaEl}
                <div class="evidence-preview-meta">
                    <span class="evidence-preview-name" title="${escapeHtml(item.file.name)}">${escapeHtml(item.file.name)}</span>
                    <span>${formatFileSize(item.file.size)}</span>
                </div>
            </div>
        `;
    }).join('');
}

function openEmergencyConfirmationModal() {
    const loc = document.getElementById('citizen-input-location').value.trim();
    if (!loc && !citizenLocationSelected) {
        showToast("Please enter the emergency location, tap on the map, or enable Live GPS.", "warning");
        const locEl = document.getElementById('citizen-input-location');
        if (locEl) locEl.focus();
        return;
    }
    const displayLoc = loc || `Coordinates (${selectedCoords[0].toFixed(4)}, ${selectedCoords[1].toFixed(4)})`;
    const phone = getNormalizedIndianPhone('citizen-input-phone');
    if (!phone) {
        showToast("Please enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9.", "error");
        return;
    }
    const injuredRes = getValidatedInjuredPeopleCount();
    if (!injuredRes.valid) {
        showToast(injuredRes.error, "error");
        return;
    }
    const people = injuredRes.count;
    if (people > 2 && selectedEvidenceFiles.length === 0) {
        const msg = "For emergencies involving more than 2 injured people, uploading at least one photo or video is mandatory.";
        showEvidenceError(msg);
        showToast(msg, "error", 5000);
        return;
    }
    const condEl = document.getElementById('citizen-input-condition');
    const cond = condEl ? condEl.value : '';

    const typeMap = {
        'MEDICAL': 'Medical (Ambulance)',
        'ACCIDENT': 'Accident (Collision Response)',
        'FIRE': 'Fire (Fire Engine)',
        'CRIME': 'Crime / Security (Police)',
        'OTHER': 'Other Assistance'
    };
    const typeLabel = typeMap[selectedIncidentType] || selectedIncidentType;

    document.getElementById('confirm-type').innerText = typeLabel;
    document.getElementById('confirm-location').innerText = displayLoc;
    document.getElementById('confirm-loctype').innerText = locationTypeDesc;
    document.getElementById('confirm-phone').innerText = phone;

    const condDisplay = document.getElementById('confirm-condition');
    if (condDisplay) condDisplay.innerText = cond ? cond.replace(/_/g, ' ') : 'Not specified';
    const peopleDisplay = document.getElementById('confirm-people');
    if (peopleDisplay) peopleDisplay.innerText = people;

    const evCountEl = document.getElementById('confirm-evidence-count');
    if (evCountEl) {
        if (selectedEvidenceFiles.length === 0) {
            evCountEl.innerText = 'None';
        } else {
            const imgs = selectedEvidenceFiles.filter(f => f.mediaType === 'IMAGE').length;
            const vids = selectedEvidenceFiles.filter(f => f.mediaType === 'VIDEO').length;
            evCountEl.innerText = `${imgs} photo(s), ${vids} video(s)`;
        }
    }

    document.getElementById('modal-emergency-confirm').classList.add('active');
}

function closeEmergencyConfirmModal() {
    document.getElementById('modal-emergency-confirm').classList.remove('active');
}

function sendEmergencyFormWithProgress(formData, token) {
    return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open('POST', '/api/emergency/request/', true);
        if (token) {
            xhr.setRequestHeader('Authorization', `Bearer ${token}`);
        }

        xhr.upload.onprogress = function (e) {
            if (e.lengthComputable) {
                const pct = (e.loaded / e.total) * 100;
                setEvidenceUploadProgress(true, pct, `Uploading ${selectedEvidenceFiles.length} media file(s)...`);
            }
        };

        xhr.onload = function () {
            let parsed = {};
            try {
                parsed = JSON.parse(xhr.responseText || '{}');
            } catch (err) {
                parsed = { error: 'Unexpected server response during upload.' };
            }
            resolve({
                status: xhr.status,
                ok: xhr.status >= 200 && xhr.status < 300,
                data: parsed
            });
        };

        xhr.onerror = function () {
            reject(new Error('Network error while uploading emergency evidence.'));
        };

        xhr.send(formData);
    });
}

let isSubmittingEmergency = false;

async function executeCitizenDispatch() {
    if (isSubmittingEmergency) {
        showToast("Emergency request submission is already in progress...", "info");
        return;
    }
    closeEmergencyConfirmModal();
    showEvidenceError('');

    const rawLoc = document.getElementById('citizen-input-location').value.trim();
    if (!rawLoc && !citizenLocationSelected) {
        showToast("Please enter or select your emergency location.", "error");
        return;
    }
    const loc = rawLoc || `Coordinates (${selectedCoords[0].toFixed(4)}, ${selectedCoords[1].toFixed(4)})`;
    const phone = getNormalizedIndianPhone('citizen-input-phone');
    if (!phone) {
        showToast("Please enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9.", "error");
        return;
    }
    const injuredRes = getValidatedInjuredPeopleCount();
    if (!injuredRes.valid) {
        showToast(injuredRes.error, "error");
        return;
    }
    const peopleAffected = injuredRes.count;
    if (peopleAffected > 2 && selectedEvidenceFiles.length === 0) {
        const msg = "For emergencies involving more than 2 injured people, uploading at least one photo or video is mandatory.";
        showEvidenceError(msg);
        showToast(msg, "error", 5000);
        return;
    }
    const desc = document.getElementById('citizen-input-desc') ? document.getElementById('citizen-input-desc').value.trim() : '';
    const condEl = document.getElementById('citizen-input-condition');
    const patientCondition = condEl ? condEl.value : '';
    const evidenceEl = document.getElementById('citizen-input-evidence');
    const evidenceNotes = evidenceEl ? evidenceEl.value.trim() : '';

    isSubmittingEmergency = true;
    const submitBtn = document.getElementById('btn-citizen-submit-emergency');
    const confirmBtn = document.getElementById('btn-confirm-dispatch-now');
    if (submitBtn) submitBtn.disabled = true;
    if (confirmBtn) confirmBtn.disabled = true;

    const findModal = document.getElementById('modal-finding-vehicle');
    const findStatus = document.getElementById('finding-status-text');
    findModal.classList.add('active');
    findStatus.innerText = selectedEvidenceFiles.length > 0
        ? "Uploading media evidence & finding nearest verified vehicle..."
        : "Evaluating emergency triage & finding nearest verified vehicle...";

    try {
        let respStatus = 200;
        let respOk = false;
        let data = {};

        if (selectedEvidenceFiles.length > 0) {
            setEvidenceUploadProgress(true, 5, `Uploading ${selectedEvidenceFiles.length} media file(s)...`);
            const formData = new FormData();
            formData.append('emergency_type', selectedIncidentType);
            formData.append('patient_condition', patientCondition);
            formData.append('people_affected', String(peopleAffected));
            formData.append('evidence_notes', evidenceNotes);
            formData.append('latitude', String(selectedCoords[0]));
            formData.append('longitude', String(selectedCoords[1]));
            formData.append('location_name', loc);
            formData.append('description', desc);
            formData.append('contact_number', phone);
            for (const item of selectedEvidenceFiles) {
                formData.append('evidence_files', item.file, item.file.name);
            }
            const res = await sendEmergencyFormWithProgress(formData, citizenToken);
            respStatus = res.status;
            respOk = res.ok;
            data = res.data;
            if (respOk || respStatus === 503) {
                setEvidenceUploadProgress(true, 100, 'Upload complete!');
            } else {
                setEvidenceUploadProgress(false, 0, '');
            }
        } else {
            const headers = { 'Content-Type': 'application/json' };
            if (citizenToken) {
                headers['Authorization'] = `Bearer ${citizenToken}`;
            }
            const response = await fetch('/api/emergency/request/', {
                method: 'POST',
                headers: headers,
                body: JSON.stringify({
                    emergency_type: selectedIncidentType,
                    patient_condition: patientCondition,
                    people_affected: peopleAffected,
                    evidence_notes: evidenceNotes,
                    latitude: selectedCoords[0],
                    longitude: selectedCoords[1],
                    location_name: loc,
                    description: desc,
                    contact_number: phone
                })
            });
            respStatus = response.status;
            respOk = response.ok;
            data = await response.json();
        }

        // Handle 503 Service Unavailable (AWAITING_ASSIGNMENT) gracefully without crashing
        if (respStatus === 503 && data.status_code === 'AWAITING_ASSIGNMENT') {
            currentEmergency = data;
            localStorage.setItem('er_current_emergency', JSON.stringify(data));
            clearEvidenceSelection();

            findStatus.innerHTML = `
                <div style="font-size: 36px; margin-bottom: 6px;">⏳</div>
                <div style="color: #fbbf24; font-size: 17px; font-weight: 800;">Emergency Registered & Queued</div>
                <div style="font-size: 13px; color: #38bdf8; margin: 4px 0;">Request ID: ${data.request_uid || data.emergency_id}</div>
                <div style="font-size: 12px; color: #ef4444; font-weight: 700;">Priority: ${data.priority} (Severity: ${data.severity_score}/10)</div>
                <div style="font-size: 11px; color: var(--text-secondary); margin-top: 6px; line-height: 1.5;">
                    All emergency fleet units currently engaged. Call queued for highest priority assignment.<br>
                    <strong>National Emergency Helpline: 112</strong>
                </div>
            `;

            setTimeout(() => {
                findModal.classList.remove('active');
                switchCitizenView('view-citizen-tracking');
            }, 2500);
            return;
        }

        if (!respOk) {
            findModal.classList.remove('active');
            const errMsg = data.error || "Unable to dispatch emergency vehicle. Please call 112.";
            showEvidenceError(errMsg);
            showToast(errMsg, "error", 6000);
            return;
        }

        currentEmergency = data;
        localStorage.setItem('er_current_emergency', JSON.stringify(data));
        clearEvidenceSelection();

        const vType = (data.assigned_vehicle && data.assigned_vehicle.type) ? data.assigned_vehicle.type : 'Emergency Unit';
        const vId = (data.assigned_vehicle && data.assigned_vehicle.id) ? data.assigned_vehicle.id : 'Pending';
        const routeAvail = !(data.selected_route && data.selected_route.route_available === false);
        const vEta = (routeAvail && data.assigned_vehicle && data.assigned_vehicle.eta_minutes != null)
            ? `${data.assigned_vehicle.eta_minutes} min`
            : 'Unavailable (outside road graph)';

        setTimeout(() => {
            findStatus.innerHTML = `
                <div style="font-size: 36px; margin-bottom: 6px;">✅</div>
                <div style="color: #34d399; font-size: 18px; font-weight: 800;">${vType} Assigned</div>
                <div style="font-size: 14px; color: #38bdf8; margin: 3px 0;">Unit ID: ${vId}</div>
                <div style="font-size: 12px; color: #fbbf24; font-weight: 700;">Priority: ${data.priority || 'HIGH'} (Triage: ${data.severity_score || '—'}/10)</div>
                <div style="font-size: 12px; color: var(--text-secondary); margin-top: 2px;">Status: On the Way • ETA: ${vEta}</div>
            `;
        }, 500);

        setTimeout(() => {
            findModal.classList.remove('active');
            switchCitizenView('view-citizen-tracking');
        }, 2000);

    } catch (e) {
        findModal.classList.remove('active');
        setEvidenceUploadProgress(false, 0, '');
        showEvidenceError("Upload failed: " + (e.message || e));
        showToast("Emergency dispatch communication error: " + e, "error", 6000);
    } finally {
        isSubmittingEmergency = false;
        if (confirmBtn) confirmBtn.disabled = false;
        updateEmergencySubmitState();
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
    const r = currentEmergency.selected_route || currentEmergency.route;

    // Safe vehicle icon & details handling (null check for AWAITING_ASSIGNMENT)
    let icon = '🚑';
    let unitText = 'Awaiting Vehicle Assignment';
    let etaText = 'Queued';
    let distText = 'Pending Unit';

    if (v && v.type) {
        icon = v.type.includes('Fire') ? '🚒' : (v.type.includes('Police') ? '🚓' : '🚑');
        unitText = `${v.type} ${v.id || ''}`;
        const leg1Ok = !(r && r.route_available === false);
        const leg1EtaVal = leg1Ok ? (v.eta_minutes != null ? v.eta_minutes : (r ? (r.eta_minutes != null ? r.eta_minutes : r.total_eta_min) : null)) : null;
        const leg1DistVal = leg1Ok && r ? (r.distance_km != null ? r.distance_km : r.total_distance_km) : null;
        etaText = leg1EtaVal != null ? `${leg1EtaVal} min` : 'Unavailable';
        distText = leg1DistVal != null ? `${leg1DistVal} km` : 'Unavailable';
    }

    document.getElementById('track-unit-icon').innerText = icon;
    document.getElementById('track-unit-id').innerText = unitText;
    
    const statusCode = (currentEmergency.status_code || currentEmergency.status || 'DISPATCHED').toUpperCase();
    const pillEl = document.getElementById('track-status-pill');
    if (pillEl) {
        pillEl.innerText = statusCode.replace(/_/g, ' ');
        pillEl.className = statusCode === 'COMPLETED' ? 'badge badge-green' : (statusCode === 'AWAITING_ASSIGNMENT' ? 'badge badge-yellow' : 'badge badge-blue');
    }

    document.getElementById('track-eta-val').innerText = etaText;
    document.getElementById('track-dist-val').innerText = distText;
    document.getElementById('track-dest-address').innerText = currentEmergency.location_name || 'Incident Scene';

    // Populate Severity & Priority Triage Panel
    const scoreEl = document.getElementById('track-severity-score');
    if (scoreEl) scoreEl.innerText = `${currentEmergency.severity_score || currentEmergency.auto_severity_score || '—'} / 10.0`;
    const priorityBadge = document.getElementById('track-priority-badge');
    if (priorityBadge) {
        const p = (currentEmergency.priority || 'HIGH').toUpperCase();
        priorityBadge.innerText = p;
        priorityBadge.className = `badge ${p === 'CRITICAL' ? 'badge-red' : (p === 'HIGH' ? 'badge-yellow' : 'badge-blue')}`;
    }
    const factorsEl = document.getElementById('track-severity-factors');
    if (factorsEl) {
        if (currentEmergency.severity_factors && currentEmergency.severity_factors.length > 0) {
            factorsEl.innerHTML = currentEmergency.severity_factors.map(f => `<div>• ${f}</div>`).join('');
        } else if (currentEmergency.patient_condition) {
            factorsEl.innerHTML = `<div>• Condition: ${currentEmergency.patient_condition.replace(/_/g, ' ')} (${currentEmergency.people_affected || 1} affected)</div>`;
        } else {
            factorsEl.innerText = "Rule-based triage evaluation active.";
        }
    }

    // Populate Destination Hospital Panel (Leg 2)
    const hosp = currentEmergency.assigned_hospital;
    const hospRoute = currentEmergency.hospital_route;
    const hospNameEl = document.getElementById('track-hosp-name');
    const hospEtaEl = document.getElementById('track-hosp-eta');
    const hospDistEl = document.getElementById('track-hosp-dist');

    if (hosp && hosp.name) {
        if (hospNameEl) hospNameEl.innerText = hosp.name;
        const hospRouteOk = hospRoute && hospRoute.route_available !== false;
        const hospEtaVal = hospRouteOk ? (hospRoute.eta_minutes || hospRoute.total_eta_min) : null;
        const hospDistVal = hospRouteOk ? (hospRoute.distance_km || hospRoute.total_distance_km) : null;
        if (hospEtaEl) hospEtaEl.innerText = hospEtaVal ? `${hospEtaVal} min` : 'Unavailable';
        if (hospDistEl) hospDistEl.innerText = hospDistVal ? `${hospDistVal} km` : 'Unavailable';
    } else {
        if (hospNameEl) hospNameEl.innerText = "No Hospital Transit Required (Fire/Police/On-scene)";
        if (hospEtaEl) hospEtaEl.innerText = "N/A";
        if (hospDistEl) hospDistEl.innerText = "N/A";
    }

    const noteEl = document.getElementById('track-route-note');
    if (noteEl) {
        const defaultNote = v
            ? "Live tracking reads actual vehicle GPS coordinates from PostgreSQL. Road distance uses OpenStreetMap A* routing when within road-graph coverage."
            : "Emergency request saved in database. Awaiting vehicle assignment by dispatch/operator.";
        noteEl.innerText = currentEmergency.tracking_disclaimer || currentEmergency.route_explanation || defaultNote;
    }

    initCitizenTrackingMap();
    fetchAndRenderEmergencyNotifications(currentEmergency.emergency_id || currentEmergency.id);
    fetchAndRenderStatusHistory(currentEmergency.emergency_id || currentEmergency.id);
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

        if (data.route_available === false) {
            showToast(data.message || "Road-network route unavailable outside local OSM coverage.", "warning");
        } else if (data.is_rerouted) {
            // Update local state with new corridor
            if (!currentEmergency.selected_route) currentEmergency.selected_route = {};
            currentEmergency.selected_route.coordinates = data.selected_route.coordinates;
            currentEmergency.selected_route.distance_km = data.selected_route.distance_km;
            currentEmergency.selected_route.eta_minutes = data.selected_route.eta_minutes;
            currentEmergency.selected_route.route_available = true;
            if (currentEmergency.assigned_vehicle) {
                currentEmergency.assigned_vehicle.eta_minutes = data.selected_route.eta_minutes;
            }
            localStorage.setItem('er_current_emergency', JSON.stringify(currentEmergency));

            // Update Map Polyline
            if (trackingPolyline && citizenTrackingMap && data.selected_route.coordinates) {
                trackingPolyline.setLatLngs(data.selected_route.coordinates);
                const b = trackingPolyline.getBounds();
                if (b.isValid() && data.selected_route.coordinates.length > 1) {
                    citizenTrackingMap.fitBounds(b, { padding: [40, 40], maxZoom: 16 });
                }
            } else if (!trackingPolyline && citizenTrackingMap) {
                initCitizenTrackingMap();
            }

            document.getElementById('track-eta-val').innerText = `${data.selected_route.eta_minutes} min`;
            document.getElementById('track-dist-val').innerText = `${data.selected_route.distance_km} km`;
            showToast(`Corridor recalculated! Saved ${data.time_difference_min} min.`, "success");
        } else {
            const etaLabel = data.current_eta_min != null ? `${data.current_eta_min} min` : 'Unavailable';
            showToast(`Current corridor remains optimal (ETA: ${etaLabel}).`, "info");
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
        L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {
            attribution: '&copy; Esri &mdash; OpenStreetMap contributors',
            maxZoom: 19
        }).addTo(citizenTrackingMap);
    }

    // Leg 1: Assigned vehicle -> Incident Scene (only plot genuine road-graph route; never fake straight-line fallback)
    const leg1Route = currentEmergency.selected_route || currentEmergency.route || null;
    const hasLeg1RoadRoute = Boolean(
        leg1Route &&
        leg1Route.route_available !== false &&
        Array.isArray(leg1Route.coordinates) &&
        leg1Route.coordinates.length >= 2
    );
    const coords = hasLeg1RoadRoute ? leg1Route.coordinates : [];

    const v = currentEmergency.assigned_vehicle;
    const destLat = Number(currentEmergency.latitude || (currentEmergency.destination ? currentEmergency.destination.latitude : defaultCenter[0]));
    const destLon = Number(currentEmergency.longitude || (currentEmergency.destination ? currentEmergency.destination.longitude : defaultCenter[1]));

    let vLat = null;
    let vLon = null;
    if (v && Array.isArray(v.coords) && v.coords.length >= 2) {
        vLat = Number(v.coords[0]);
        vLon = Number(v.coords[1]);
    } else if (v && v.latitude != null && v.longitude != null) {
        vLat = Number(v.latitude);
        vLon = Number(v.longitude);
    }

    // Draw Leg 1 (Vehicle -> Scene) only when real road coordinates exist
    if (trackingPolyline) {
        citizenTrackingMap.removeLayer(trackingPolyline);
        trackingPolyline = null;
    }
    if (hasLeg1RoadRoute) {
        trackingPolyline = L.polyline(coords, {
            color: '#10b981',
            weight: 6,
            opacity: 0.95
        }).addTo(citizenTrackingMap).bindPopup("<b>Leg 1:</b> OpenStreetMap A* Corridor (Vehicle → Scene)");
    } else if (v) {
        const noteEl = document.getElementById('track-route-note');
        const rErr = (leg1Route && leg1Route.route_error) || currentEmergency.route_error;
        if (noteEl && rErr) {
            noteEl.innerText = `${rErr} Live vehicle and incident markers remain active.`;
        }
    }

    // Draw Leg 2 (Scene -> Hospital) if available
    let hospCoords = (currentEmergency.hospital_route && currentEmergency.hospital_route.route_available !== false && Array.isArray(currentEmergency.hospital_route.coordinates))
        ? currentEmergency.hospital_route.coordinates
        : [];

    if (trackingHospitalPolyline) {
        citizenTrackingMap.removeLayer(trackingHospitalPolyline);
        trackingHospitalPolyline = null;
    }
    if (trackingHospitalMarker) {
        citizenTrackingMap.removeLayer(trackingHospitalMarker);
        trackingHospitalMarker = null;
    }

    if (hospCoords && hospCoords.length >= 2) {
        trackingHospitalPolyline = L.polyline(hospCoords, {
            color: '#3b82f6',
            weight: 5,
            dashArray: '8, 8',
            opacity: 0.9
        }).addTo(citizenTrackingMap).bindPopup("<b>Leg 2:</b> Hospital Transit Route (Scene → Hospital)");

        const lastHospCoord = hospCoords[hospCoords.length - 1];
        const hospName = (currentEmergency.assigned_hospital && currentEmergency.assigned_hospital.name)
            ? currentEmergency.assigned_hospital.name
            : 'Designated Hospital';

        trackingHospitalMarker = L.circleMarker(lastHospCoord, {
            radius: 10,
            fillColor: '#8b5cf6',
            color: '#ffffff',
            weight: 3,
            fillOpacity: 1
        }).addTo(citizenTrackingMap).bindPopup(`🏥 <b>${hospName}</b><br>Hospital Destination`);
    }

    // Vehicle Marker (always place at actual backend/GPS coordinates if available)
    const vehicleIcon = (v && v.type && v.type.includes('Fire')) ? '🚒' : ((v && v.type && v.type.includes('Police')) ? '🚓' : '🚑');

    if (trackingVehicleMarker) {
        citizenTrackingMap.removeLayer(trackingVehicleMarker);
        trackingVehicleMarker = null;
    }
    const markerStartCoord = (v && Number.isFinite(vLat) && Number.isFinite(vLon))
        ? [vLat, vLon]
        : (coords.length > 0 ? coords[0] : null);
    if (v && markerStartCoord) {
        const gpsLabel = v.live_gps_active ? '📡 Live Driver GPS' : 'Recorded DB Position';
        const accLabel = v.location_accuracy_m ? ` (±${Math.round(v.location_accuracy_m)}m)` : '';
        trackingVehicleMarker = L.circleMarker(markerStartCoord, {
            radius: 11,
            fillColor: '#38bdf8',
            color: '#ffffff',
            weight: 3,
            fillOpacity: 1
        }).addTo(citizenTrackingMap).bindPopup(`${vehicleIcon} <b>${v.id || v.type}</b><br>${gpsLabel}${accLabel}`).openPopup();
    }

    // Incident Destination Marker
    if (trackingDestMarker) citizenTrackingMap.removeLayer(trackingDestMarker);
    trackingDestMarker = L.circleMarker([destLat, destLon], {
        radius: 10,
        fillColor: '#ef4444',
        color: '#ffffff',
        weight: 3,
        fillOpacity: 1
    }).addTo(citizenTrackingMap).bindPopup(`📍 <b>Incident Scene</b><br>${escapeHtml(currentEmergency.location_name || '')}`);

    setTimeout(() => {
        if (!citizenTrackingMap) return;
        citizenTrackingMap.invalidateSize();
        try {
            let combinedBounds = L.latLngBounds([[destLat, destLon]]);
            if (markerStartCoord) combinedBounds.extend(markerStartCoord);
            if (trackingPolyline) combinedBounds.extend(trackingPolyline.getBounds());
            if (trackingHospitalPolyline) combinedBounds.extend(trackingHospitalPolyline.getBounds());
            if (combinedBounds.isValid()) {
                citizenTrackingMap.fitBounds(combinedBounds, { padding: [50, 50], maxZoom: 16 });
            } else {
                citizenTrackingMap.setView([destLat, destLon], 14);
            }
        } catch (e) {
            citizenTrackingMap.setView([destLat, destLon], 14);
        }
    }, 150);

    // Poll real backend GPS & status from PostgreSQL
    if (trackingInterval) clearInterval(trackingInterval);
    const emgId = currentEmergency.emergency_id || currentEmergency.id;
    const statusCode = (currentEmergency.status_code || currentEmergency.status || '').toUpperCase();
    if (emgId && !['COMPLETED', 'CANCELLED', 'RESOLVED'].includes(statusCode)) {
        trackingConsecutiveErrors = 0;
        pollCitizenTracking();
        trackingInterval = setInterval(pollCitizenTracking, 3000);
    }
}

let trackingStepCounter = 0;
let trackingConsecutiveErrors = 0;

async function pollCitizenTracking() {
    if (!currentEmergency) return;
    const emgId = currentEmergency.emergency_id || currentEmergency.id;
    if (!emgId) return;

    try {
        const response = await fetch(`/api/emergencies/${emgId}/tracking/`);

        if (!response.ok) {
            trackingConsecutiveErrors++;
            if (trackingConsecutiveErrors >= 10) {
                clearInterval(trackingInterval);
                trackingInterval = null;
                console.warn("Live tracking polling paused due to consecutive connection failures.");
            }
            return;
        }

        trackingConsecutiveErrors = 0;
        const d = await response.json();
        const av = d.assigned_vehicle || null;

        if (av && av.latitude != null && av.longitude != null && citizenTrackingMap) {
            const lat = Number(av.latitude);
            const lon = Number(av.longitude);
            if (Number.isFinite(lat) && Number.isFinite(lon)) {
                const vIcon = (av.type && av.type.includes('Fire')) ? '🚒' : ((av.type && av.type.includes('Police')) ? '🚓' : '🚑');
                const gpsTag = av.live_gps_active ? '📡 Live Driver GPS' : 'Recorded DB Position';
                const accTag = av.location_accuracy_m ? ` (±${Math.round(av.location_accuracy_m)}m)` : '';
                const spdTag = av.current_speed_kmh != null ? `<br>Speed: ${Number(av.current_speed_kmh).toFixed(1)} km/h` : '';
                const popupHtml = `${vIcon} <b>${av.id || av.type}</b><br>${gpsTag}${accTag}${spdTag}`;

                if (!trackingVehicleMarker) {
                    trackingVehicleMarker = L.circleMarker([lat, lon], {
                        radius: 11,
                        fillColor: '#38bdf8',
                        color: '#ffffff',
                        weight: 3,
                        fillOpacity: 1
                    }).addTo(citizenTrackingMap).bindPopup(popupHtml);
                } else {
                    trackingVehicleMarker.setLatLng([lat, lon]);
                    trackingVehicleMarker.setPopupContent(popupHtml);
                }
            }
        }

        const distEl = document.getElementById('track-dist-val');
        if (distEl) {
            distEl.innerText = (d.remaining_distance_km !== null && d.remaining_distance_km !== undefined)
                ? `${d.remaining_distance_km} km`
                : 'Unavailable';
        }

        const etaEl = document.getElementById('track-eta-val');
        if (etaEl) {
            etaEl.innerText = (d.remaining_eta_min !== null && d.remaining_eta_min !== undefined)
                ? `${d.remaining_eta_min} min`
                : 'Unavailable';
        }

        if (d.status) {
            const pillEl = document.getElementById('track-status-pill');
            if (pillEl) {
                pillEl.innerText = d.status.toUpperCase();
                pillEl.className = (d.status_code === 'COMPLETED' || d.status_code === 'ARRIVED')
                    ? 'badge badge-green'
                    : (d.status_code === 'AWAITING_ASSIGNMENT' ? 'badge badge-yellow' : 'badge badge-blue');
            }
        }

        const noteEl = document.getElementById('track-route-note');
        if (noteEl && d.tracking_disclaimer) {
            noteEl.innerText = d.tracking_disclaimer;
        }

        // Periodically refresh notifications & status timeline
        trackingStepCounter++;
        if (trackingStepCounter % 3 === 0) {
            fetchAndRenderEmergencyNotifications(emgId);
            fetchAndRenderStatusHistory(emgId);
        }

        if (['COMPLETED', 'CANCELLED', 'RESOLVED'].includes(d.status_code)) {
            clearInterval(trackingInterval);
            trackingInterval = null;
            fetchAndRenderEmergencyNotifications(emgId);
            fetchAndRenderStatusHistory(emgId);
        }
    } catch (e) {
        trackingConsecutiveErrors++;
        console.warn("Live tracking telemetry sync error", e);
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
    const phone = getNormalizedIndianPhone('cit-reg-phone');
    const pwd = document.getElementById('cit-reg-pwd').value.trim();
    const errEl = document.getElementById('cit-reg-err');
    errEl.style.display = 'none';

    if (!name || !email || !pwd) {
        errEl.style.display = 'block';
        errEl.innerText = "Please fill all required fields.";
        return;
    }
    if (!phone) {
        errEl.style.display = 'block';
        errEl.innerText = "Please enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9.";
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
    const saveWrap = document.getElementById('citizen-profile-save-wrap');
    const histSection = document.getElementById('citizen-history-section');
    const histTbody = document.getElementById('citizen-history-tbody');

    if (!citizenToken) {
        // Guest mode
        nameInput.value = "";
        nameInput.setAttribute('readonly', 'readonly');
        emailInput.value = "";
        phoneInput.setAttribute('readonly', 'readonly');
        setIndianPhoneInput('citizen-prof-phone', '');
        if (saveWrap) saveWrap.style.display = 'none';
        actContainer.innerHTML = `
            <button class="btn btn-blue" style="padding: 4px 10px; font-size: 11px;" onclick="openCitizenAuthModal('LOGIN')">Login</button>
            <button class="btn btn-outline" style="padding: 4px 10px; font-size: 11px;" onclick="openCitizenAuthModal('REGISTER')">Register</button>
        `;
        histSection.style.display = 'none';
        return;
    }

    nameInput.removeAttribute('readonly');
    phoneInput.removeAttribute('readonly');
    if (saveWrap) saveWrap.style.display = 'block';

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
        setIndianPhoneInput('citizen-prof-phone', cit.phone || '');

        // Auto-fill phone on emergency form
        if (cit.phone) setIndianPhoneInput('citizen-input-phone', cit.phone);

        if (data.recent_emergencies && data.recent_emergencies.length > 0) {
            histSection.style.display = 'block';
            histTbody.innerHTML = data.recent_emergencies.map(r => `
                <tr>
                    <td>#${r.id}</td>
                    <td><strong>${r.incident_type}</strong></td>
                    <td>${r.location_name}</td>
                    <td><span class="badge ${r.status === 'Completed' ? 'badge-green' : 'badge-blue'}">${r.status}</span></td>
                    <td>${(r.route_available !== false && r.eta_minutes != null) ? `${r.eta_minutes} min` : 'Unavailable'}</td>
                </tr>
            `).join('');
        } else {
            histSection.style.display = 'none';
        }
    } catch (e) {
        console.error("Error loading citizen profile", e);
    }
}

async function submitCitizenProfileUpdate() {
    if (!citizenToken) {
        showToast("Please log in to update your profile.", "warning");
        return;
    }
    const fullName = document.getElementById('citizen-prof-name').value.trim();
    const phone = getNormalizedIndianPhone('citizen-prof-phone');
    if (!fullName) {
        showToast("Full name is required.", "warning");
        return;
    }
    if (!phone) {
        showToast("Please enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9.", "error");
        return;
    }

    try {
        const resp = await fetch('/api/citizen/profile/', {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${citizenToken}`
            },
            body: JSON.stringify({ full_name: fullName, phone: phone })
        });
        const data = await resp.json();
        if (!resp.ok) {
            showToast(data.error || "Profile update failed.", "error");
            return;
        }
        citizenUser = data.citizen;
        localStorage.setItem('er_citizen_user', JSON.stringify(citizenUser));
        setIndianPhoneInput('citizen-prof-phone', data.citizen.phone);
        setIndianPhoneInput('citizen-input-phone', data.citizen.phone);
        showToast("Profile updated with normalized +91 mobile number.", "success");
    } catch (e) {
        showToast("Profile update error: " + e, "error");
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
    const phone = getNormalizedIndianPhone('reg-phone');
    const addr = document.getElementById('reg-address').value.trim();
    const lic = document.getElementById('reg-lic').value.trim();
    const officer = document.getElementById('reg-officer').value.trim();
    const pwd = document.getElementById('reg-pwd').value.trim();
    const feed = document.getElementById('org-reg-feedback');

    if (!name || !email || !lic || !pwd) {
        showToast("Please fill all required organization registration fields.", "warning");
        return;
    }
    if (!phone) {
        showToast("Please enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9.", "error");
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
            dtbody.innerHTML = data.active_emergencies.map(emg => {
                const etaStr = (emg.route_available !== false && emg.eta_minutes != null) ? `${emg.eta_minutes} min` : 'Unavailable';
                return `
                <tr>
                    <td>#${emg.id}</td>
                    <td><strong style="color: #f87171;">${emg.incident_type}</strong></td>
                    <td>${emg.location_name}</td>
                    <td><strong style="color: #38bdf8;">${emg.vehicle_id}</strong></td>
                    <td>${etaStr}</td>
                    <td><span class="badge badge-blue">${emg.status}</span></td>
                </tr>
            `;
            }).join('');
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
    updateIndianMobileFieldState('add-v-phone', false);
    document.getElementById('modal-add-vehicle').classList.add('active');
}

function closeAddVehicleModal() {
    document.getElementById('modal-add-vehicle').classList.remove('active');
}

async function submitAddVehicle() {
    if (!currentOrgId || !orgToken) return;
    const name = document.getElementById('add-v-driver').value.trim();
    const phone = getNormalizedIndianPhone('add-v-phone');
    const plate = document.getElementById('add-v-plate').value.trim();
    const pinEl = document.getElementById('add-v-pin');
    const pin = pinEl ? pinEl.value.trim() : '';

    if (!name) {
        showToast("Please enter driver name.", "warning");
        return;
    }
    if (!phone) {
        showToast("Please enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9.", "error");
        return;
    }
    if (!pin || pin.length < 4) {
        showToast("Please set a Driver PIN of at least 4 characters.", "warning");
        return;
    }

    try {
        const payload = { driver_name: name, driver_phone: phone, plate_number: plate, driver_pin: pin };
        const response = await fetch(`/api/org/${currentOrgId}/add-vehicle/`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${orgToken}`
            },
            body: JSON.stringify(payload)
        });
        const res = await response.json();
        if (response.ok) {
            showToast(`✅ ${res.message}`, "success");
            closeAddVehicleModal();
            document.getElementById('add-v-driver').value = '';
            setIndianPhoneInput('add-v-phone', '');
            document.getElementById('add-v-plate').value = '';
            if (pinEl) pinEl.value = '';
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

    const kpiMl = document.getElementById('admin-kpi-ml');
    const maeEl = document.getElementById('ml-metric-mae');
    const rmseEl = document.getElementById('ml-metric-rmse');
    const r2El = document.getElementById('ml-metric-r2');
    const nameEl = document.getElementById('ml-metric-name');
    const noteEl = document.getElementById('ml-metric-note');

    if (kpiMl) kpiMl.innerText = 'Loading...';
    if (maeEl) maeEl.innerText = 'Loading...';
    if (rmseEl) rmseEl.innerText = 'Loading...';
    if (r2El) r2El.innerText = 'Loading...';
    if (nameEl) nameEl.innerText = 'Loading...';
    if (noteEl) noteEl.innerText = 'Loading model evaluation metrics...';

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
        const setMlUnavailable = (reason) => {
            if (kpiMl) kpiMl.innerText = 'Unavailable';
            if (maeEl) maeEl.innerText = 'Unavailable';
            if (rmseEl) rmseEl.innerText = 'Unavailable';
            if (r2El) r2El.innerText = 'Unavailable';
            if (nameEl) nameEl.innerText = 'Unavailable';
            if (noteEl) noteEl.innerText = reason || 'Model evaluation metrics unavailable.';
        };

        try {
            const mResp = await fetch('/api/traffic/model-metrics/', { headers });
            if (mResp.ok) {
                const m = await mResp.json();
                if (m.available === false) {
                    setMlUnavailable(m.note);
                } else {
                    if (kpiMl) kpiMl.innerText = (m.r2_score != null) ? `${(Number(m.r2_score) * 100).toFixed(1)}%` : 'Unavailable';
                    if (maeEl) maeEl.innerText = (m.mae_seconds != null) ? `${Number(m.mae_seconds).toFixed(2)} sec` : 'Unavailable';
                    if (rmseEl) rmseEl.innerText = (m.rmse_seconds != null) ? `${Number(m.rmse_seconds).toFixed(2)} sec` : 'Unavailable';
                    if (r2El) r2El.innerText = (m.r2_score != null) ? `${Number(m.r2_score).toFixed(4)}` : 'Unavailable';
                    if (nameEl) nameEl.innerText = m.model_name || 'Unavailable';
                    if (noteEl) noteEl.innerText = (m.dataset || m.note) ? `${m.dataset ? m.dataset + '. ' : ''}${m.note || ''}` : 'Unavailable';
                }
            } else {
                setMlUnavailable('Model metrics API returned an error.');
            }
        } catch (mlErr) {
            setMlUnavailable('Unable to reach model metrics API.');
        }

        // 4. Fleet, Emergency Governance & Audit History
        await loadAdminOverview();

    } catch (e) {
        console.error("Admin data load error", e);
        if (kpiMl) kpiMl.innerText = 'Unavailable';
        if (maeEl) maeEl.innerText = 'Unavailable';
        if (rmseEl) rmseEl.innerText = 'Unavailable';
        if (r2El) r2El.innerText = 'Unavailable';
        if (nameEl) nameEl.innerText = 'Unavailable';
        if (noteEl) noteEl.innerText = 'Unable to load model metrics.';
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
        showToast(data.message || 'Idle fleet vehicles released to available.', resp.ok ? "success" : "error");
        loadAdminData();
    } catch (e) {
        showToast('Error resetting fleet: ' + e, "error");
    }
}

async function loadAdminOverview() {
    if (!adminToken) return;
    const statusFilterEl = document.getElementById('admin-emg-status-filter');
    const stFilter = statusFilterEl ? statusFilterEl.value : 'ACTIVE';
    const headers = { 'Authorization': `Bearer ${adminToken}` };

    try {
        const resp = await fetch(`/api/admin/overview/?status=${encodeURIComponent(stFilter)}`, { headers });
        if (resp.status === 401 || resp.status === 403) {
            logoutAdmin();
            return;
        }
        const data = await resp.json();

        // Fleet governance table
        const vehicles = data.vehicles || [];
        const vCountEl = document.getElementById('admin-fleet-count');
        if (vCountEl) vCountEl.innerText = vehicles.length;

        const vBody = document.getElementById('admin-vehicles-tbody');
        if (vBody) {
            if (vehicles.length === 0) {
                vBody.innerHTML = `<tr><td colspan="7" style="text-align:center; color:var(--text-muted); padding:14px;">No vehicles registered.</td></tr>`;
            } else {
                vBody.innerHTML = vehicles.map(v => {
                    const statusBadge = v.status === 'AVAILABLE' ? 'badge-green' : (v.status === 'BUSY' ? 'badge-blue' : 'badge-muted');
                    const gpsStr = v.live_gps_active
                        ? `📡 Live (±${v.location_accuracy_m != null ? Math.round(v.location_accuracy_m) : '?'}m)<br><small style="color:var(--text-muted);">${escapeHtml(v.location_updated_at || '')}</small>`
                        : `<span style="color:var(--text-muted);">Recorded DB pos</span>`;
                    const activeList = (v.active_emergencies || []).map(a => escapeHtml(a.request_uid || `#${a.id}`)).join(', ');
                    const activeStr = activeList ? `<span class="badge badge-red">${activeList}</span>` : `<span style="color:var(--text-muted);">None</span>`;
                    const lockDisabled = !v.can_safely_release ? 'disabled title="Close or reassign active emergency first"' : '';

                    return `
                        <tr>
                            <td><strong style="color:#38bdf8;">${escapeHtml(v.vehicle_id)}</strong><br><small style="color:var(--text-muted);">${escapeHtml(v.plate_number || '')}</small></td>
                            <td>${escapeHtml(v.type_display)}<br><small>${escapeHtml(v.driver_name)} (${escapeHtml(v.driver_phone || '—')})</small></td>
                            <td><small>${escapeHtml(v.organization)}</small></td>
                            <td><small>${gpsStr}</small></td>
                            <td>${activeStr}</td>
                            <td><span class="badge ${statusBadge}">${escapeHtml(v.status)}</span></td>
                            <td>
                                <div style="display:flex; gap:4px; flex-wrap:wrap;">
                                    ${v.status !== 'AVAILABLE' ? `<button type="button" class="btn btn-green" style="padding:3px 7px; font-size:10px;" ${lockDisabled} onclick="adminSetVehicleStatus(${v.id}, 'AVAILABLE')">Release</button>` : ''}
                                    ${v.status !== 'OFFLINE' ? `<button type="button" class="btn btn-outline" style="padding:3px 7px; font-size:10px;" ${lockDisabled} onclick="adminSetVehicleStatus(${v.id}, 'OFFLINE')">Offline</button>` : ''}
                                </div>
                            </td>
                        </tr>
                    `;
                }).join('');
            }
        }

        // Emergencies governance table
        const emgs = data.emergencies || [];
        const eBody = document.getElementById('admin-emergencies-tbody');
        if (eBody) {
            if (emgs.length === 0) {
                eBody.innerHTML = `<tr><td colspan="8" style="text-align:center; color:var(--text-muted); padding:14px;">No emergencies match this filter.</td></tr>`;
            } else {
                eBody.innerHTML = emgs.map(e => {
                    const checkedAttr = (!e.is_terminal && e.is_test_candidate) ? 'checked' : '';
                    const checkboxHtml = !e.is_terminal
                        ? `<input type="checkbox" class="admin-test-close-chk" value="${e.id}" ${checkedAttr} />`
                        : `<span style="color:var(--text-muted);">—</span>`;
                    const stBadge = (e.status === 'COMPLETED' || e.status === 'RESOLVED') ? 'badge-green' : (e.status === 'CANCELLED' ? 'badge-muted' : 'badge-red');
                    const testTag = e.is_test_candidate ? '<span class="badge badge-amber" style="font-size:9px;">TEST CANDIDATE</span> ' : '';

                    return `
                        <tr>
                            <td style="text-align:center;">${checkboxHtml}</td>
                            <td><strong>${escapeHtml(e.request_uid)}</strong><br>${testTag}</td>
                            <td>${escapeHtml(e.incident_type)}<br><span class="badge ${e.priority === 'CRITICAL' ? 'badge-red' : 'badge-blue'}">${escapeHtml(e.priority)}</span></td>
                            <td>${escapeHtml(e.location_name)}<br><small style="color:var(--text-muted);">${escapeHtml(e.assigned_hospital_name || 'None')}</small></td>
                            <td>${e.assigned_vehicle_id ? `<strong style="color:#38bdf8;">${escapeHtml(e.assigned_vehicle_id)}</strong>` : '<span style="color:var(--text-muted);">None</span>'}</td>
                            <td><span class="badge ${stBadge}">${escapeHtml(e.status_display || e.status)}</span></td>
                            <td><small style="color:var(--text-muted);">${escapeHtml(e.created_at)}</small></td>
                            <td>
                                ${!e.is_terminal
                                    ? `<div style="display:flex; gap:4px; flex-wrap:wrap;">
                                            <button type="button" class="btn btn-green" style="padding:3px 7px; font-size:10px;" onclick="adminCloseEmergency(${e.id}, 'RESOLVED')">✓ Resolve</button>
                                            <button type="button" class="btn btn-outline" style="padding:3px 7px; font-size:10px;" onclick="adminCloseEmergency(${e.id}, 'COMPLETED')">Complete</button>
                                       </div>`
                                    : `<span style="font-size:10px; color:var(--text-muted);">Closed</span>`}
                            </td>
                        </tr>
                    `;
                }).join('');
            }
        }

        // Audit history table
        const audit = data.audit_history || [];
        const aBody = document.getElementById('admin-audit-tbody');
        if (aBody) {
            if (audit.length === 0) {
                aBody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:var(--text-muted); padding:14px;">No audit trail entries recorded.</td></tr>`;
            } else {
                aBody.innerHTML = audit.map(a => `
                    <tr>
                        <td><strong>${escapeHtml(a.request_uid)}</strong></td>
                        <td><span class="badge badge-blue">${escapeHtml(a.from_status)}</span> → <span class="badge badge-green">${escapeHtml(a.to_status)}</span></td>
                        <td><small>${escapeHtml(a.changed_by)}</small></td>
                        <td><small style="color:var(--text-secondary);">${escapeHtml(a.comments || '—')}</small></td>
                        <td><small style="color:var(--text-muted);">${escapeHtml(a.timestamp)}</small></td>
                    </tr>
                `).join('');
            }
        }
    } catch (e) {
        console.error("Admin overview load error", e);
    }
}

async function adminSetVehicleStatus(vehiclePk, newStatus) {
    if (!adminToken) return;
    try {
        const resp = await fetch(`/api/admin/vehicles/${vehiclePk}/status/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${adminToken}` },
            body: JSON.stringify({ status: newStatus })
        });
        const data = await resp.json();
        showToast(data.message || data.error || 'Updated', resp.ok ? 'success' : 'error');
        if (resp.ok) loadAdminOverview();
    } catch (e) {
        showToast('Error updating vehicle status: ' + e, 'error');
    }
}

async function adminCloseEmergency(emergencyId, targetStatus = 'RESOLVED') {
    if (!adminToken) return;
    try {
        const resp = await fetch(`/api/admin/emergencies/${emergencyId}/close/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${adminToken}` },
            body: JSON.stringify({ status: targetStatus, reason: `Closed as ${targetStatus} via Admin Governance console.` })
        });
        const data = await resp.json();
        showToast(data.message || data.error || 'Updated', resp.ok ? 'success' : 'error');
        if (resp.ok) loadAdminOverview();
    } catch (e) {
        showToast('Error closing emergency: ' + e, 'error');
    }
}

async function adminBulkCloseConfirmedTests() {
    if (!adminToken) return;
    const chks = Array.from(document.querySelectorAll('.admin-test-close-chk:checked'));
    const ids = chks.map(el => parseInt(el.value, 10)).filter(n => !Number.isNaN(n));
    if (ids.length === 0) {
        showToast('Select at least one active test emergency checkbox first.', 'warning');
        return;
    }
    try {
        const resp = await fetch('/api/admin/emergencies/bulk-close-test/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${adminToken}` },
            body: JSON.stringify({
                emergency_ids: ids,
                confirm_test_cleanup: true,
                allow_selected_non_e2e: false,
                reason: 'Confirmed test emergency bulk closure from Admin Governance'
            })
        });
        const data = await resp.json();
        showToast(data.message || data.error || 'Bulk closure processed.', resp.ok ? 'success' : 'error');
        loadAdminOverview();
    } catch (e) {
        showToast('Bulk closure error: ' + e, 'error');
    }
}


// ============================================================================
// 8. CHRONOLOGICAL STATUS-HISTORY AUDIT TRAIL
// ============================================================================

async function fetchAndRenderStatusHistory(emergencyId) {
    if (!emergencyId) return;
    const box = document.getElementById('track-status-history-box');
    if (!box) return;

    try {
        const resp = await fetch(`/api/emergency/${emergencyId}/status-history/`);
        if (!resp.ok) return;
        const history = await resp.json();

        if (history.length === 0) {
            box.innerHTML = `<div style="color: var(--text-muted); font-size: 11px;">No status transitions logged yet.</div>`;
            return;
        }

        const badgeClassMap = {
            'SUBMITTED': 'badge-yellow',
            'UNDER_ASSESSMENT': 'badge-yellow',
            'AWAITING_ASSIGNMENT': 'badge-red',
            'VEHICLE_ASSIGNED': 'badge-blue',
            'DISPATCHED': 'badge-blue',
            'EN_ROUTE': 'badge-blue',
            'ARRIVED': 'badge-green',
            'TRANSPORTING_PATIENT': 'badge-blue',
            'COMPLETED': 'badge-green',
            'RESOLVED': 'badge-green',
            'CANCELLED': 'badge-red'
        };

        box.innerHTML = history.map(h => {
            const timeStr = new Date(h.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
            const bClass = badgeClassMap[h.to_status] || 'badge-blue';
            return `
                <div style="display: flex; gap: 8px; align-items: flex-start; font-size: 11px; padding: 4px 6px; border-radius: 4px; background: rgba(255,255,255,0.02); border-left: 2px solid #60a5fa;">
                    <span style="color: var(--text-muted); min-width: 65px;">${timeStr}</span>
                    <span class="badge ${bClass}" style="font-size: 9px; padding: 1px 5px;">${h.to_status.replace(/_/g, ' ')}</span>
                    <span style="color: var(--text-secondary); flex: 1;">${h.comments || `Changed by ${h.changed_by}`}</span>
                </div>
            `;
        }).join('');
    } catch (e) {
        console.warn("Status history fetch error", e);
    }
}


// ============================================================================
// 9. CITIZEN "MY EMERGENCY REQUESTS" LEDGER
// ============================================================================

async function loadCitizenMyRequests() {
    const tbody = document.getElementById('my-requests-tbody');
    const guestBox = document.getElementById('my-requests-guest-box');
    if (!tbody) return;

    if (!citizenToken) {
        if (guestBox) guestBox.style.display = 'block';
    } else {
        if (guestBox) guestBox.style.display = 'none';
    }

    tbody.innerHTML = `<tr><td colspan="10" style="text-align: center; color: var(--text-muted); padding: 18px;">Loading your emergency requests...</td></tr>`;

    const headers = {};
    if (citizenToken) {
        headers['Authorization'] = `Bearer ${citizenToken}`;
    }

    try {
        const resp = await fetch('/api/citizen/my-requests/', { headers });
        if (!resp.ok) {
            tbody.innerHTML = `<tr><td colspan="10" style="text-align: center; color: #f87171; padding: 14px;">Error retrieving emergency records.</td></tr>`;
            return;
        }

        const data = await resp.json();
        if (data.length === 0) {
            tbody.innerHTML = `<tr><td colspan="10" style="text-align: center; color: var(--text-muted); padding: 22px;">No emergency requests submitted yet.</td></tr>`;
            return;
        }

        const pBadgeMap = {
            'CRITICAL': 'badge-red',
            'HIGH': 'badge-yellow',
            'MEDIUM': 'badge-blue',
            'LOW': 'badge-outline'
        };

        tbody.innerHTML = data.map(r => {
            const pBadge = pBadgeMap[r.priority] || 'badge-blue';
            const vText = r.assigned_vehicle ? `<strong>${r.assigned_vehicle.id}</strong> (${r.assigned_vehicle.type})` : '<span style="color: #fbbf24;">Pending</span>';
            const hText = r.assigned_hospital ? r.assigned_hospital.name : '<span style="color: var(--text-muted);">N/A</span>';
            const routeOk = r.route_available !== false;
            const etaText = (routeOk && r.eta_minutes != null && r.eta_minutes > 0) ? `${r.eta_minutes} min` : 'Unavailable';
            const distText = (routeOk && r.distance_km != null && r.distance_km > 0) ? `${r.distance_km} km` : 'Unavailable';
            const statusClass = (r.status === 'COMPLETED' || r.status === 'RESOLVED') ? 'badge-green' : (r.status === 'AWAITING_ASSIGNMENT' ? 'badge-yellow' : 'badge-blue');

            return `
                <tr>
                    <td><strong>${r.request_uid || `EMG-${r.id}`}</strong></td>
                    <td>${r.incident_type_display || r.incident_type}</td>
                    <td><span class="badge ${pBadge}">${r.priority}</span></td>
                    <td>${r.location_name}</td>
                    <td><span class="badge ${statusClass}">${r.status_display || r.status}</span></td>
                    <td>${vText}</td>
                    <td>${hText}</td>
                    <td>${distText} / ${etaText}</td>
                    <td><small style="color: var(--text-muted);">${r.created_at}</small></td>
                    <td>
                        <button class="btn btn-blue" style="padding: 3px 8px; font-size: 11px;" onclick="openCitizenTrackingFromHistory(${r.id})">
                            📍 Track
                        </button>
                    </td>
                </tr>
            `;
        }).join('');

    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="10" style="text-align: center; color: #f87171; padding: 14px;">Connection error: ${e}</td></tr>`;
    }
}

async function openCitizenTrackingFromHistory(emergencyId) {
    try {
        const resp = await fetch(`/api/emergencies/${emergencyId}/tracking/`);
        if (!resp.ok) {
            showToast("Could not load tracking data for this request.", "error");
            return;
        }

        const data = await resp.json();
        currentEmergency = data;
        localStorage.setItem('er_current_emergency', JSON.stringify(data));
        switchCitizenView('view-citizen-tracking');
        showToast(`Tracking emergency ${data.request_uid || emergencyId}`, "info");
    } catch (e) {
        showToast("Error opening tracking: " + e, "error");
    }
}


// ============================================================================
// 10. OPERATOR PORTAL (COMMAND CENTER & DISPATCH SUPERVISION)
// ============================================================================

async function submitOperatorLogin() {
    const email = document.getElementById('operator-login-email').value.trim();
    const pwd = document.getElementById('operator-login-pwd').value.trim();
    const errEl = document.getElementById('operator-login-err');
    errEl.style.display = 'none';

    try {
        const resp = await fetch('/api/auth/login-admin/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: email, password: pwd })
        });
        const data = await resp.json();

        if (!resp.ok) {
            errEl.style.display = 'block';
            errEl.innerText = data.error || "Operator authentication failed.";
            return;
        }

        operatorToken = data.token;
        adminToken = data.token;
        localStorage.setItem('er_operator_token', operatorToken);
        localStorage.setItem('er_admin_token', adminToken);

        document.getElementById('operator-login-box').style.display = 'none';
        document.getElementById('operator-dashboard-view').style.display = 'block';
        showToast("Operator command center authenticated.", "success");
        loadOperatorDashboard();
    } catch (e) {
        errEl.style.display = 'block';
        errEl.innerText = "Connection error: " + e;
    }
}

function logoutOperator() {
    if (operatorLivePollInterval) {
        clearInterval(operatorLivePollInterval);
        operatorLivePollInterval = null;
    }
    operatorToken = null;
    localStorage.removeItem('er_operator_token');
    const opView = document.getElementById('operator-dashboard-view');
    if (opView) opView.style.display = 'none';
    const opBox = document.getElementById('operator-login-box');
    if (opBox) opBox.style.display = 'block';
    showToast("Operator logged out.", "info");
}

function renderOperatorLiveMap(vehicles, requests) {
    const mapEl = document.getElementById('map-operator-live');
    if (!mapEl) return;

    const defaultCenter = [28.4615, 77.4945];
    if (!operatorLiveMap) {
        operatorLiveMap = L.map('map-operator-live').setView(defaultCenter, 13);
        L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {
            attribution: '&copy; Esri &mdash; OpenStreetMap contributors',
            maxZoom: 19
        }).addTo(operatorLiveMap);
        operatorLiveLayerGroup = L.layerGroup().addTo(operatorLiveMap);
    }

    if (operatorLiveLayerGroup) {
        operatorLiveLayerGroup.clearLayers();
    }

    const bounds = L.latLngBounds([]);
    let plottedCount = 0;

    (vehicles || []).forEach(v => {
        const lat = Number(v.latitude != null ? v.latitude : (Array.isArray(v.coords) ? v.coords[0] : NaN));
        const lon = Number(v.longitude != null ? v.longitude : (Array.isArray(v.coords) ? v.coords[1] : NaN));
        if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;

        const color = v.status === 'AVAILABLE' ? '#34d399' : (v.status === 'DISPATCHED' || v.status === 'EN_ROUTE' || v.status === 'BUSY' ? '#38bdf8' : '#fbbf24');
        const gpsBadge = v.live_gps_active ? '📡 Live Driver GPS' : 'Recorded DB Position';
        const accStr = v.location_accuracy_m != null ? ` (±${Math.round(v.location_accuracy_m)}m)` : '';
        const updatedStr = v.location_updated_at ? new Date(v.location_updated_at).toLocaleTimeString() : 'Not streamed yet';
        const spdStr = v.current_speed_kmh != null ? `${Number(v.current_speed_kmh).toFixed(1)} km/h` : '0.0 km/h';

        L.circleMarker([lat, lon], {
            radius: 9,
            fillColor: color,
            color: '#ffffff',
            weight: 2,
            fillOpacity: 0.95
        }).bindPopup(
            `<b>${escapeHtml(v.vehicle_id)}</b> (${escapeHtml(v.type)})<br>` +
            `Status: <b>${escapeHtml(v.status)}</b><br>` +
            `Driver: ${escapeHtml(v.driver_name || 'N/A')}<br>` +
            `Telemetry: ${gpsBadge}${accStr}<br>` +
            `Speed: ${spdStr} • Updated: ${escapeHtml(updatedStr)}`
        ).addTo(operatorLiveLayerGroup);

        bounds.extend([lat, lon]);
        plottedCount++;
    });

    (requests || []).forEach(r => {
        if (['COMPLETED', 'CANCELLED', 'RESOLVED'].includes(r.status)) return;
        const lat = Number(r.latitude);
        const lon = Number(r.longitude);
        if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;

        const unitTxt = r.assigned_vehicle ? escapeHtml(r.assigned_vehicle.id) : 'Awaiting Unit';
        L.circleMarker([lat, lon], {
            radius: 8,
            fillColor: '#ef4444',
            color: '#ffffff',
            weight: 2,
            fillOpacity: 0.9
        }).bindPopup(
            `🚨 <b>${escapeHtml(r.request_uid || 'Emergency')}</b> (${escapeHtml(r.priority)})<br>` +
            `${escapeHtml(r.incident_type_display || r.incident_type)} • ${escapeHtml(r.location_name || '')}<br>` +
            `Status: ${escapeHtml(r.status_display || r.status)} • Unit: ${unitTxt}`
        ).addTo(operatorLiveLayerGroup);

        bounds.extend([lat, lon]);
        plottedCount++;
    });

    setTimeout(() => {
        if (!operatorLiveMap) return;
        operatorLiveMap.invalidateSize();
        if (!operatorLiveMapFitted && plottedCount > 0 && bounds.isValid()) {
            operatorLiveMap.fitBounds(bounds, { padding: [40, 40], maxZoom: 15 });
            operatorLiveMapFitted = true;
        }
    }, 120);
}

async function loadOperatorDashboard() {
    if (!operatorToken && !adminToken) {
        logoutOperator();
        return;
    }

    const detailView = document.getElementById('operator-incident-detail-view');
    const dashView = document.getElementById('operator-dashboard-view');
    if (detailView) detailView.style.display = 'none';
    if (dashView) dashView.style.display = 'block';

    const token = operatorToken || adminToken;
    const pFilter = document.getElementById('op-filter-priority') ? document.getElementById('op-filter-priority').value : '';
    const cFilter = document.getElementById('op-filter-category') ? document.getElementById('op-filter-category').value : '';
    const sFilter = document.getElementById('op-filter-status') ? document.getElementById('op-filter-status').value : '';

    const queryParams = new URLSearchParams();
    if (pFilter) queryParams.append('priority', pFilter);
    if (cFilter) queryParams.append('category', cFilter);
    if (sFilter) queryParams.append('status', sFilter);

    const headers = { 'Authorization': `Bearer ${token}` };

    try {
        const resp = await fetch(`/api/operator/dashboard-stats/?${queryParams.toString()}`, { headers });
        if (resp.status === 401 || resp.status === 403) {
            logoutOperator();
            return;
        }

        const data = await resp.json();

        // 1. Update KPI Counters
        const kpis = data.kpis || {};
        if (document.getElementById('op-kpi-total')) document.getElementById('op-kpi-total').innerText = kpis.total_requests || 0;
        if (document.getElementById('op-kpi-critical')) document.getElementById('op-kpi-critical').innerText = kpis.critical_high_count || 0;
        if (document.getElementById('op-kpi-pending')) document.getElementById('op-kpi-pending').innerText = kpis.pending_count || 0;
        if (document.getElementById('op-kpi-active')) document.getElementById('op-kpi-active').innerText = kpis.active_emergencies || 0;
        if (document.getElementById('op-kpi-avail')) document.getElementById('op-kpi-avail').innerText = kpis.available_vehicles || 0;
        if (document.getElementById('op-kpi-assigned')) document.getElementById('op-kpi-assigned').innerText = kpis.assigned_vehicles || 0;
        if (document.getElementById('op-kpi-completed')) document.getElementById('op-kpi-completed').innerText = kpis.completed_emergencies || 0;

        // 1a. Live Traffic Provider Badge & Live Fleet GPS Map
        const trafficBadge = document.getElementById('op-traffic-status-badge');
        if (trafficBadge) {
            const ts = data.traffic_status || {};
            if (ts.live_traffic_available) {
                trafficBadge.className = 'badge badge-green';
                trafficBadge.innerText = `Live Traffic: Active (${ts.provider || 'API'})`;
            } else {
                trafficBadge.className = 'badge badge-amber';
                trafficBadge.innerText = 'Live Traffic: Unavailable (OSM Free-Flow)';
                trafficBadge.title = ts.message || 'Configure LIVE_TRAFFIC_API_KEY to enable external live traffic feeds.';
            }
        }
        renderOperatorLiveMap(data.vehicles || [], data.requests || []);
        if (!operatorLivePollInterval && activePortal === 'OPERATOR') {
            operatorLivePollInterval = setInterval(() => {
                const det = document.getElementById('operator-incident-detail-view');
                const detOpen = det && det.style.display !== 'none';
                if (activePortal === 'OPERATOR' && (operatorToken || adminToken) && !detOpen) {
                    loadOperatorDashboard();
                }
            }, 5000);
        }

        // 1b. Render Grouped Common Incident Cards
        const commonGrid = document.getElementById('op-common-incidents-grid');
        if (commonGrid) {
            const commonIncs = data.common_incidents || [];
            if (commonIncs.length === 0) {
                commonGrid.innerHTML = `<div style="color: var(--text-muted); font-size: 12px; padding: 8px;">No same-location grouped common incidents detected yet.</div>`;
            } else {
                commonGrid.innerHTML = commonIncs.map(inc => {
                    const isConfirmed = inc.status === 'CONFIRMED';
                    const sevClass = inc.severity === 'CRITICAL' ? 'badge-red' : (inc.severity === 'HIGH' ? 'badge-amber' : 'badge-blue');
                    const statusBadge = isConfirmed
                        ? '<span class="badge badge-green">CONFIRMED</span>'
                        : '<span class="badge badge-amber">PENDING REVIEW</span>';
                    const mediaIndicator = inc.evidence_count > 0
                        ? `<span class="badge badge-blue">📷 ${inc.image_count} • 🎥 ${inc.video_count}</span>`
                        : `<span style="font-size: 10px; color: var(--text-muted);">No Media</span>`;

                    return `
                        <div class="common-incident-card ${isConfirmed ? 'status-confirmed' : ''}">
                            <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 6px;">
                                <div>
                                    <strong style="font-size: 13px; color: var(--text-primary);">${escapeHtml(inc.common_incident_id)}</strong>
                                    <div style="font-size: 11px; color: var(--text-secondary);">${escapeHtml(inc.incident_type)} • ${escapeHtml(inc.location_name || 'Unknown Location')}</div>
                                </div>
                                ${statusBadge}
                            </div>
                            <div style="display: flex; gap: 6px; flex-wrap: wrap; align-items: center;">
                                <span class="badge ${sevClass}">${escapeHtml(inc.severity)}</span>
                                <span class="badge badge-green">👥 ${inc.report_count} Reports</span>
                                ${mediaIndicator}
                            </div>
                            <div style="font-size: 11px; color: var(--text-secondary); line-height: 1.4;">
                                ${escapeHtml(inc.grouping_reason || 'Related reports grouped by location, type, time, and details.')}
                            </div>
                            <div style="display: flex; gap: 6px; flex-wrap: wrap; margin-top: 2px;">
                                <button type="button" class="btn btn-blue" style="flex: 1; padding: 5px 8px; font-size: 11px;" onclick="openCommonIncidentDetail(${inc.id})">🖼️ Evidence Gallery</button>
                                ${!isConfirmed ? `<button type="button" class="btn btn-green" style="padding: 5px 8px; font-size: 11px;" onclick="operatorCommonIncidentAction(${inc.id}, 'CONFIRM')">✓ Confirm</button>` : ''}
                                <button type="button" class="btn btn-outline" style="padding: 5px 8px; font-size: 11px; color: #f87171;" onclick="operatorCommonIncidentAction(${inc.id}, 'REJECT')">✕ Reject</button>
                            </div>
                        </div>
                    `;
                }).join('');
            }
        }

        // 2. Render Incident Clusters
        const clustersTbody = document.getElementById('op-clusters-tbody');
        if (clustersTbody) {
            const clusters = data.clusters || [];
            if (clusters.length === 0) {
                clustersTbody.innerHTML = `<tr><td colspan="8" style="text-align: center; color: var(--text-muted); padding: 12px;">No active proximity clusters detected.</td></tr>`;
            } else {
                clustersTbody.innerHTML = clusters.map(c => `
                    <tr>
                        <td><strong>${c.cluster_code}</strong></td>
                        <td>${c.incident_type}</td>
                        <td><code>[${c.centroid[0].toFixed(4)}, ${c.centroid[1].toFixed(4)}]</code></td>
                        <td><strong style="color: #f87171;">${c.total_affected} persons</strong></td>
                        <td><span class="badge ${c.aggregate_severity === 'CRITICAL' ? 'badge-red' : 'badge-yellow'}">${c.aggregate_severity}</span></td>
                        <td>${c.emergency_count} calls</td>
                        <td>${c.is_verified ? '<span class="badge badge-green">VERIFIED</span>' : '<span class="badge badge-yellow">UNCONFIRMED</span>'}</td>
                        <td>
                            <div style="display: flex; gap: 4px;">
                                ${!c.is_verified ? `<button class="btn btn-green" style="padding: 2px 6px; font-size: 10px;" onclick="operatorVerifyCluster(${c.id})">✓ Verify</button>` : ''}
                                <button class="btn btn-blue" style="padding: 2px 6px; font-size: 10px;" onclick="operatorDispatchClusterUnit(${c.id})">+ Dispatch Unit</button>
                            </div>
                        </td>
                    </tr>
                `).join('');
            }
        }

        // 3. Render Requests Ledger Table
        const reqsTbody = document.getElementById('op-requests-tbody');
        if (reqsTbody) {
            const reqs = data.requests || [];
            if (reqs.length === 0) {
                reqsTbody.innerHTML = `<tr><td colspan="12" style="text-align: center; color: var(--text-muted); padding: 18px;">No emergency requests match current filters.</td></tr>`;
            } else {
                const pBadgeMap = {
                    'CRITICAL': 'badge-red',
                    'HIGH': 'badge-yellow',
                    'MEDIUM': 'badge-blue',
                    'LOW': 'badge-outline'
                };

                reqsTbody.innerHTML = reqs.map(r => {
                    const pClass = pBadgeMap[r.priority] || 'badge-blue';
                    const effClass = pBadgeMap[r.effective_priority] || pClass;
                    const vText = r.assigned_vehicle ? `<strong>${r.assigned_vehicle.id}</strong> (${r.assigned_vehicle.type})` : '<span style="color: #ef4444; font-weight: 700;">Awaiting Assignment</span>';
                    const hText = r.assigned_hospital ? r.assigned_hospital.name : '<span style="color: var(--text-muted);">None</span>';
                    const condText = r.patient_condition ? `${r.patient_condition.replace(/_/g, ' ')} (${r.people_affected} affected)` : `${r.people_affected || 1} victim(s)`;

                    const groupHtml = r.common_incident_id && r.common_incident_pk
                        ? `<button type="button" class="badge badge-blue" style="cursor:pointer; border:none;" onclick="openCommonIncidentDetail(${r.common_incident_pk})">${escapeHtml(r.common_incident_id)}</button>`
                        : '<span style="font-size:10px; color: var(--text-muted);">Standalone</span>';
                    const mediaHtml = (r.evidence_count && r.evidence_count > 0)
                        ? `<div style="font-size:10px; color:#34d399; margin-top:2px;">📷 ${r.image_count || 0} • 🎥 ${r.video_count || 0}</div>`
                        : '';

                    let dynamicUrgency = `Score: ${r.auto_severity_score || '—'}`;
                    if (r.waiting_minutes !== undefined && r.waiting_minutes > 0 && r.status === 'AWAITING_ASSIGNMENT') {
                        dynamicUrgency = `<span class="badge ${effClass}">Aging: +${r.waiting_minutes}m (Eff: ${r.effective_score})</span>`;
                    }

                    const isClosedRow = ['COMPLETED', 'CANCELLED', 'RESOLVED'].includes(r.status);
                    return `
                        <tr>
                            <td><strong>${r.request_uid || `EMG-${r.id}`}</strong></td>
                            <td>${r.incident_type_display || r.incident_type}</td>
                            <td>
                                <span class="badge ${pClass}">${r.priority}</span>
                                ${r.priority_override ? '<br><small style="color: #fbbf24;">(Overridden)</small>' : ''}
                            </td>
                            <td>${dynamicUrgency}</td>
                            <td>${escapeHtml(r.location_name)}</td>
                            <td>${groupHtml}${mediaHtml}</td>
                            <td><small>${escapeHtml(condText)}</small></td>
                            <td><span class="badge ${isClosedRow ? 'badge-green' : (r.status === 'AWAITING_ASSIGNMENT' ? 'badge-red' : 'badge-blue')}">${r.status_display || r.status}</span></td>
                            <td>${vText}</td>
                            <td>${escapeHtml(hText)}</td>
                            <td><small style="color: var(--text-muted);">${r.created_at}</small></td>
                            <td>
                                <div style="display: flex; gap: 4px; flex-wrap: wrap;">
                                    <button class="btn btn-outline" style="padding: 2px 6px; font-size: 10px;" title="View Full Emergency Details" onclick="openOpEmergencyDetailModal(${r.id})">👁️ Details</button>
                                    ${!isClosedRow ? `<button class="btn btn-outline" style="padding: 2px 6px; font-size: 10px;" title="Override Priority" onclick="openOpOverrideModal(${r.id}, '${r.priority}')">⚡ Priority</button>` : ''}
                                    ${!isClosedRow ? `<button class="btn btn-blue" style="padding: 2px 6px; font-size: 10px;" title="Reassign Vehicle" onclick="openOpReassignModal(${r.id})">🚑 Vehicle</button>` : ''}
                                    ${!isClosedRow ? `<button class="btn btn-green" style="padding: 2px 6px; font-size: 10px;" title="Designate Hospital" onclick="openOpHospitalModal(${r.id})">🏥 Hospital</button>` : ''}
                                    ${!isClosedRow ? `<button class="btn btn-amber" style="padding: 2px 6px; font-size: 10px;" title="Complete & Release Vehicle" onclick="submitOpEmergencyTransition(${r.id}, 'COMPLETED')">✅ Close</button>` : ''}
                                </div>
                            </td>
                        </tr>
                    `;
                }).join('');
            }
        }

    } catch (e) {
        console.error("Operator dashboard load error", e);
    }
}

let currentCommonIncidentId = null;
let commonIncidentMap = null;
let commonIncidentLayers = [];
let commonIncidentBlobUrls = [];

function revokeCommonIncidentBlobs() {
    for (const u of commonIncidentBlobUrls) {
        try { URL.revokeObjectURL(u); } catch (e) {}
    }
    commonIncidentBlobUrls = [];
}

async function openCommonIncidentDetail(incId) {
    const token = operatorToken || adminToken;
    if (!token) {
        logoutOperator();
        return;
    }

    try {
        const resp = await fetch(`/api/operator/common-incidents/${incId}/`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        if (resp.status === 401 || resp.status === 403) {
            logoutOperator();
            return;
        }
        const inc = await resp.json();
        if (!resp.ok) {
            showToast(inc.error || "Unable to load common incident details.", "error");
            return;
        }

        currentCommonIncidentId = inc.id;
        document.getElementById('operator-dashboard-view').style.display = 'none';
        document.getElementById('operator-incident-detail-view').style.display = 'block';

        document.getElementById('inc-detail-title').innerText = inc.common_incident_id;
        const stBadge = document.getElementById('inc-detail-status-badge');
        stBadge.innerText = inc.status_display || inc.status;
        stBadge.className = `badge ${inc.status === 'CONFIRMED' ? 'badge-green' : (inc.status === 'REJECTED' ? 'badge-red' : 'badge-amber')}`;

        const sevBadge = document.getElementById('inc-detail-severity-badge');
        sevBadge.innerText = inc.severity;
        sevBadge.className = `badge ${inc.severity === 'CRITICAL' ? 'badge-red' : (inc.severity === 'HIGH' ? 'badge-amber' : 'badge-blue')}`;

        document.getElementById('inc-detail-type-badge').innerText = inc.incident_type;
        document.getElementById('inc-detail-report-count-badge').innerText = `${inc.report_count} User Report(s)`;
        document.getElementById('inc-detail-reason').innerText = inc.grouping_reason || 'Grouped by proximity, type, time, and incident details.';
        document.getElementById('inc-detail-coords').innerText = `[${Number(inc.centroid_lat).toFixed(5)}, ${Number(inc.centroid_lon).toFixed(5)}] (±${inc.proximity_radius_meters}m)`;

        document.getElementById('inc-edit-location').value = inc.location_name || '';
        document.getElementById('inc-edit-severity').value = inc.severity || 'HIGH';
        document.getElementById('inc-edit-notes').value = inc.operator_notes || '';
        document.getElementById('inc-detail-affected').value = `${inc.total_affected || 1} person(s)`;

        // Render Related Individual Reports
        const repTbody = document.getElementById('inc-detail-reports-tbody');
        const reports = inc.reports || [];
        if (reports.length === 0) {
            repTbody.innerHTML = `<tr><td colspan="8" style="text-align:center; color:var(--text-muted); padding:14px;">No linked reports remain in this group.</td></tr>`;
        } else {
            repTbody.innerHTML = reports.map(r => `
                <tr>
                    <td><strong>${escapeHtml(r.request_uid)}</strong><br><small style="color:var(--text-muted);">${escapeHtml(r.status_display)}</small></td>
                    <td><strong>${escapeHtml(r.reporter_reference)}</strong><br><small style="color:#60a5fa;">${escapeHtml(r.contact_number || '—')}</small></td>
                    <td><small>${escapeHtml(r.created_at)}</small></td>
                    <td><span class="badge ${r.priority === 'CRITICAL' ? 'badge-red' : 'badge-amber'}">${escapeHtml(r.priority)}</span><br><small>${escapeHtml((r.patient_condition || 'Unspecified').replace(/_/g, ' '))}</small></td>
                    <td>${escapeHtml(r.location_name)}<br><small><code>${Number(r.latitude).toFixed(4)}, ${Number(r.longitude).toFixed(4)}</code></small></td>
                    <td><small>${escapeHtml(r.description || '—')}${r.evidence_notes ? '<br><em>Notes: ' + escapeHtml(r.evidence_notes) + '</em>' : ''}</small></td>
                    <td><span class="badge badge-blue">${r.evidence_count || 0} file(s)</span></td>
                    <td>
                        <button type="button" class="btn btn-outline" style="padding:3px 7px; font-size:10px; color:#f87171;" onclick="separateReportFromIncident(${inc.id}, ${r.id}, '${escapeHtml(r.request_uid)}')">
                            🔀 Separate
                        </button>
                    </td>
                </tr>
            `).join('');
        }

        // Render Evidence Gallery & securely stream authenticated media blobs
        revokeCommonIncidentBlobs();
        const evGrid = document.getElementById('inc-detail-evidence-grid');
        const allEv = inc.all_evidence || [];
        document.getElementById('inc-detail-evidence-count-badge').innerText = `${allEv.length} Media File(s) (📷 ${inc.image_count || 0} • 🎥 ${inc.video_count || 0})`;

        if (allEv.length === 0) {
            evGrid.innerHTML = `<div style="color: var(--text-muted); font-size: 12px; padding: 8px;">No photos or videos uploaded across the linked reports.</div>`;
        } else {
            evGrid.innerHTML = allEv.map(ev => `
                <div class="gallery-media-card">
                    <div id="gallery-media-slot-${ev.id}" style="height:165px; display:flex; align-items:center; justify-content:center; background:#090e1c; color:var(--text-muted); font-size:11px;">
                        Loading ${ev.media_type === 'VIDEO' ? 'video' : 'image'}...
                    </div>
                    <div class="gallery-media-body">
                        <div style="display:flex; justify-content:space-between; align-items:center; gap:4px;">
                            <strong style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${escapeHtml(ev.original_filename)}">${escapeHtml(ev.original_filename)}</strong>
                            <span class="badge ${ev.media_type === 'VIDEO' ? 'badge-amber' : 'badge-blue'}">${ev.media_type}</span>
                        </div>
                        <div style="color:var(--text-secondary);">Report: <strong>${escapeHtml(ev.request_uid)}</strong> • ${formatFileSize(ev.file_size_bytes)}</div>
                        <div style="color:var(--text-secondary);">Uploader: <strong>${escapeHtml(ev.uploader_reference)}</strong></div>
                        <div style="color:var(--text-muted); font-size:10px;">Submitted: ${escapeHtml(ev.report_submitted_at || ev.uploaded_at)}</div>
                        <button type="button" class="btn btn-blue" style="margin-top:4px; padding:4px 8px; font-size:11px; width:100%;" onclick="downloadEvidenceFile(${ev.id}, '${escapeHtml(ev.original_filename)}')">
                            ⬇️ Download Original
                        </button>
                    </div>
                </div>
            `).join('');

            // Stream each protected media resource using Authorization Bearer header
            for (const ev of allEv) {
                loadProtectedEvidenceSlot(ev, token);
            }
        }

        // Render Common Incident Map
        initCommonIncidentMap(inc, reports);

    } catch (e) {
        showToast("Error loading common incident gallery: " + e, "error");
    }
}

async function loadProtectedEvidenceSlot(ev, token) {
    const slot = document.getElementById(`gallery-media-slot-${ev.id}`);
    if (!slot) return;
    try {
        const resp = await fetch(ev.file_url, {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        if (!resp.ok) {
            slot.innerText = 'Access denied or file unavailable';
            return;
        }
        const blob = await resp.blob();
        const blobUrl = URL.createObjectURL(blob);
        commonIncidentBlobUrls.push(blobUrl);

        if (ev.media_type === 'VIDEO') {
            slot.innerHTML = `<video src="${blobUrl}" controls preload="metadata" class="gallery-media-preview" style="cursor:default;"></video>`;
        } else {
            const cap = `${ev.original_filename} (${ev.request_uid} - ${ev.uploader_reference})`;
            slot.innerHTML = `<img src="${blobUrl}" alt="${escapeHtml(ev.original_filename)}" class="gallery-media-preview" onclick="openMediaLightbox('${blobUrl}', '${escapeHtml(cap)}')" />`;
        }
    } catch (e) {
        slot.innerText = 'Failed to load media';
    }
}

async function downloadEvidenceFile(evId, filename) {
    const token = operatorToken || adminToken;
    if (!token) return;
    try {
        const resp = await fetch(`/api/evidence/${evId}/file/?download=1`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        if (!resp.ok) {
            showToast("Failed to download evidence file (unauthorized or missing).", "error");
            return;
        }
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename || `evidence_${evId}`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
        showToast("Download error: " + e, "error");
    }
}

function openMediaLightbox(blobUrl, caption) {
    const modal = document.getElementById('modal-media-lightbox');
    const img = document.getElementById('lightbox-img');
    const cap = document.getElementById('lightbox-caption');
    if (img) img.src = blobUrl;
    if (cap) cap.innerText = caption || 'Evidence Preview';
    if (modal) modal.classList.add('active');
}

function closeMediaLightbox() {
    const modal = document.getElementById('modal-media-lightbox');
    const img = document.getElementById('lightbox-img');
    if (img) img.removeAttribute('src');
    if (modal) modal.classList.remove('active');
}

function initCommonIncidentMap(inc, reports) {
    const mapEl = document.getElementById('map-common-incident');
    if (!mapEl) return;

    const center = [Number(inc.centroid_lat), Number(inc.centroid_lon)];
    if (!commonIncidentMap) {
        commonIncidentMap = L.map('map-common-incident').setView(center, 16);
        L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {
            attribution: '&copy; Esri &mdash; OpenStreetMap contributors',
            maxZoom: 19
        }).addTo(commonIncidentMap);
    }

    for (const layer of commonIncidentLayers) {
        commonIncidentMap.removeLayer(layer);
    }
    commonIncidentLayers = [];

    const radiusCircle = L.circle(center, {
        radius: inc.proximity_radius_meters || 100,
        color: '#f59e0b',
        fillColor: '#f59e0b',
        fillOpacity: 0.12,
        weight: 2
    }).addTo(commonIncidentMap).bindPopup(`<b>${escapeHtml(inc.common_incident_id)}</b><br>Grouping Radius: ${inc.proximity_radius_meters || 100}m`);
    commonIncidentLayers.push(radiusCircle);

    for (const r of reports) {
        const marker = L.circleMarker([Number(r.latitude), Number(r.longitude)], {
            radius: 8,
            fillColor: '#ef4444',
            color: '#ffffff',
            weight: 2,
            fillOpacity: 1
        }).addTo(commonIncidentMap).bindPopup(`<b>${escapeHtml(r.request_uid)}</b><br>${escapeHtml(r.reporter_reference)}<br>${escapeHtml(r.location_name)}`);
        commonIncidentLayers.push(marker);
    }

    setTimeout(() => {
        if (!commonIncidentMap) return;
        commonIncidentMap.invalidateSize();
        commonIncidentMap.setView(center, 16);
    }, 150);
}

function closeCommonIncidentDetail() {
    revokeCommonIncidentBlobs();
    currentCommonIncidentId = null;
    document.getElementById('operator-incident-detail-view').style.display = 'none';
    document.getElementById('operator-dashboard-view').style.display = 'block';
    loadOperatorDashboard();
}

async function operatorCommonIncidentAction(incId, action, extraPayload = {}) {
    const token = operatorToken || adminToken;
    if (!token) {
        logoutOperator();
        return;
    }
    try {
        const resp = await fetch(`/api/operator/common-incidents/${incId}/action/`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${token}`
            },
            body: JSON.stringify(Object.assign({ action: action }, extraPayload))
        });
        const data = await resp.json();
        if (!resp.ok) {
            showToast(data.error || `Action ${action} failed.`, 'error');
            return;
        }
        showToast(data.message || 'Incident updated.', 'success');

        if (currentCommonIncidentId === incId) {
            if (action === 'REJECT' || (action === 'SEPARATE_REPORT' && data.status === 'REJECTED')) {
                closeCommonIncidentDetail();
            } else {
                openCommonIncidentDetail(incId);
            }
        } else {
            loadOperatorDashboard();
        }
    } catch (e) {
        showToast("Incident action error: " + e, "error");
    }
}

function confirmCurrentCommonIncident() {
    if (!currentCommonIncidentId) return;
    const notes = document.getElementById('inc-edit-notes') ? document.getElementById('inc-edit-notes').value.trim() : '';
    operatorCommonIncidentAction(currentCommonIncidentId, 'CONFIRM', { operator_notes: notes });
}

function rejectCurrentCommonIncident() {
    if (!currentCommonIncidentId) return;
    const notes = document.getElementById('inc-edit-notes') ? document.getElementById('inc-edit-notes').value.trim() : '';
    operatorCommonIncidentAction(currentCommonIncidentId, 'REJECT', { operator_notes: notes });
}

function saveCurrentCommonIncidentInfo() {
    if (!currentCommonIncidentId) return;
    const loc = document.getElementById('inc-edit-location').value.trim();
    const sev = document.getElementById('inc-edit-severity').value;
    const notes = document.getElementById('inc-edit-notes').value.trim();
    operatorCommonIncidentAction(currentCommonIncidentId, 'UPDATE_INFO', {
        location_name: loc,
        severity: sev,
        operator_notes: notes
    });
}

function separateReportFromIncident(incId, emergencyId, uid) {
    operatorCommonIncidentAction(incId, 'SEPARATE_REPORT', {
        emergency_id: emergencyId,
        notes: `Separated report ${uid} by operator.`
    });
}

async function operatorVerifyCluster(clusterId) {
    const token = operatorToken || adminToken;
    try {
        const resp = await fetch('/api/operator/cluster-action/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ cluster_id: clusterId, action: 'VERIFY' })
        });
        const res = await resp.json();
        showToast(res.message || "Cluster verified.", "success");
        loadOperatorDashboard();
    } catch (e) {
        showToast("Error verifying cluster: " + e, "error");
    }
}

async function operatorDispatchClusterUnit(clusterId) {
    const token = operatorToken || adminToken;
    try {
        const resp = await fetch('/api/operator/cluster-action/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ cluster_id: clusterId, action: 'DISPATCH_ADDITIONAL' })
        });
        const res = await resp.json();
        if (resp.ok) {
            showToast(res.message || "Additional unit dispatched.", "success");
        } else {
            showToast(res.error || "Dispatch failed.", "error");
        }
        loadOperatorDashboard();
    } catch (e) {
        showToast("Dispatch error: " + e, "error");
    }
}

function openOpOverrideModal(reqId, currentPriority) {
    document.getElementById('op-override-id').value = reqId;
    if (document.getElementById('op-override-newpriority')) {
        document.getElementById('op-override-newpriority').value = currentPriority || 'CRITICAL';
    }
    document.getElementById('op-override-reason').value = '';
    document.getElementById('modal-op-override').classList.add('active');
}

function closeOpOverrideModal() {
    document.getElementById('modal-op-override').classList.remove('active');
}

async function submitOpPriorityOverride() {
    const token = operatorToken || adminToken;
    const emgId = document.getElementById('op-override-id').value;
    const newPriority = document.getElementById('op-override-newpriority').value;
    const reason = document.getElementById('op-override-reason').value.trim();

    if (!reason) {
        showToast("A mandatory justification reason must be provided for priority override.", "warning");
        return;
    }

    try {
        const resp = await fetch('/api/operator/override-priority/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({
                emergency_id: emgId,
                new_priority: newPriority,
                override_reason: reason
            })
        });
        const res = await resp.json();

        if (resp.ok) {
            showToast(res.message, "success");
            closeOpOverrideModal();
            loadOperatorDashboard();
        } else {
            showToast(res.error || "Override failed.", "error");
        }
    } catch (e) {
        showToast("Error: " + e, "error");
    }
}

async function openOpEmergencyDetailModal(emgId) {
    const token = operatorToken || adminToken;
    if (!token) return;
    const modal = document.getElementById('modal-op-emergency-detail');
    const titleEl = document.getElementById('op-detail-title');
    const bodyEl = document.getElementById('op-detail-body');
    const actionsEl = document.getElementById('op-detail-actions');
    if (!modal || !bodyEl) return;

    titleEl.innerText = `Emergency #${emgId} Details`;
    bodyEl.innerHTML = 'Loading full emergency dossier from PostgreSQL...';
    actionsEl.innerHTML = '';
    modal.classList.add('active');

    try {
        const resp = await fetch(`/api/operator/emergencies/${emgId}/`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        const d = await resp.json();
        if (!resp.ok) {
            bodyEl.innerHTML = `<div style="color:#f87171;">${escapeHtml(d.error || 'Failed to load emergency details.')}</div>`;
            return;
        }

        titleEl.innerText = `${d.request_uid} • ${d.incident_type_display}`;
        const vTxt = d.assigned_vehicle
            ? `${escapeHtml(d.assigned_vehicle.vehicle_id)} (${escapeHtml(d.assigned_vehicle.driver_name)}, ${escapeHtml(d.assigned_vehicle.status)})`
            : 'Not Assigned';
        const hTxt = d.assigned_hospital ? escapeHtml(d.assigned_hospital.name) : 'None';
        const rTxt = (d.route && d.route.route_available)
            ? `${d.route.distance_km} km • ${d.route.eta_minutes} min (Traffic: ${escapeHtml(d.route.traffic_condition)})`
            : 'Unavailable (outside Greater Noida OSM road graph)';
        const historyHtml = (d.status_history || []).length
            ? d.status_history.map(s => `<div style="font-size:11px; color:var(--text-secondary);">• <strong>${escapeHtml(s.from_status)} → ${escapeHtml(s.to_status)}</strong> (${escapeHtml(s.changed_by)}) — ${escapeHtml(s.comments || '')} <small>[${escapeHtml(s.timestamp)}]</small></div>`).join('')
            : '<div style="font-size:11px; color:var(--text-muted);">No transition history recorded yet.</div>';

        bodyEl.innerHTML = `
            <div style="background:rgba(255,255,255,0.03); border:1px solid var(--border-color); border-radius:6px; padding:10px; margin-bottom:10px;">
                <div><strong>Status:</strong> <span class="badge ${d.is_terminal ? 'badge-green' : 'badge-blue'}">${escapeHtml(d.status_display || d.status)}</span> &nbsp; <strong>Priority:</strong> <span class="badge badge-red">${escapeHtml(d.priority)}</span></div>
                <div><strong>Caller:</strong> ${escapeHtml(d.citizen_name)} • <strong>Phone:</strong> ${escapeHtml(d.contact_number || '—')}</div>
                <div><strong>Location:</strong> ${escapeHtml(d.location_name)} (<code>${Number(d.latitude).toFixed(4)}, ${Number(d.longitude).toFixed(4)}</code>)</div>
                <div><strong>Condition / Affected:</strong> ${escapeHtml(d.patient_condition || 'Unspecified')} • ${d.people_affected} person(s)</div>
                <div><strong>Description / Notes:</strong> ${escapeHtml(d.description || '—')} ${d.evidence_notes ? ' / ' + escapeHtml(d.evidence_notes) : ''}</div>
                <div><strong>Assigned Unit:</strong> ${vTxt}</div>
                <div><strong>Hospital:</strong> ${hTxt}</div>
                <div><strong>Route Metrics:</strong> ${rTxt}</div>
            </div>
            <div>
                <strong style="display:block; margin-bottom:4px;">Status Audit Trail:</strong>
                <div style="max-height:130px; overflow-y:auto;">${historyHtml}</div>
            </div>
        `;

        if (!d.is_terminal) {
            actionsEl.innerHTML = `
                <button type="button" class="btn btn-blue" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'EN_ROUTE')">🚐 Mark En Route</button>
                <button type="button" class="btn btn-green" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'ARRIVED')">📍 Mark Arrived</button>
                <button type="button" class="btn btn-green" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'COMPLETED')">✅ Complete & Release Unit</button>
                <button type="button" class="btn btn-amber" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'RESOLVED')">🗂️ Close as Resolved</button>
            `;
        } else {
            actionsEl.innerHTML = `<span style="font-size:11px; color:var(--text-muted);">This emergency is closed (${escapeHtml(d.status)}). Audit trail preserved.</span>`;
        }
    } catch (e) {
        bodyEl.innerHTML = `<div style="color:#f87171;">Error loading details: ${escapeHtml(String(e))}</div>`;
    }
}

function closeOpEmergencyDetailModal() {
    const modal = document.getElementById('modal-op-emergency-detail');
    if (modal) modal.classList.remove('active');
}

async function submitOpEmergencyTransition(emgId, newStatus) {
    const token = operatorToken || adminToken;
    if (!token) return;
    try {
        const resp = await fetch(`/api/operator/emergencies/${emgId}/transition/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ new_status: newStatus })
        });
        const data = await resp.json();
        showToast(data.message || data.error || 'Status updated.', resp.ok ? 'success' : 'error');
        if (resp.ok) {
            closeOpEmergencyDetailModal();
            loadOperatorDashboard();
        }
    } catch (e) {
        showToast('Transition error: ' + e, 'error');
    }
}

async function openOpReassignModal(reqId) {
    document.getElementById('op-reassign-emg-id').value = reqId;
    const sel = document.getElementById('op-reassign-vehicle-select');
    sel.innerHTML = `<option value="">Loading available fleet...</option>`;
    document.getElementById('modal-op-reassign').classList.add('active');

    try {
        const resp = await fetch('/api/vehicles/');
        const vehicles = await resp.json();
        const available = vehicles.filter(v => v.status === 'AVAILABLE');
        const unavailable = vehicles.filter(v => v.status !== 'AVAILABLE');

        if (vehicles.length === 0) {
            sel.innerHTML = `<option value="">No vehicles registered in fleet</option>`;
        } else {
            let opts = '';
            if (available.length === 0) {
                opts += `<option value="">No units currently AVAILABLE in fleet</option>`;
            } else {
                opts += available.map(v => `
                    <option value="${escapeHtml(v.vehicle_id)}">${escapeHtml(v.vehicle_id)} - ${escapeHtml(v.type)} (${escapeHtml(v.driver_name)}, ${escapeHtml(v.organization)}) [AVAILABLE]</option>
                `).join('');
            }
            if (unavailable.length > 0) {
                opts += unavailable.map(v => `
                    <option value="${escapeHtml(v.vehicle_id)}" disabled>${escapeHtml(v.vehicle_id)} - ${escapeHtml(v.type)} (${escapeHtml(v.status)} - Unavailable)</option>
                `).join('');
            }
            sel.innerHTML = opts;
        }
    } catch (e) {
        sel.innerHTML = `<option value="">Error loading fleet</option>`;
    }
}

function closeOpReassignModal() {
    document.getElementById('modal-op-reassign').classList.remove('active');
}

async function submitOpVehicleReassign() {
    const token = operatorToken || adminToken;
    const emgId = document.getElementById('op-reassign-emg-id').value;
    const vId = document.getElementById('op-reassign-vehicle-select').value;
    const reason = document.getElementById('op-reassign-reason').value.trim() || 'Operator manual intervention';

    if (!vId) {
        showToast("Please select an available vehicle.", "warning");
        return;
    }

    try {
        const resp = await fetch('/api/operator/reassign-vehicle/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ emergency_id: emgId, vehicle_id: vId, reason: reason })
        });
        const res = await resp.json();

        if (resp.ok) {
            showToast(res.message, "success");
            closeOpReassignModal();
            loadOperatorDashboard();
        } else {
            showToast(res.error || "Reassignment failed.", "error");
        }
    } catch (e) {
        showToast("Error: " + e, "error");
    }
}

async function openOpEmergencyDetailModal(emgId) {
    const token = operatorToken || adminToken;
    if (!token) return;
    const modal = document.getElementById('modal-op-emergency-detail');
    const titleEl = document.getElementById('op-detail-title');
    const bodyEl = document.getElementById('op-detail-body');
    const actionsEl = document.getElementById('op-detail-actions');
    if (!modal || !bodyEl) return;

    titleEl.innerText = `Emergency #${emgId} Details`;
    bodyEl.innerHTML = 'Loading full emergency dossier from PostgreSQL...';
    actionsEl.innerHTML = '';
    modal.classList.add('active');

    try {
        const resp = await fetch(`/api/operator/emergencies/${emgId}/`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        const d = await resp.json();
        if (!resp.ok) {
            bodyEl.innerHTML = `<div style="color:#f87171;">${escapeHtml(d.error || 'Failed to load emergency details.')}</div>`;
            return;
        }

        titleEl.innerText = `${d.request_uid} • ${d.incident_type_display}`;
        const vTxt = d.assigned_vehicle
            ? `${escapeHtml(d.assigned_vehicle.vehicle_id)} (${escapeHtml(d.assigned_vehicle.driver_name)}, ${escapeHtml(d.assigned_vehicle.status)})`
            : 'Not Assigned';
        const hTxt = d.assigned_hospital ? escapeHtml(d.assigned_hospital.name) : 'None';
        const rTxt = (d.route && d.route.route_available)
            ? `${d.route.distance_km} km • ${d.route.eta_minutes} min (Traffic: ${escapeHtml(d.route.traffic_condition)})`
            : 'Unavailable (outside Greater Noida OSM road graph)';
        const historyHtml = (d.status_history || []).length
            ? d.status_history.map(s => `<div style="font-size:11px; color:var(--text-secondary);">• <strong>${escapeHtml(s.from_status)} → ${escapeHtml(s.to_status)}</strong> (${escapeHtml(s.changed_by)}) — ${escapeHtml(s.comments || '')} <small>[${escapeHtml(s.timestamp)}]</small></div>`).join('')
            : '<div style="font-size:11px; color:var(--text-muted);">No transition history recorded yet.</div>';

        bodyEl.innerHTML = `
            <div style="background:rgba(255,255,255,0.03); border:1px solid var(--border-color); border-radius:6px; padding:10px; margin-bottom:10px;">
                <div><strong>Status:</strong> <span class="badge ${d.is_terminal ? 'badge-green' : 'badge-blue'}">${escapeHtml(d.status_display || d.status)}</span> &nbsp; <strong>Priority:</strong> <span class="badge badge-red">${escapeHtml(d.priority)}</span></div>
                <div><strong>Caller:</strong> ${escapeHtml(d.citizen_name)} • <strong>Phone:</strong> ${escapeHtml(d.contact_number || '—')}</div>
                <div><strong>Location:</strong> ${escapeHtml(d.location_name)} (<code>${Number(d.latitude).toFixed(4)}, ${Number(d.longitude).toFixed(4)}</code>)</div>
                <div><strong>Condition / Affected:</strong> ${escapeHtml(d.patient_condition || 'Unspecified')} • ${d.people_affected} person(s)</div>
                <div><strong>Description / Notes:</strong> ${escapeHtml(d.description || '—')} ${d.evidence_notes ? ' / ' + escapeHtml(d.evidence_notes) : ''}</div>
                <div><strong>Assigned Unit:</strong> ${vTxt}</div>
                <div><strong>Hospital:</strong> ${hTxt}</div>
                <div><strong>Route Metrics:</strong> ${rTxt}</div>
            </div>
            <div>
                <strong style="display:block; margin-bottom:4px;">Status Audit Trail:</strong>
                <div style="max-height:130px; overflow-y:auto;">${historyHtml}</div>
            </div>
        `;

        if (!d.is_terminal) {
            actionsEl.innerHTML = `
                <button type="button" class="btn btn-blue" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'EN_ROUTE')">🚐 Mark En Route</button>
                <button type="button" class="btn btn-green" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'ARRIVED')">📍 Mark Arrived</button>
                <button type="button" class="btn btn-green" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'COMPLETED')">✅ Complete & Release Unit</button>
                <button type="button" class="btn btn-amber" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'RESOLVED')">🗂️ Close as Resolved</button>
            `;
        } else {
            actionsEl.innerHTML = `<span style="font-size:11px; color:var(--text-muted);">This emergency is closed (${escapeHtml(d.status)}). Audit trail preserved.</span>`;
        }
    } catch (e) {
        bodyEl.innerHTML = `<div style="color:#f87171;">Error loading details: ${escapeHtml(String(e))}</div>`;
    }
}

function closeOpEmergencyDetailModal() {
    const modal = document.getElementById('modal-op-emergency-detail');
    if (modal) modal.classList.remove('active');
}

async function submitOpEmergencyTransition(emgId, newStatus) {
    const token = operatorToken || adminToken;
    if (!token) return;
    try {
        const resp = await fetch(`/api/operator/emergencies/${emgId}/transition/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ new_status: newStatus })
        });
        const data = await resp.json();
        showToast(data.message || data.error || 'Status updated.', resp.ok ? 'success' : 'error');
        if (resp.ok) {
            closeOpEmergencyDetailModal();
            loadOperatorDashboard();
        }
    } catch (e) {
        showToast('Transition error: ' + e, 'error');
    }
}

async function openOpHospitalModal(reqId) {
    document.getElementById('op-hospital-emg-id').value = reqId;
    const sel = document.getElementById('op-hospital-select');
    sel.innerHTML = `<option value="">Loading registered hospitals...</option>`;
    document.getElementById('modal-op-hospital').classList.add('active');

    try {
        const resp = await fetch('/api/hospitals/');
        const hospitals = await resp.json();

        if (hospitals.length === 0) {
            sel.innerHTML = `<option value="">No registered hospitals found</option>`;
        } else {
            sel.innerHTML = hospitals.map(h => `
                <option value="${h.id}">${h.name} (${h.address}) - Beds: ${h.emergency_beds} emg, ${h.icu_beds} ICU</option>
            `).join('');
        }
    } catch (e) {
        sel.innerHTML = `<option value="">Error loading hospitals</option>`;
    }
}

function closeOpHospitalModal() {
    document.getElementById('modal-op-hospital').classList.remove('active');
}

async function submitOpSelectHospital() {
    const token = operatorToken || adminToken;
    const emgId = document.getElementById('op-hospital-emg-id').value;
    const hospId = document.getElementById('op-hospital-select').value;

    if (!hospId) {
        showToast("Please select a destination hospital.", "warning");
        return;
    }

    try {
        const resp = await fetch('/api/operator/select-hospital/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ emergency_id: emgId, hospital_id: hospId })
        });
        const res = await resp.json();

        if (resp.ok) {
            showToast(res.message, "success");
            closeOpHospitalModal();
            loadOperatorDashboard();
        } else {
            showToast(res.error || "Hospital selection failed.", "error");
        }
    } catch (e) {
        showToast("Error: " + e, "error");
    }
}

async function openOpEmergencyDetailModal(emgId) {
    const token = operatorToken || adminToken;
    if (!token) return;
    const modal = document.getElementById('modal-op-emergency-detail');
    const titleEl = document.getElementById('op-detail-title');
    const bodyEl = document.getElementById('op-detail-body');
    const actionsEl = document.getElementById('op-detail-actions');
    if (!modal || !bodyEl) return;

    titleEl.innerText = `Emergency #${emgId} Details`;
    bodyEl.innerHTML = 'Loading full emergency dossier from PostgreSQL...';
    actionsEl.innerHTML = '';
    modal.classList.add('active');

    try {
        const resp = await fetch(`/api/operator/emergencies/${emgId}/`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        const d = await resp.json();
        if (!resp.ok) {
            bodyEl.innerHTML = `<div style="color:#f87171;">${escapeHtml(d.error || 'Failed to load emergency details.')}</div>`;
            return;
        }

        titleEl.innerText = `${d.request_uid} • ${d.incident_type_display}`;
        const vTxt = d.assigned_vehicle
            ? `${escapeHtml(d.assigned_vehicle.vehicle_id)} (${escapeHtml(d.assigned_vehicle.driver_name)}, ${escapeHtml(d.assigned_vehicle.status)})`
            : 'Not Assigned';
        const hTxt = d.assigned_hospital ? escapeHtml(d.assigned_hospital.name) : 'None';
        const rTxt = (d.route && d.route.route_available)
            ? `${d.route.distance_km} km • ${d.route.eta_minutes} min (Traffic: ${escapeHtml(d.route.traffic_condition)})`
            : 'Unavailable (outside Greater Noida OSM road graph)';
        const historyHtml = (d.status_history || []).length
            ? d.status_history.map(s => `<div style="font-size:11px; color:var(--text-secondary);">• <strong>${escapeHtml(s.from_status)} → ${escapeHtml(s.to_status)}</strong> (${escapeHtml(s.changed_by)}) — ${escapeHtml(s.comments || '')} <small>[${escapeHtml(s.timestamp)}]</small></div>`).join('')
            : '<div style="font-size:11px; color:var(--text-muted);">No transition history recorded yet.</div>';

        bodyEl.innerHTML = `
            <div style="background:rgba(255,255,255,0.03); border:1px solid var(--border-color); border-radius:6px; padding:10px; margin-bottom:10px;">
                <div><strong>Status:</strong> <span class="badge ${d.is_terminal ? 'badge-green' : 'badge-blue'}">${escapeHtml(d.status_display || d.status)}</span> &nbsp; <strong>Priority:</strong> <span class="badge badge-red">${escapeHtml(d.priority)}</span></div>
                <div><strong>Caller:</strong> ${escapeHtml(d.citizen_name)} • <strong>Phone:</strong> ${escapeHtml(d.contact_number || '—')}</div>
                <div><strong>Location:</strong> ${escapeHtml(d.location_name)} (<code>${Number(d.latitude).toFixed(4)}, ${Number(d.longitude).toFixed(4)}</code>)</div>
                <div><strong>Condition / Affected:</strong> ${escapeHtml(d.patient_condition || 'Unspecified')} • ${d.people_affected} person(s)</div>
                <div><strong>Description / Notes:</strong> ${escapeHtml(d.description || '—')} ${d.evidence_notes ? ' / ' + escapeHtml(d.evidence_notes) : ''}</div>
                <div><strong>Assigned Unit:</strong> ${vTxt}</div>
                <div><strong>Hospital:</strong> ${hTxt}</div>
                <div><strong>Route Metrics:</strong> ${rTxt}</div>
            </div>
            <div>
                <strong style="display:block; margin-bottom:4px;">Status Audit Trail:</strong>
                <div style="max-height:130px; overflow-y:auto;">${historyHtml}</div>
            </div>
        `;

        if (!d.is_terminal) {
            actionsEl.innerHTML = `
                <button type="button" class="btn btn-blue" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'EN_ROUTE')">🚐 Mark En Route</button>
                <button type="button" class="btn btn-green" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'ARRIVED')">📍 Mark Arrived</button>
                <button type="button" class="btn btn-green" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'COMPLETED')">✅ Complete & Release Unit</button>
                <button type="button" class="btn btn-amber" style="padding:5px 10px; font-size:11px;" onclick="submitOpEmergencyTransition(${d.id}, 'RESOLVED')">🗂️ Close as Resolved</button>
            `;
        } else {
            actionsEl.innerHTML = `<span style="font-size:11px; color:var(--text-muted);">This emergency is closed (${escapeHtml(d.status)}). Audit trail preserved.</span>`;
        }
    } catch (e) {
        bodyEl.innerHTML = `<div style="color:#f87171;">Error loading details: ${escapeHtml(String(e))}</div>`;
    }
}

function closeOpEmergencyDetailModal() {
    const modal = document.getElementById('modal-op-emergency-detail');
    if (modal) modal.classList.remove('active');
}

async function submitOpEmergencyTransition(emgId, newStatus) {
    const token = operatorToken || adminToken;
    if (!token) return;
    try {
        const resp = await fetch(`/api/operator/emergencies/${emgId}/transition/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ new_status: newStatus })
        });
        const data = await resp.json();
        showToast(data.message || data.error || 'Status updated.', resp.ok ? 'success' : 'error');
        if (resp.ok) {
            closeOpEmergencyDetailModal();
            loadOperatorDashboard();
        }
    } catch (e) {
        showToast('Transition error: ' + e, 'error');
    }
}


// ============================================================================
// 11. DRIVER PORTAL (AUTHENTICATED ACTIVE DISPATCH CONSOLE)
// ============================================================================

async function submitDriverLogin() {
    const vid = document.getElementById('driver-login-vid').value.trim().toUpperCase();
    const pin = document.getElementById('driver-login-pin').value.trim();
    const errEl = document.getElementById('driver-login-err');
    errEl.style.display = 'none';

    if (!vid || !pin) {
        errEl.style.display = 'block';
        errEl.innerText = "Please enter Vehicle ID and Driver PIN.";
        return;
    }

    try {
        const resp = await fetch('/api/driver/login/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ vehicle_id: vid, pin: pin })
        });
        const data = await resp.json();

        if (!resp.ok) {
            errEl.style.display = 'block';
            errEl.innerText = data.error || "Driver authentication failed.";
            return;
        }

        driverToken = data.token;
        driverVehicleId = vid;
        localStorage.setItem('er_driver_token', driverToken);
        localStorage.setItem('er_driver_vid', driverVehicleId);

        document.getElementById('driver-login-box').style.display = 'none';
        document.getElementById('driver-dispatch-view').style.display = 'block';
        showToast(`Driver session active for unit ${vid}.`, "success");
        loadDriverDispatch();
    } catch (e) {
        errEl.style.display = 'block';
        errEl.innerText = "Connection error: " + e;
    }
}

function stopDriverLiveGps(reason = "") {
    if (driverGpsWatchId !== null && navigator.geolocation) {
        navigator.geolocation.clearWatch(driverGpsWatchId);
        driverGpsWatchId = null;
    }
    const btn = document.getElementById('btn-driver-gps-toggle');
    if (btn) {
        btn.innerText = '📡 Start Live GPS';
        btn.className = 'btn btn-green';
    }
    const statusEl = document.getElementById('driver-gps-status');
    if (statusEl && reason) {
        statusEl.innerText = reason;
        statusEl.style.color = reason.toLowerCase().includes('denied') || reason.toLowerCase().includes('error') ? '#f87171' : 'var(--text-secondary)';
    }
    const accBadge = document.getElementById('driver-gps-accuracy-badge');
    if (accBadge && reason === 'Stopped') {
        accBadge.style.display = 'none';
    }
}

function startDriverLiveGps() {
    if (!driverToken || !driverVehicleId) {
        showToast("Please log in as a driver first.", "warning");
        return;
    }
    if (!navigator.geolocation) {
        const msg = "Browser Geolocation API is unavailable on this device.";
        stopDriverLiveGps(msg);
        showToast(msg, "error");
        return;
    }

    const btn = document.getElementById('btn-driver-gps-toggle');
    if (btn) {
        btn.innerText = '⏹ Stop Live GPS';
        btn.className = 'btn btn-primary-red';
    }
    const statusEl = document.getElementById('driver-gps-status');
    if (statusEl) {
        statusEl.innerText = 'Requesting device GPS fix...';
        statusEl.style.color = '#fbbf24';
    }

    driverGpsWatchId = navigator.geolocation.watchPosition(
        async (pos) => {
            const lat = pos.coords.latitude;
            const lon = pos.coords.longitude;
            const acc = pos.coords.accuracy;
            const rawSpeed = pos.coords.speed;
            if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;

            const accRounded = Number.isFinite(acc) ? Math.round(acc) : null;
            const speedKmh = (rawSpeed !== null && Number.isFinite(rawSpeed) && rawSpeed >= 0)
                ? Number((rawSpeed * 3.6).toFixed(1))
                : null;

            const accBadge = document.getElementById('driver-gps-accuracy-badge');
            if (accBadge && accRounded !== null) {
                accBadge.style.display = 'inline-flex';
                accBadge.innerText = `Accuracy: ±${accRounded}m`;
                accBadge.className = accRounded > 100
                    ? 'badge badge-amber'
                    : (accRounded <= 35 ? 'badge badge-green' : 'badge badge-blue');
            }

            if (driverVehicleMarker) {
                driverVehicleMarker.setLatLng([lat, lon]);
            }

            const now = Date.now();
            if (now - lastDriverGpsSyncTime < 3000) {
                return;
            }
            lastDriverGpsSyncTime = now;

            try {
                const payload = { latitude: lat, longitude: lon };
                if (accRounded !== null) payload.accuracy_m = Number(acc.toFixed(1));
                if (speedKmh !== null) payload.speed_kmh = speedKmh;

                const resp = await fetch(`/api/vehicles/${encodeURIComponent(driverVehicleId)}/location/`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'Authorization': `Bearer ${driverToken}`
                    },
                    body: JSON.stringify(payload)
                });

                if (resp.status === 401 || resp.status === 403) {
                    const errData = await resp.json().catch(() => ({}));
                    stopDriverLiveGps(errData.error || 'Driver authorization error.');
                    showToast(errData.error || 'Driver session rejected for GPS update.', 'error');
                    if (resp.status === 401) logoutDriver();
                    return;
                }

                const resData = await resp.json().catch(() => ({}));
                if (!resp.ok) {
                    if (statusEl) {
                        statusEl.innerText = `GPS update failed: ${resData.error || resp.statusText}`;
                        statusEl.style.color = '#f87171';
                    }
                    return;
                }

                if (statusEl) {
                    const isPoor = Boolean(resData.poor_accuracy_warning || resData.poor_accuracy);
                    const poorNote = isPoor ? ' (⚠️ Poor GPS accuracy >100m)' : '';
                    statusEl.innerText = `Streaming [${lat.toFixed(5)}, ${lon.toFixed(5)}] • ${new Date().toLocaleTimeString()}${poorNote}`;
                    statusEl.style.color = isPoor ? '#fbbf24' : '#34d399';
                }
            } catch (e) {
                if (statusEl) {
                    statusEl.innerText = `Network error sending GPS update: ${e}`;
                    statusEl.style.color = '#f87171';
                }
            }
        },
        (err) => {
            if (err.code === 1) {
                stopDriverLiveGps('Location permission denied. Enable GPS/Location access in browser settings.');
                showToast('Driver GPS permission denied.', 'error');
            } else if (err.code === 2) {
                if (statusEl) {
                    statusEl.innerText = 'GPS signal unavailable on device. Waiting for fix...';
                    statusEl.style.color = '#fbbf24';
                }
            } else if (err.code === 3) {
                if (statusEl) {
                    statusEl.innerText = 'GPS fix timed out. Retrying...';
                    statusEl.style.color = '#fbbf24';
                }
            } else {
                stopDriverLiveGps(`GPS error: ${err.message || 'Unknown error'}`);
            }
        },
        { enableHighAccuracy: true, maximumAge: 3000, timeout: 15000 }
    );
}

function toggleDriverLiveGps() {
    if (driverGpsWatchId !== null) {
        stopDriverLiveGps('Stopped');
        showToast("Driver live GPS streaming stopped.", "info");
    } else {
        startDriverLiveGps();
    }
}

function logoutDriver() {
    stopDriverLiveGps('Not started. Click "Start Live GPS" to stream real device coordinates.');
    driverToken = null;
    driverVehicleId = null;
    localStorage.removeItem('er_driver_token');
    localStorage.removeItem('er_driver_vid');
    const dView = document.getElementById('driver-dispatch-view');
    if (dView) dView.style.display = 'none';
    const dBox = document.getElementById('driver-login-box');
    if (dBox) dBox.style.display = 'block';
    showToast("Driver logged out.", "info");
}

let activeDriverEmergency = null;

async function loadDriverDispatch() {
    if (!driverToken || !driverVehicleId) {
        logoutDriver();
        return;
    }

    const headers = { 'Authorization': `Bearer ${driverToken}` };

    try {
        const resp = await fetch(`/api/driver/my-dispatch/?vehicle_id=${driverVehicleId}`, { headers });
        if (!resp.ok) {
            logoutDriver();
            return;
        }

        const data = await resp.json();
        const noDisp = document.getElementById('driver-no-dispatch');
        const activeCard = document.getElementById('driver-active-card');

        // Update driver header
        const unitIdEl = document.getElementById('driver-unit-id');
        if (unitIdEl) unitIdEl.innerText = driverVehicleId;
        const opNameEl = document.getElementById('driver-operator-name');
        if (opNameEl && data.vehicle) opNameEl.innerText = data.vehicle.driver_name || 'Driver On Duty';

        if (!data.has_active_dispatch || !data.emergency) {
            activeDriverEmergency = null;
            if (noDisp) noDisp.style.display = 'block';
            if (activeCard) activeCard.style.display = 'none';
            return;
        }

        activeDriverEmergency = data.emergency;
        if (noDisp) noDisp.style.display = 'none';
        if (activeCard) activeCard.style.display = 'block';

        const emg = data.emergency;
        document.getElementById('driver-emg-uid').innerText = emg.request_uid || `EMG-${emg.id}`;
        document.getElementById('driver-emg-category').innerText = `${emg.incident_type} Emergency`;
        document.getElementById('driver-emg-priority').innerText = emg.priority;
        document.getElementById('driver-emg-priority').className = `badge ${emg.priority === 'CRITICAL' ? 'badge-red' : (emg.priority === 'HIGH' ? 'badge-yellow' : 'badge-blue')}`;

        const etaVal = (emg.route && emg.route.route_available !== false && emg.route.eta_minutes)
            ? `${emg.route.eta_minutes} min`
            : 'Unavailable';
        document.getElementById('driver-emg-eta').innerText = etaVal;
        document.getElementById('driver-emg-location').innerText = emg.location_name;
        document.getElementById('driver-emg-condition').innerText = emg.patient_condition ? emg.patient_condition.replace(/_/g, ' ') : 'Not specified';
        document.getElementById('driver-emg-people').innerText = `${emg.people_affected || 1} person(s)`;
        document.getElementById('driver-emg-phone').innerText = emg.contact_number || '112';

        const statusEl = document.getElementById('driver-emg-status');
        if (statusEl) {
            statusEl.innerText = emg.status_display || emg.status;
            statusEl.className = emg.status === 'COMPLETED' ? 'badge badge-green' : 'badge badge-blue';
        }

        const hospEl = document.getElementById('driver-emg-hospital');
        if (hospEl) {
            hospEl.innerText = emg.hospital ? `${emg.hospital.name} (${emg.hospital.address})` : 'None assigned';
        }

        const notesBox = document.getElementById('driver-emg-notes-container');
        const notesText = document.getElementById('driver-emg-notes');
        if (emg.evidence_notes) {
            if (notesBox) notesBox.style.display = 'block';
            if (notesText) notesText.innerText = emg.evidence_notes;
        } else {
            if (notesBox) notesBox.style.display = 'none';
        }

        // Action button states based on lifecycle stage
        const btnArrived = document.getElementById('btn-driver-arrived');
        const btnTransport = document.getElementById('btn-driver-transporting');
        const btnComplete = document.getElementById('btn-driver-complete');

        if (emg.status === 'ARRIVED') {
            if (btnArrived) btnArrived.className = 'btn btn-outline';
            if (btnTransport) btnTransport.className = 'btn btn-blue';
            if (btnComplete) btnComplete.className = 'btn btn-green';
        } else if (emg.status === 'TRANSPORTING_PATIENT') {
            if (btnArrived) btnArrived.className = 'btn btn-outline';
            if (btnTransport) btnTransport.className = 'btn btn-outline';
            if (btnComplete) btnComplete.className = 'btn btn-green';
        } else if (emg.status === 'COMPLETED') {
            if (btnArrived) btnArrived.className = 'btn btn-outline';
            if (btnTransport) btnTransport.className = 'btn btn-outline';
            if (btnComplete) btnComplete.className = 'btn btn-outline';
        } else {
            if (btnArrived) btnArrived.className = 'btn btn-green';
            if (btnTransport) btnTransport.className = 'btn btn-outline';
            if (btnComplete) btnComplete.className = 'btn btn-outline';
        }

        // Initialize driver dispatch map
        initDriverDispatchMap(data);

    } catch (e) {
        console.error("Driver dispatch fetch error", e);
    }
}

function initDriverDispatchMap(dispatchData) {
    const mapEl = document.getElementById('map-driver-dispatch');
    if (!mapEl || !dispatchData || !dispatchData.emergency) return;

    const defaultCenter = [28.4615, 77.4945];

    if (!driverDispatchMap) {
        driverDispatchMap = L.map('map-driver-dispatch').setView(defaultCenter, 14);
        L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {
            attribution: '&copy; Esri &mdash; OpenStreetMap contributors',
            maxZoom: 19
        }).addTo(driverDispatchMap);
    }

    const emg = dispatchData.emergency;
    const v = dispatchData.vehicle;

    const leg1Coords = (emg.route && emg.route.route_available !== false && Array.isArray(emg.route.coordinates)) ? emg.route.coordinates : [];
    const leg2Coords = (emg.hospital_route && emg.hospital_route.route_available !== false && Array.isArray(emg.hospital_route.coordinates)) ? emg.hospital_route.coordinates : [];

    // Clear previous layers
    if (driverLeg1Polyline) {
        driverDispatchMap.removeLayer(driverLeg1Polyline);
        driverLeg1Polyline = null;
    }
    if (driverLeg2Polyline) {
        driverDispatchMap.removeLayer(driverLeg2Polyline);
        driverLeg2Polyline = null;
    }
    if (driverVehicleMarker) {
        driverDispatchMap.removeLayer(driverVehicleMarker);
        driverVehicleMarker = null;
    }
    if (driverIncidentMarker) {
        driverDispatchMap.removeLayer(driverIncidentMarker);
        driverIncidentMarker = null;
    }
    if (driverHospitalMarker) {
        driverDispatchMap.removeLayer(driverHospitalMarker);
        driverHospitalMarker = null;
    }

    // Leg 1 (Vehicle -> Scene)
    if (leg1Coords.length > 0) {
        driverLeg1Polyline = L.polyline(leg1Coords, {
            color: '#10b981',
            weight: 6,
            opacity: 0.95
        }).addTo(driverDispatchMap).bindPopup("<b>Leg 1:</b> Incident Corridor");
    }

    // Leg 2 (Scene -> Hospital)
    if (leg2Coords.length > 0) {
        driverLeg2Polyline = L.polyline(leg2Coords, {
            color: '#3b82f6',
            weight: 5,
            dashArray: '8, 8',
            opacity: 0.9
        }).addTo(driverDispatchMap).bindPopup("<b>Leg 2:</b> Hospital Transit Route");
    }

    // Vehicle Marker
    const vCoords = (v && v.coords && v.coords.length >= 2) ? [v.coords[0], v.coords[1]] : (leg1Coords.length > 0 ? leg1Coords[0] : defaultCenter);
    driverVehicleMarker = L.circleMarker(vCoords, {
        radius: 11,
        fillColor: '#38bdf8',
        color: '#ffffff',
        weight: 3,
        fillOpacity: 1
    }).addTo(driverDispatchMap).bindPopup(`🚒 <b>${driverVehicleId} (Your Unit)</b>`).openPopup();

    // Scene Marker
    driverIncidentMarker = L.circleMarker([emg.latitude, emg.longitude], {
        radius: 10,
        fillColor: '#ef4444',
        color: '#ffffff',
        weight: 3,
        fillOpacity: 1
    }).addTo(driverDispatchMap).bindPopup(`📍 <b>Incident Scene:</b> ${emg.location_name}`);

    // Hospital Marker
    if (emg.hospital && leg2Coords.length > 0) {
        const hCoord = leg2Coords[leg2Coords.length - 1];
        driverHospitalMarker = L.circleMarker(hCoord, {
            radius: 10,
            fillColor: '#8b5cf6',
            color: '#ffffff',
            weight: 3,
            fillOpacity: 1
        }).addTo(driverDispatchMap).bindPopup(`🏥 <b>${emg.hospital.name}</b>`);
    }

    setTimeout(() => {
        if (!driverDispatchMap) return;
        driverDispatchMap.invalidateSize();
        try {
            let b = L.latLngBounds([vCoords, [emg.latitude, emg.longitude]]);
            if (driverLeg1Polyline) b.extend(driverLeg1Polyline.getBounds());
            if (driverLeg2Polyline) b.extend(driverLeg2Polyline.getBounds());
            if (b && b.isValid()) {
                driverDispatchMap.fitBounds(b, { padding: [50, 50], maxZoom: 16 });
            } else {
                driverDispatchMap.setView(vCoords, 14);
            }
        } catch (e) {
            driverDispatchMap.setView(vCoords, 14);
        }
    }, 150);
}

async function submitDriverStatusUpdate(newStatus) {
    if (!activeDriverEmergency || !driverToken) {
        showToast("No active emergency assigned to update.", "warning");
        return;
    }

    const headers = {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${driverToken}`
    };

    try {
        const resp = await fetch('/api/driver/update-status/', {
            method: 'POST',
            headers: headers,
            body: JSON.stringify({
                emergency_id: activeDriverEmergency.id,
                new_status: newStatus
            })
        });

        const res = await resp.json();

        if (resp.ok) {
            showToast(`Status updated: ${newStatus.replace(/_/g, ' ')}`, "success");
            loadDriverDispatch();
        } else {
            showToast(res.error || "Status update failed.", "error");
        }
    } catch (e) {
        showToast("Error updating status: " + e, "error");
    }
}
