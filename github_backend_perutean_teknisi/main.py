import csv
import io
import os
from typing import List, Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

import routing_engine as re_eng

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV = os.path.join(BASE_DIR, "sample_tickets_dummy.csv")

app = FastAPI(
    title="Backend API Pembagian Tugas & Perutean Teknisi Lapangan",
    description=(
        "Layanan REST API backend (FastAPI) untuk menerima data koordinat order pasang baru, "
        "menyeimbangkan kuota tugas antar teknisi, menyusun urutan rute kunjungan, "
        "serta menyediakan keluaran JSON, CSV, dan format pesan WhatsApp siap integrasi frontend."
    ),
    version="1.0.0",
)

cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATE = {
    "dataset_name": "Data Simulasi Dummy Bandung (12 Titik)",
    "depot": list(re_eng.DEFAULT_DEPOT),
    "df": re_eng.load_tickets_dataframe(csv_path=DEFAULT_CSV),
    "last_result": None,
}


class AddTicketRequest(BaseModel):
    id_tiket: str = ""
    titik_distribusi: str = "-"
    alamat: str = "-"
    latitude: float
    longitude: float


class BulkTicketsRequest(BaseModel):
    raw_text: str


class RouteRequest(BaseModel):
    k: int = Field(default=3, ge=1, le=10)
    depot_lat: float = Field(default=-6.9140)
    depot_lon: float = Field(default=107.6550)
    tech_names: Optional[List[str]] = None


@app.get("/")
def service_info():
    return {
        "service": "Backend API Perutean Teknisi Lapangan",
        "module_scope": "Backend REST API & Routing Engine (Integrasi Frontend Terpisah)",
        "author": "Rafi Hady Alghazy (2307151)",
        "version": "1.0.0",
        "docs_url": "/docs",
        "redoc_url": "/redoc",
        "health_url": "/health",
        "endpoints": [
            "GET /api/tickets",
            "POST /api/tickets/add",
            "POST /api/tickets/bulk",
            "DELETE /api/tickets/{index_1based}",
            "POST /api/tickets/clear",
            "POST /api/tickets/upload",
            "POST /api/tickets/load-sample",
            "POST /api/route",
            "GET /api/export/csv",
            "GET /api/export/json",
        ],
    }


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "dataset_name": STATE["dataset_name"],
        "tickets_loaded": len(STATE["df"]),
        "depot": STATE["depot"],
    }


@app.get("/api/tickets")
def get_tickets(depot_lat: float = -6.9140, depot_lon: float = 107.6550):
    STATE["depot"] = [depot_lat, depot_lon]
    summary = re_eng.dataset_summary(STATE["df"], STATE["depot"])
    summary["dataset_name"] = STATE["dataset_name"]
    return summary


