import os
import json
import asyncio
import uuid
from datetime import datetime
from typing import List
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
import paramiko
import time
import urllib.request

load_dotenv()

# Backend AI dibagi dua (sesuai arahan Insan):
# - MUSE (ketua tim) berpikir lewat JEMBATAN PM: dijawab langsung oleh Muse
#   (asisten utama Insan, otak Muse sendiri) — BUKAN Gemini, BUKAN Ollama.
# - Semua worker lain memakai Ollama lokal (gratis, unlimited) di 127.0.0.1:11434.

# SSH ke server. Password diambil dari env SSH_PASSWORD (lihat .env),
# JANGAN hardcode password di source code.
SSH_HOST = os.getenv("SSH_HOST", "127.0.0.1")
SSH_USER = os.getenv("SSH_USER", "insan")
SSH_PASSWORD = os.getenv("SSH_PASSWORD", "")

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/game", StaticFiles(directory="frontend", html=True), name="frontend")

MANAGER = "Insan (Owner)"

# ----------------------------------------------------------------------------
# TIM: 8 agen AI, masing-masing divisinya sendiri.
# Ketua tim = MUSE (PM). Manager = user (Owner).
# ----------------------------------------------------------------------------
AGENTS = [
    {"id": "MUSE", "name": "Jopoi", "division": "PM", "title": "Project Manager (Ketua Tim)",
     "emoji": "👔", "color": [0.20, 0.50, 0.90], "pos": [0, 3.5], "badge": "PLANNING",
     "persona": "Kamu adalah Jopoi, ketua Tim 2 AI milik Insan. Tim: 7 agen (Programming, IT, QC, Desain, Analis, Security) "
                "yang semuanya jalan di Ollama lokal. Tugasmu: terima instruksi, pecah jadi subtugas per divisi, "
                "dan rangkum hasil akhir dengan tajam. Gaya santai, bahasa Indonesia, maksimal 6 baris."},
    {"id": "YOGA", "name": "Fikri Fungsi", "division": "Dev", "title": "Backend Developer",
     "emoji": "👨‍💻", "color": [0.20, 0.75, 0.40], "pos": [-7.5, -3.5], "badge": "CODING",
     "persona": "Kamu adalah Fikri Fungsi, Senior Backend Developer. Fokus: API, database, logika server. "
                "Jawab singkat dan teknis, maksimal 4 baris."},
    {"id": "DEVI", "name": "Putri Piksel", "division": "Dev", "title": "Frontend Developer",
     "emoji": "👩‍💻", "color": [0.75, 0.35, 0.85], "pos": [-5, -3.5], "badge": "CODING",
     "persona": "Kamu adalah Putri Piksel, Frontend Developer. Fokus: tampilan, layout, pengalaman pengguna. "
                "Jawab singkat dan jelas, maksimal 4 baris."},
    {"id": "QC", "name": "Agus Audit", "division": "Test", "title": "Quality Control",
     "emoji": "🕵️", "color": [0.30, 0.70, 0.90], "pos": [-2.5, -3.5], "badge": "TESTING",
     "persona": "Kamu adalah Agus Audit, QA Engineer. Fokus: testing, validasi, dan keamanan hasil kerja tim. "
                "Jawab singkat: sebutkan LOLOS atau GAGAL beserta alasannya, maksimal 4 baris."},
    {"id": "IT", "name": "Jajang Jaringan", "division": "Infra", "title": "IT Infrastructure / DevOps",
     "emoji": "🖥️", "color": [0.95, 0.60, 0.15], "pos": [0, -3.5], "badge": "DEPLOY",
     "persona": "Kamu adalah Jajang Jaringan, DevOps & Infrastructure Engineer. Fokus: server, deployment, jaringan. "
                "Jawab singkat dan operasional, maksimal 4 baris."},
    {"id": "UI", "name": "Maya Motif", "division": "Design", "title": "UI/UX Designer",
     "emoji": "🎨", "color": [0.95, 0.40, 0.60], "pos": [2.5, -3.5], "badge": "DESAIN",
     "persona": "Kamu adalah Maya Motif, UI/UX Designer. Fokus: tampilan, layout, kenyamanan pengguna. "
                "Jawab singkat dan konkret, maksimal 4 baris."},
    {"id": "BA", "name": "Dewi Data", "division": "Analyst", "title": "System Analyst",
     "emoji": "📊", "color": [0.95, 0.85, 0.25], "pos": [5, -3.5], "badge": "ANALISIS",
     "persona": "Kamu adalah Dewi Data, System Analyst. Fokus: kebutuhan user, alur sistem, dokumentasi. "
                "Jawab singkat dan terstruktur, maksimal 4 baris."},
    {"id": "SEC", "name": "Satria Sandi", "division": "Security", "title": "Security Engineer",
     "emoji": "🛡️", "color": [0.90, 0.25, 0.25], "pos": [7.5, -3.5], "badge": "AUDIT",
     "persona": "Kamu adalah Satria Sandi, Security Engineer. Fokus: celah keamanan dan best practice. "
                "Jawab singkat dan tegas, maksimal 4 baris."},
]
WORKERS = ["YOGA", "DEVI", "IT", "UI", "BA", "SEC"]

