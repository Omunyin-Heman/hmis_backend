<!DOCTYPE html>
<html>
<head>
<title>EMR - Clinical Dashboard</title>

<style>
body {
    margin: 0;
    font-family: Arial;
    background: #0b1220;
    color: white;
}

/* ================= HEADER PATIENT BANNER ================= */
.patient-banner {
    position: sticky;
    top: 0;
    background: #111827;
    padding: 12px;
    display: flex;
    justify-content: space-between;
    border-bottom: 1px solid #334155;
}

.banner-box {
    padding: 5px 10px;
    background: #1f2937;
    border-radius: 6px;
}

/* ================= LAYOUT ================= */
.layout {
    display: flex;
    height: calc(100vh - 60px);
}

/* ================= LEFT NAV ================= */
.nav {
    width: 220px;
    background: #111827;
    padding: 10px;
}

.nav-item {
    padding: 10px;
    cursor: pointer;
    border-radius: 5px;
}

.nav-item:hover {
    background: #1f2937;
}

/* ================= MAIN ================= */
.main {
    flex: 1;
    padding: 15px;
    overflow-y: auto;
}

/* ================= RIGHT PANEL (VITALS) ================= */
.right-panel {
    width: 300px;
    background: #111827;
    padding: 10px;
    border-left: 1px solid #334155;
}

/* ================= CARDS ================= */
.card {
    background: #1f2937;
    padding: 12px;
    margin-bottom: 12px;
    border-radius: 8px;
}

/* ================= INPUTS ================= */
input, textarea, select {
    width: 100%;
    padding: 8px;
    margin-top: 5px;
    border-radius: 5px;
    border: none;
    background: #0b1220;
    color: white;
}

/* ================= TABS ================= */
.tabs {
    display: flex;
    gap: 10px;
    margin-bottom: 10px;
}

.tab {
    padding: 8px 12px;
    background: #1f2937;
    border-radius: 5px;
    cursor: pointer;
}

.tab.active {
    background: #22c55e;
}

/* ================= BUTTONS ================= */
button {
    padding: 10px;
    background: #22c55e;
    border: none;
    border-radius: 5px;
    color: white;
    cursor: pointer;
}

/* ================= ICD SEARCH ================= */
.icd-results {
    background: #0b1220;
    max-height: 150px;
    overflow-y: auto;
}

.icd-item {
    padding: 8px;
    cursor: pointer;
}

.icd-item:hover {
    background: #1f2937;
}
</style>
</head>

<body>

<!-- ================= PATIENT BANNER ================= -->
<div class="patient-banner">
    <div class="banner-box">👤 John Doe | File: OPD-8891</div>
    <div class="banner-box">Age: 45 | Male</div>
    <div class="banner-box">Dr: Auto Logged User</div>
    <div class="banner-box">Visit: 10:30 AM</div>
</div>

<div class="layout">

    <!-- ================= LEFT NAV ================= -->
    <div class="nav">
        <div class="nav-item">Dashboard</div>
        <div class="nav-item">Clinical Notes</div>
        <div class="nav-item">Orders</div>
        <div class="nav-item">Labs</div>
        <div class="nav-item">Radiology</div>
        <div class="nav-item">Pharmacy</div>
        <div class="nav-item">Timeline</div>
    </div>

    <!-- ================= MAIN ================= -->
    <div class="main">

        <!-- TABS -->
        <div class="tabs">
            <div class="tab active">SOAP</div>
            <div class="tab">Orders</div>
            <div class="tab">Diagnosis</div>
            <div class="tab">Follow-up</div>
        </div>

        <!-- SOAP NOTE -->
        <div class="card">
            <h3>SOAP NOTE</h3>

            <textarea placeholder="Subjective (Presenting Complaint)"></textarea>
            <textarea placeholder="History of Presenting Complaint"></textarea>
            <textarea placeholder="Objective Findings"></textarea>
            <textarea placeholder="Assessment"></textarea>
            <textarea placeholder="Plan"></textarea>
        </div>

        <!-- SYSTEM EXAM -->
        <div class="card">
            <h3>System Examination</h3>

            <textarea placeholder="Cardiovascular"></textarea>
            <textarea placeholder="Respiratory"></textarea>
            <textarea placeholder="CNS"></textarea>
            <textarea placeholder="Abdomen"></textarea>
            <textarea placeholder="Musculoskeletal"></textarea>
            <textarea placeholder="ENT / Eye / Skin"></textarea>
        </div>

        <!-- ICD SEARCH -->
        <div class="card">
            <h3>Diagnosis (ICD-10)</h3>

            <input id="icdInput" placeholder="Search ICD Diagnosis...">
            <div id="icdResults" class="icd-results"></div>
        </div>

        <!-- ORDERS -->
        <div class="card">
            <h3>Orders</h3>

            <textarea placeholder="Lab Orders"></textarea>
            <textarea placeholder="Radiology Orders"></textarea>
            <textarea placeholder="Pharmacy Orders"></textarea>
        </div>

        <!-- ACTIONS -->
        <div class="card">
            <button>Save Encounter</button>
            <button>Book Follow-up</button>
        </div>

    </div>

    <!-- ================= VITALS PANEL ================= -->
    <div class="right-panel">
        <h3>Live Vitals</h3>

        <div class="card">
            <p>Temp: <span id="temp"></span></p>
            <p>Pulse: <span id="pulse"></span></p>
            <p>BP: <span id="bp"></span></p>
            <p>SpO2: <span id="spo2"></span></p>
        </div>

        <div class="card">
            <h3>Alerts</h3>
            <div id="alerts">No alerts</div>
        </div>
    </div>

</div>

<!-- ================= JS ================= -->
<script>

// ICD SEARCH
document.getElementById("icdInput").addEventListener("input", async function () {
    const q = this.value;
    if (!q) return;

    const res = await fetch(`/api/v1/clinical/api/search-icd10/?q=${q}`);
    const data = await res.json();

    let html = "";
    data.forEach(d => {
        html += `<div class="icd-item">${d.code} - ${d.name}</div>`;
    });

    document.getElementById("icdResults").innerHTML = html;
});


// ICU REALTIME (WebSocket)
const encounterId = 1;

const socket = new WebSocket(
    "ws://" + window.location.host + "/ws/icu/" + encounterId + "/"
);

socket.onmessage = function(e) {
    const data = JSON.parse(e.data).data;

    document.getElementById("temp").innerText = data.temperature;
    document.getElementById("pulse").innerText = data.pulse_rate;
    document.getElementById("bp").innerText = data.bp;
    document.getElementById("spo2").innerText = data.spo2;

    if (data.spo2_flag === "CRITICAL" || data.bp_flag === "CRISIS") {
        document.getElementById("alerts").innerText = "🚨 CRITICAL PATIENT ALERT";
    }
};

</script>

</body>
</html>