@app.post("/api/tickets/add")
def add_manual_ticket(req: AddTicketRequest):
    try:
        STATE["df"] = re_eng.append_ticket(
            STATE["df"],
            latitude=req.latitude,
            longitude=req.longitude,
            id_tiket=req.id_tiket,
            titik_distribusi=req.titik_distribusi,
            alamat=req.alamat,
            depot=STATE["depot"],
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if STATE["dataset_name"].startswith("Daftar Kosong"):
        STATE["dataset_name"] = "Input Manual"
    STATE["last_result"] = None
    summary = re_eng.dataset_summary(STATE["df"], STATE["depot"])
    summary["dataset_name"] = STATE["dataset_name"]
    return summary


@app.post("/api/tickets/bulk")
def add_bulk_tickets(req: BulkTicketsRequest):
    try:
        new_df, added = re_eng.parse_bulk_lines(STATE["df"], req.raw_text, depot=STATE["depot"])
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    STATE["df"] = new_df
    if STATE["dataset_name"].startswith("Daftar Kosong"):
        STATE["dataset_name"] = "Input Massal"
    STATE["last_result"] = None
    summary = re_eng.dataset_summary(STATE["df"], STATE["depot"])
    summary["dataset_name"] = STATE["dataset_name"]
    summary["added_count"] = added
    return summary


@app.delete("/api/tickets/{index_1based}")
def delete_ticket(index_1based: int):
    try:
        STATE["df"] = re_eng.remove_ticket(STATE["df"], index_1based, depot=STATE["depot"])
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    STATE["last_result"] = None
    summary = re_eng.dataset_summary(STATE["df"], STATE["depot"])
    summary["dataset_name"] = STATE["dataset_name"]
    return summary


@app.post("/api/tickets/clear")
def clear_tickets():
    STATE["df"] = re_eng.empty_tickets_dataframe()
    STATE["dataset_name"] = "Daftar Kosong (Siap Input Manual)"
    STATE["last_result"] = None
    summary = re_eng.dataset_summary(STATE["df"], STATE["depot"])
    summary["dataset_name"] = STATE["dataset_name"]
    return summary


@app.post("/api/tickets/upload")
async def upload_tickets(file: UploadFile = File(...)):
    raw = await file.read()
    try:
        df = re_eng.load_tickets_dataframe(raw_bytes=raw, filename=file.filename or "upload.csv")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal membaca file: {exc}")
    STATE["df"] = df
    STATE["dataset_name"] = file.filename or "File Unggahan"
    STATE["last_result"] = None
    summary = re_eng.dataset_summary(STATE["df"], STATE["depot"])
    summary["dataset_name"] = STATE["dataset_name"]
    return summary


@app.post("/api/tickets/load-sample")
def load_sample_tickets():
    STATE["df"] = re_eng.load_tickets_dataframe(csv_path=DEFAULT_CSV)
    STATE["dataset_name"] = "Data Simulasi Dummy Bandung (12 Titik)"
    STATE["last_result"] = None
    summary = re_eng.dataset_summary(STATE["df"], STATE["depot"])
    summary["dataset_name"] = STATE["dataset_name"]
    return summary


@app.post("/api/route")
def generate_routes(req: RouteRequest):
    STATE["depot"] = [req.depot_lat, req.depot_lon]
    try:
        res = re_eng.optimize_koorlap_routes(
            STATE["df"],
            k=req.k,
            depot=STATE["depot"],
            tech_names=req.tech_names,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    res["dataset_name"] = STATE["dataset_name"]
    STATE["last_result"] = res
    return res


@app.get("/api/export/csv")
def export_csv(tech_id: Optional[int] = Query(default=None)):
    res = STATE.get("last_result")
    if not res:
        res = re_eng.optimize_koorlap_routes(STATE["df"], k=min(3, max(1, len(STATE["df"]))), depot=STATE["depot"])
        STATE["last_result"] = res

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Teknisi",
            "Total_Jarak_Teknisi_km",
            "Urutan_Kunjungan",
            "ID_Tiket",
            "ODP",
            "Alamat",
            "Latitude",
            "Longitude",
            "Jarak_STO_km",
            "Google_Maps",
        ]
    )
    for route in res["routes"]:
        if tech_id is not None and route["tech_id"] != tech_id:
            continue
        for stop in route["stops"]:
            writer.writerow(
                [
                    route["tech_name"],
                    route["distance_km"],
                    stop["seq"],
                    stop["id_tiket"],
                    stop["titik_distribusi"],
                    stop["alamat"],
                    stop["latitude"],
                    stop["longitude"],
                    stop["jarak_depot_km"],
                    stop["maps_url"],
                ]
            )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="jadwal_rute_teknisi.csv"'},
    )


@app.get("/api/export/json")
def export_json(tech_id: Optional[int] = Query(default=None)):
    res = STATE.get("last_result")
    if not res:
        res = re_eng.optimize_koorlap_routes(STATE["df"], k=min(3, max(1, len(STATE["df"]))), depot=STATE["depot"])
        STATE["last_result"] = res

    routes = res["routes"]
    if tech_id is not None:
        routes = [r for r in routes if r["tech_id"] == tech_id]

    payload = {
        "dataset": STATE["dataset_name"],
        "config": res["config"],
        "summary": res["summary"],
        "routes": routes,
    }
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": 'attachment; filename="jadwal_rute_teknisi.json"'},
    )