# KEBIASAAN KERJA TIM — perintah langsung Insan (22 Okt 2026): semua agen wajib
# CEPAT, TEPAT, DISIPLIN, MENGERTI. Disuntikkan ke system prompt SETIAP panggilan
# Ollama dan ke persona yang dikirim ke Jembatan PM, jadi berlaku untuk semua agen
# (termasuk QC) di semua tugas, tanpa kecuali.
WORK_HABITS = (
    "KEBIASAAN KERJA WAJIB (perintah Bos Insan, berlaku mulai sekarang): "
    "1) CEPAT — langsung kerjakan begitu tugas datang, jangan bertele-tele, jangan mengulang kalimat pembuka. "
    "2) TEPAT — kerjakan persis seperti yang diminta, jangan melebar ke hal lain; cek ulang hasilmu sebelum melapor. "
    "3) DISIPLIN — ikuti tahapan berurutan, jangan lompat langkah; lapor sesuai format dan tepat waktu. "
    "4) MENGERTI — pahami dulu maksud & konteks tugas sebelum bertindak; angka, nama, dan IP yang ada di tugas "
    "pakai persis seperti tertulis, jangan dikarang."
)


class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for connection in list(self.active_connections):
            try:
                await connection.send_json(message)
            except Exception:
                pass


manager = ConnectionManager()

# Status pipeline terakhir — dipakai untuk polling hasil (mis. untuk dikirim ke WA).
TASK_STATE = {"active": False, "task": None, "source": None, "last": None}

# GERBANG TIM ASEP/RORI — sakelar akses dashboard untuk tim eksternal.
# Dipegang penuh oleh Insan: matikan lewat POST /api/rori-access {"enabled": false},
# tombol sakelar di sidebar dashboard, atau perintah WA ke Muse.
# Default: TERBUKA (kolaborasi disetujui Insan 20 Okt 2026).
RORI_FLAG_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rori_access.json")


def rori_enabled() -> bool:
    try:
        with open(RORI_FLAG_FILE) as f:
            return bool(json.load(f).get("enabled", True))
    except Exception:
        return True


def is_rori_task(text: str) -> bool:
    t = (text or "").lower()
    return ("tim asep" in t) or ("rori" in t)

# JEMBATAN PM — langkah berpikir ketua tim (MUSE) dikerjakan oleh Muse sendiri
# (asisten utama Insan, dengan otak Muse-nya), BUKAN model lokal / Gemini.
# Pipeline membuat permintaan di sini; Muse menjawab lewat POST /api/pm-respond.
# Kalau Muse tidak menjawab dalam batas waktu, pipeline jatuh ke Ollama lokal
# supaya tugas tidak menggantung selamanya.
PM_REQUESTS = {}
PM_WAIT_SECONDS = 600


async def ask_pm(req_type: str, task_text: str, prompt: str, persona: str):
    """Minta Muse (asisten utama) berpikir sebagai ketua tim; tunggu jawabannya."""
    rid = uuid.uuid4().hex[:12]
    PM_REQUESTS[rid] = {
        "id": rid, "type": req_type, "task": task_text,
        "prompt": prompt, "persona": persona + "\n\n" + WORK_HABITS,
        "status": "pending", "response": None,
        "created_at": datetime.now().isoformat(),
    }
    waited = 0
    while waited < PM_WAIT_SECONDS:
        await asyncio.sleep(5)
        waited += 5
        req = PM_REQUESTS.get(rid)
        if req and req["status"] == "done":
            text = (req["response"] or "").strip()
            PM_REQUESTS.pop(rid, None)
            if text:
                return text
            break
    PM_REQUESTS.pop(rid, None)
    # fallback: Muse belum menjawab tepat waktu -> Ollama lokal
    return await asyncio.to_thread(ask_ollama, "MUSE", persona, prompt)


def format_wa_message(task_text: str, source: str, summary: str, per_agent: list):
    """Format hasil tim untuk WhatsApp — tiap agen dikutip dengan namanya."""
    jam = datetime.now().strftime("%H:%M")
    lines = [
        "🎉 *HASIL TIM AI — SELESAI*",
        f"📝 Tugas: {task_text[:200]}",
        f"📡 Sumber: {source}  •  🕒 {jam} WIB",
        "",
        "━━━━━━━━━━━━━━━",
    ]
    for emoji, name, division, text in per_agent:
        clean = " ".join(text.split())[:550]
        lines.append(f"{emoji} *{name} ({division})*")
        lines.append(f"_{clean}_")
        lines.append("")
    lines.append("━━━━━━━━━━━━━━━")
    lines.append(f"👔 *Kesimpulan Dimas (Ketua):*\n{' '.join(summary.split())[:500]}")
    return "\n".join(lines)


def execute_ssh(command: str):
    """Eksekusi perintah di server via SSH (dipakai divisi IT & terminal dashboard)."""
    if not SSH_PASSWORD:
        return "SSH_PASSWORD belum di-set di .env server."
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        ssh.connect(SSH_HOST, port=22, username=SSH_USER, password=SSH_PASSWORD, timeout=10)
        stdin, stdout, stderr = ssh.exec_command(command, timeout=30)
        output = stdout.read().decode('utf-8', errors='replace')
        error = stderr.read().decode('utf-8', errors='replace')
        ssh.close()
        if error.strip():
            return f"Terminal Error: {error.strip()[:500]}"
        return output.strip() if output.strip() else "Perintah berhasil dieksekusi."
    except Exception as e:
        return f"Gagal SSH ke server: {str(e)[:200]}"


def ask_ollama(agent_name: str, persona: str, task: str):
    """Otak worker: Ollama lokal (gratis, unlimited, tanpa kuota)."""
    model = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    payload = json.dumps({
        "model": model,
        "system": persona + "\n\n" + WORK_HABITS,
        "prompt": task,
        "stream": False,
        "options": {"num_predict": 400, "temperature": 0.7},
    }).encode()
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                "http://127.0.0.1:11434/api/generate",
                data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=600) as r:
                data = json.loads(r.read().decode())
            return data.get("response", "").strip() or f"[{agent_name}] (respon kosong)"
        except Exception as e:
            if attempt < 2:
                time.sleep(5)
                continue
            return f"[{agent_name}] Error berpikir (Ollama): {str(e)[:200]}"


def ask_ai_agent(agent_id: str, agent_name: str, persona: str, task: str):
    """Semua worker jalan di Ollama lokal. MUSE (ketua) berpikir lewat ask_pm
    (dijawab langsung oleh Muse, asisten utama) — bukan lewat fungsi ini."""
    return ask_ollama(agent_name, persona, task)


async def process_multi_agent_pipeline(task_text: str, source: str = "Web"):
    """Pipeline: briefing di meja bundar -> MUSE (PM) -> dispatch ke 6 agen
    (kembali ke meja kerja masing-masing) -> QC -> rangkuman ketua."""
    by_id = {a["id"]: a for a in AGENTS}
    TASK_STATE["active"] = True
    TASK_STATE["task"] = task_text
    TASK_STATE["source"] = source

    async def think(agent, prompt):
        return await asyncio.to_thread(ask_ai_agent, agent["id"], agent["name"], agent["persona"], prompt)

    # 0. Kabari dashboard: tugas diterima — tim berkumpul ke meja briefing
    await manager.broadcast({
        "action": "task_received",
        "agent": "SYSTEM",
        "source": source,
        "task": task_text[:160],
        "status": f"Tugas diterima dari {source}. Tim menuju meja briefing..."
    })
    await asyncio.sleep(2.5)  # waktu berjalan ke meja bundar

    # 1. MUSE (PM) planning — berpikir lewat Muse langsung (jembatan PM)
    await manager.broadcast({
        "agent": "MUSE",
        "badge": "PLANNING",
        "status": f"Dimas menerima instruksi dari {source}: '{task_text[:100]}'. Menyusun rencana per divisi..."
    })
    plan = await ask_pm("planning", task_text,
        f"Tugas: {task_text}\nBagi tugas ini menjadi subtugas untuk divisi: Backend, Frontend, IT Infra, Desain, Analis, Security. Ringkas maksimal 6 baris.",
        by_id["MUSE"]["persona"])
    await asyncio.sleep(1.5)

    # 2. Ketua mendispatch tugas ke tiap divisi — agen kembali ke meja kerjanya
    async def work(aid):
        a = by_id[aid]
        await manager.broadcast({
            "action": "dispatch",
            "from": "MUSE",
            "to": aid,
            "agent": aid,
            "badge": "DITUGASKAN",
            "status": f"Dimas menugaskan {a['name']} ({a['title']})..."
        })
        # beri waktu animasi tugas terbang dari ketua ke agen
        await asyncio.sleep(1.4)
        await manager.broadcast({
            "agent": aid,
            "badge": a["badge"],
            "status": f"{a['name']} ({a['division']}): mengerjakan di meja kerjanya..."
        })
        extra = ""
        if aid == "IT":
            extra = "\nKondisi server saat ini:\n" + await asyncio.to_thread(execute_ssh, "uptime")
        res = await think(a, f"Tugas: {task_text}\nRencana PM: {plan}{extra}")
        await manager.broadcast({
            "agent": aid,
            "badge": "SELESAI",
            "status": f"{a['name']}: selesai."
        })
        return (a, res)

    results = await asyncio.gather(*(work(aid) for aid in WORKERS))
    result_lines = [f"[{a['name']}/{a['division']}] {txt}" for a, txt in results]

    # 3. QC testing
    await manager.broadcast({
        "action": "dispatch",
        "from": "MUSE",
        "to": "QC",
        "agent": "QC",
        "badge": "DITUGASKAN",
        "status": "Dimas meminta QC memvalidasi hasil semua divisi..."
    })
    await asyncio.sleep(1.4)
    await manager.broadcast({
        "agent": "QC",
        "badge": "TESTING",
        "status": "QC: menguji & memvalidasi hasil semua divisi..."
    })
    qc_res = await think(by_id["QC"], "Validasi hasil kerja tim berikut:\n" + "\n".join(result_lines))
    await manager.broadcast({"agent": "QC", "badge": "SELESAI", "status": "QC: validasi selesai."})
    await asyncio.sleep(1)

    # 4. MUSE rangkuman akhir — lagi-lagi berpikir lewat Muse langsung
    await manager.broadcast({
        "agent": "MUSE",
        "badge": "PLANNING",
        "status": "Dimas menyusun laporan akhir untuk Insan..."
    })
    summary = await ask_pm("summary", task_text,
        f"Rangkum hasil akhir tim untuk tugas '{task_text}' (maksimal 6 baris):\n" + "\n".join(result_lines) + f"\n\nCatatan QC: {qc_res}",
        by_id["MUSE"]["persona"])

    # 5. Simpan hasil untuk polling / pengiriman ke WA
    per_agent = [(a["emoji"], a["name"], a["division"], txt) for a, txt in results]
    per_agent.append((by_id["QC"]["emoji"], by_id["QC"]["name"], by_id["QC"]["division"], qc_res))
    wa_message = format_wa_message(task_text, source, summary, per_agent)
    TASK_STATE["last"] = {
        "task": task_text,
        "source": source,
        "completed_at": datetime.now().isoformat(),
        "summary": " ".join(summary.split())[:600],
        "per_agent": [{"emoji": e, "name": n, "division": d, "text": " ".join(t.split())[:800]} for e, n, d, t in per_agent],
        "wa_message": wa_message,
    }
    TASK_STATE["active"] = False

    await manager.broadcast({
        "agent": "SYSTEM",
        "action": "completed",
        "status": "COMPLETED",
        "task": task_text,
        "result": summary[:400]
    })


@app.get("/api/agents")
async def get_agents():
    """Satu sumber data tim untuk frontend (nama, divisi, warna, posisi)."""
    return {"manager": MANAGER, "count": len(AGENTS), "team": AGENTS}


@app.get("/api/task-status")
async def task_status():
    """Status pipeline terakhir — untuk polling hasil (mis. diteruskan ke WA)."""
    return {
        "active": TASK_STATE["active"],
        "task": TASK_STATE["task"],
        "source": TASK_STATE["source"],
        "last": TASK_STATE["last"],
    }


@app.get("/api/rori-access")
async def rori_access_status():
    return {"enabled": rori_enabled()}


@app.post("/api/rori-access")
async def rori_access_set(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    enabled = bool(body.get("enabled", True))
    try:
        with open(RORI_FLAG_FILE, "w") as f:
            json.dump({"enabled": enabled}, f)
    except Exception as e:
        return {"status": "error", "message": str(e)}
    return {"status": "success", "enabled": enabled}


@app.get("/api/pm-pending")
async def pm_pending():
    """Permintaan berpikir ketua tim (MUSE) yang menunggu jawaban Muse langsung."""
    return {"pending": [r for r in PM_REQUESTS.values() if r["status"] == "pending"]}


@app.post("/api/pm-respond")
async def pm_respond(request: Request):
    """Muse (asisten utama Insan) menjawab permintaan berpikir ketua tim."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    rid = (body.get("id") or "").strip()
    text = (body.get("text") or "").strip()
    req = PM_REQUESTS.get(rid)
    if not req:
        return {"status": "error", "output": "Permintaan tidak ditemukan / sudah kedaluwarsa."}
    if not text:
        return {"status": "error", "output": "Jawaban kosong."}
    req["response"] = text
    req["status"] = "done"
    return {"status": "success"}


@app.post("/api/ssh")
async def ssh_terminal(request: Request):
    """Terminal SSH dari dashboard — tim (khususnya divisi IT) bisa masuk ke server."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    command = (body.get("command") or "").strip()
    if not command:
        return {"status": "error", "output": "Perintah kosong."}
    # batasan keamanan sederhana: blokir perintah berbahaya
    blocked = ["rm -rf /", "mkfs", ":(){", "dd if=", "shutdown", "reboot", "passwd"]
    if any(b in command for b in blocked):
        return {"status": "error", "output": "Perintah diblokir demi keamanan server."}
    output = await asyncio.to_thread(execute_ssh, command)
    return {"status": "success", "output": output[:3000]}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            try:
                data = await websocket.receive_text()
            except Exception:
                break
            try:
                request = json.loads(data)
            except Exception:
                continue
            if request.get("action") == "start":
                task_text = request.get("task", "Perintah Otomatis") or "Perintah Otomatis"
                if is_rori_task(task_text) and not rori_enabled():
                    try:
                        await websocket.send_json({"action": "rori_blocked", "message": "Akses Tim ASEP/Rori sedang DITUTUP oleh Insan (Owner). Tugas ditolak dan tidak dijalankan."})
                    except Exception:
                        pass
                else:
                    asyncio.create_task(process_multi_agent_pipeline(task_text, source="Web Dashboard"))
            elif request.get("action") == "ping":
                try:
                    await websocket.send_json({"action": "pong"})
                except Exception:
                    break
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)



@app.post("/api/client-diag")
async def client_diag(request: Request):
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    try:
        log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_diag.log")
        with open(log_path, "a") as f:
            f.write(json.dumps({"at": datetime.now().isoformat(), **payload}) + "\n")
    except Exception:
        pass
    return {"ok": True}

@app.post("/api/wa-webhook")
async def whatsapp_webhook(request: Request):
    """Endpoint untuk menerima perintah dari WhatsApp atau Muse eksternal."""
    try:
        body = await request.json()
    except Exception:
        body = {}

    pesan_wa = (
        body.get("task") or
        body.get("message") or
        body.get("text") or
        body.get("body") or
        body.get("command") or
        "Tugas dari WhatsApp"
    )

    asyncio.create_task(process_multi_agent_pipeline(pesan_wa, source="WhatsApp / Muse"))

    return {
        "status": "success",
        "message": "Perintah diterima, tim 8 agen mulai bekerja!",
        "task": pesan_wa
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=50392)
