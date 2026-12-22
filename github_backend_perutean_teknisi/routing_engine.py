"""
routing_engine.py

Mesin pemrosesan data tiket dan perhitungan pembagian rute teknisi lapangan.
Tahapan pemrosesan meliputi normalisasi koordinat, perhitungan matriks jarak
geografis Haversine, pembagian kuota order seimbang per teknisi, serta optimasi
urutan kunjungan untuk meminimalkan jarak tempuh.
"""

import io
import math
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from k_means_constrained import KMeansConstrained

R_EARTH_KM = 6371.0
DEFAULT_DEPOT = [-6.9140, 107.6550]
TICKET_COLUMNS = ["no_tiket", "id_tiket", "titik_distribusi", "alamat", "latitude", "longitude", "jarak_depot_km"]


def haversine_matrix(coords: List[List[float]]) -> np.ndarray:
    """Menghitung matriks jarak Haversine berpasangan (km) untuk daftar [lat, lon]."""
    c = np.radians(np.asarray(coords, dtype=float))
    lat = c[:, 0][:, None]
    lon = c[:, 1][:, None]
    a = (
        np.sin((lat - lat.T) / 2.0) ** 2
        + np.cos(lat) * np.cos(lat.T) * np.sin((lon - lon.T) / 2.0) ** 2
    )
    return 2.0 * R_EARTH_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def haversine_point(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, l1, p2, l2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dphi = p2 - p1
    dl = l2 - l1
    a = math.sin(dphi / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * R_EARTH_KM * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def empty_tickets_dataframe() -> pd.DataFrame:
    return pd.DataFrame(columns=TICKET_COLUMNS)


def _normalize_df(df: pd.DataFrame, depot: Optional[List[float]] = None) -> pd.DataFrame:
    dpt = depot or list(DEFAULT_DEPOT)
    df = df.copy()
    if len(df) == 0:
        return empty_tickets_dataframe()

    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
    df = df.dropna(subset=["latitude", "longitude"]).reset_index(drop=True)

    df["no_tiket"] = [str(i + 1) for i in range(len(df))]
    df["id_tiket"] = df["id_tiket"].fillna("").astype(str).replace({"": "-"})
    df["titik_distribusi"] = df["titik_distribusi"].fillna("-").astype(str).replace({"": "-"})
    df["alamat"] = df["alamat"].fillna("-").astype(str).replace({"": "-"})
    df["jarak_depot_km"] = [
        round(haversine_point(dpt[0], dpt[1], float(r.latitude), float(r.longitude)), 3)
        for r in df.itertuples()
    ]
    return df[TICKET_COLUMNS]


def load_tickets_dataframe(raw_bytes: Optional[bytes] = None, filename: str = "", csv_path: str = "") -> pd.DataFrame:
    """Membaca berkas CSV/XLSX lalu menormalisasi nama kolom ke skema standar backend."""
    if raw_bytes is not None:
        lower = filename.lower()
        if lower.endswith(".xlsx") or lower.endswith(".xls"):
            df = pd.read_excel(io.BytesIO(raw_bytes))
        else:
            df = pd.read_csv(io.BytesIO(raw_bytes))
    else:
        df = pd.read_csv(csv_path)

    df = df.copy()
    lat_col = next((c for c in ["latitude", "lat_clean", "lat", "Latitude"] if c in df.columns), None)
    lon_col = next((c for c in ["longitude", "lon_clean", "lon", "lng", "Longitude"] if c in df.columns), None)
    if not lat_col or not lon_col:
        raise ValueError("File harus memiliki kolom koordinat 'latitude'/'lat' dan 'longitude'/'lon'.")

    df["latitude"] = pd.to_numeric(df[lat_col], errors="coerce")
    df["longitude"] = pd.to_numeric(df[lon_col], errors="coerce")
    df = df.dropna(subset=["latitude", "longitude"]).reset_index(drop=True)
    if len(df) < 1:
        raise ValueError("File tidak memiliki baris koordinat yang valid.")

    id_col = next((c for c in ["id_tiket", "wo", "ticket_id", "id", "ID_Tiket"] if c in df.columns), None)
    odp_col = next((c for c in ["titik_distribusi", "odp", "dp", "ODP"] if c in df.columns), None)
    addr_col = next((c for c in ["alamat", "address", "lokasi", "Alamat"] if c in df.columns), None)

    out = pd.DataFrame()
    out["no_tiket"] = [str(i + 1) for i in range(len(df))]
    out["id_tiket"] = df[id_col].fillna("").astype(str) if id_col else [f"WO-{i + 1:04d}" for i in range(len(df))]
    out["titik_distribusi"] = df[odp_col].fillna("-").astype(str) if odp_col else "-"
    out["alamat"] = df[addr_col].fillna("-").astype(str) if addr_col else "-"
    out["latitude"] = df["latitude"]
    out["longitude"] = df["longitude"]
    out["jarak_depot_km"] = 0.0
    return _normalize_df(out)


def append_ticket(
    df: pd.DataFrame,
    latitude: float,
    longitude: float,
    id_tiket: str = "",
    titik_distribusi: str = "-",
    alamat: str = "-",
    depot: Optional[List[float]] = None,
) -> pd.DataFrame:
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        raise ValueError("Koordinat latitude/longitude di luar jangkauan valid.")
    next_idx = len(df) + 1
    clean_id = id_tiket.strip() or f"WO-{next_idx:04d}"
    clean_odp = titik_distribusi.strip() or "-"
    clean_addr = alamat.strip() or f"Titik Koordinat {latitude:.5f}, {longitude:.5f}"
    new_row = pd.DataFrame([{
        "no_tiket": str(next_idx),
        "id_tiket": clean_id,
        "titik_distribusi": clean_odp,
        "alamat": clean_addr,
        "latitude": float(latitude),
        "longitude": float(longitude),
        "jarak_depot_km": 0.0,
    }])
    combined = pd.concat([df, new_row], ignore_index=True) if len(df) else new_row
    return _normalize_df(combined, depot=depot)


def parse_bulk_lines(df: pd.DataFrame, raw_text: str, depot: Optional[List[float]] = None) -> Tuple[pd.DataFrame, int]:
    """Mem-parsing input massal beberapa baris koordinat (koma, titik koma, atau tab)."""
    added = 0
    cur_df = df.copy()
    for line in raw_text.splitlines():
        s = line.strip()
        if not s:
            continue
        sep = "\t" if "\t" in s else (";" if ";" in s else ",")
        parts = [p.strip() for p in s.split(sep)]
        if len(parts) == 2:
            lat_s, lon_s = parts[0], parts[1]
            id_t, odp, addr = "", "-", "-"
        elif len(parts) == 3:
            id_t, lat_s, lon_s = parts[0], parts[1], parts[2]
            odp, addr = "-", "-"
        elif len(parts) == 4:
            id_t, odp, lat_s, lon_s = parts[0], parts[1], parts[2], parts[3]
            addr = "-"
        elif len(parts) >= 5:
            id_t, odp = parts[0], parts[1]
            lat_s, lon_s = parts[-2], parts[-1]
            addr = ", ".join(parts[2:-2]).strip() or "-"
        else:
            raise ValueError(f"Format baris tidak dikenali: '{s}'")

        try:
            lat_v = float(lat_s.replace(",", "."))
            lon_v = float(lon_s.replace(",", "."))
        except ValueError as exc:
            raise ValueError(f"Angka koordinat tidak valid pada baris: '{s}'") from exc

        cur_df = append_ticket(cur_df, lat_v, lon_v, id_t, odp, addr, depot=depot)
        added += 1

    if added == 0:
        raise ValueError("Tidak ada baris koordinat yang ditemukan.")
    return cur_df, added


def remove_ticket(df: pd.DataFrame, index_1based: int, depot: Optional[List[float]] = None) -> pd.DataFrame:
    if index_1based < 1 or index_1based > len(df):
        raise IndexError("Nomor tiket tidak ditemukan.")
    kept = df.drop(df.index[index_1based - 1]).reset_index(drop=True)
    return _normalize_df(kept, depot=depot)


def dataset_summary(df: pd.DataFrame, depot: List[float]) -> Dict[str, Any]:
    norm = _normalize_df(df, depot=depot)
    dists = norm["jarak_depot_km"].astype(float).tolist() if len(norm) else []
    n = len(norm)
    return {
        "total_tickets": n,
        "unique_coords": int(len(norm[["latitude", "longitude"]].drop_duplicates())) if n else 0,
        "depot": depot,
        "max_dist_km": round(max(dists), 2) if dists else 0.0,
        "avg_dist_km": round(sum(dists) / len(dists), 2) if dists else 0.0,
        "tickets": [
            {
                "index_1based": i + 1,
                "no_tiket": str(r.no_tiket),
                "id_tiket": str(r.id_tiket),
                "titik_distribusi": str(r.titik_distribusi),
                "alamat": str(r.alamat),
                "latitude": float(r.latitude),
                "longitude": float(r.longitude),
                "jarak_depot_km": float(r.jarak_depot_km),
            }
            for i, r in enumerate(norm.itertuples())
        ],
    }


def route_length(route: List[int], dist: np.ndarray, depot: int = 0) -> float:
    if not route:
        return 0.0
    d = dist[depot, route[0]] + dist[route[-1], depot]
    for a, b in zip(route[:-1], route[1:]):
        d += dist[a, b]
    return float(d)


def nearest_neighbor(points: List[int], dist: np.ndarray, depot: int = 0) -> List[int]:
    unvisited = set(points)
    cur, tour = depot, []
    while unvisited:
        nxt = min(unvisited, key=lambda x: dist[cur, x])
        tour.append(nxt)
        unvisited.remove(nxt)
        cur = nxt
    return tour


def two_opt(route: List[int], dist: np.ndarray, depot: int = 0, max_passes: int = 200) -> List[int]:
    if len(route) < 3:
        return list(route)
    p = [depot] + list(route) + [depot]
    for _ in range(max_passes):
        improved = False
        for i in range(1, len(p) - 2):
            for j in range(i + 1, len(p) - 1):
                delta = (
                    dist[p[i - 1], p[j]]
                    + dist[p[i], p[j + 1]]
                    - dist[p[i - 1], p[i]]
                    - dist[p[j], p[j + 1]]
                )
                if delta < -1e-9:
                    p[i : j + 1] = p[i : j + 1][::-1]
                    improved = True
        if not improved:
            break
    return p[1:-1]


def solve_tsp_2opt(points_idx: List[int], dist: np.ndarray, depot: int = 0) -> List[int]:
    if len(points_idx) <= 1:
        return list(points_idx)
    return two_opt(nearest_neighbor(points_idx, dist, depot), dist, depot)


def _objective(lens: List[float], lam: float = 1.0) -> float:
    return float(sum(lens) + lam * max(lens))


def _insertion_cost(route: List[int], p: int, dist: np.ndarray) -> Tuple[float, int]:
    if not route:
        return 2.0 * float(dist[0, p]), 0
    best_c = float(dist[0, p] + dist[p, route[0]] - dist[0, route[0]])
    best_pos = 0
    for i in range(len(route) - 1):
        c = float(dist[route[i], p] + dist[p, route[i + 1]] - dist[route[i], route[i + 1]])
        if c < best_c:
            best_c, best_pos = c, i + 1
    c = float(dist[route[-1], p] + dist[p, 0] - dist[route[-1], 0])
    if c < best_c:
        best_c, best_pos = c, len(route)
    return best_c, best_pos


def _removal_gain(route: List[int], pos: int, dist: np.ndarray) -> float:
    p = route[pos]
    prev = route[pos - 1] if pos > 0 else 0
    nxt = route[pos + 1] if pos < len(route) - 1 else 0
    return float(dist[prev, p] + dist[p, nxt] - dist[prev, nxt])


def _neighbors(dist: np.ndarray, n: int, nn_k: int) -> Dict[int, List[int]]:
    effective_k = min(nn_k, max(1, n - 1))
    return {
        p: [int(q) + 1 for q in np.argsort(dist[p, 1:])[: effective_k + 1] if int(q) + 1 != p][:effective_k]
        for p in range(1, n + 1)
    }


def _init_balanced_clusters(coords: np.ndarray, dist: np.ndarray, k: int, floor_q: int, ceil_q: int, seed: int = 42) -> List[List[int]]:
    labels = KMeansConstrained(
        n_clusters=k, size_min=floor_q, size_max=ceil_q, random_state=seed
    ).fit_predict(coords)
    return [solve_tsp_2opt([i + 1 for i, lbl in enumerate(labels) if lbl == t], dist) for t in range(k)]


def _balance_and_optimize_routes(
    coords: np.ndarray,
    dist: np.ndarray,
    k: int,
    iters: int = 80000,
    t0_factor: float = 0.005,
    t_end_factor: float = 0.001,
    nn_k: int = 6,
    seed: int = 42,
    lam: float = 1.0,
    time_limit: float = 8.0,
) -> List[List[int]]:
    """Menyeimbangkan beban tugas dan jarak tempuh antar teknisi lalu merapikan urutan rute."""
    t_start = time.time()
    n = len(coords)

    if k == 1:
        return [solve_tsp_2opt(list(range(1, n + 1)), dist)]

    floor_q, ceil_q = n // k, math.ceil(n / k)
    routes0 = _init_balanced_clusters(coords, dist, k, floor_q, ceil_q, seed=seed)
    if n <= k:
        return routes0

    eff_iters = iters if n >= 30 else min(iters, max(2500, n * 600))
    neigh = _neighbors(dist, n, min(nn_k, max(1, n - 1)))
    rng = np.random.default_rng(seed)

    rs = [list(r) for r in routes0]
    ls = [route_length(r, dist) for r in rs]
    wh = {p: ri for ri, r in enumerate(rs) for p in r}

    cur_f = _objective(ls, lam)
    best_f, best_rs = cur_f, [list(r) for r in rs]
    T = max(1e-6, t0_factor * cur_f)
    alpha = t_end_factor ** (1.0 / max(1, eff_iters))
    pts = np.arange(1, n + 1)

    for it in range(eff_iters):
        if it % 1024 == 0 and (time.time() - t_start) > time_limit:
            break
        T *= alpha
        a = int(pts[rng.integers(n)])
        ia = wh[a]
        nb = neigh[a]
        if not nb:
            continue
        b = nb[int(rng.integers(len(nb)))]
        ib = wh[b]
        if ib == ia:
            continue
        pos_a = rs[ia].index(a)
        gain_a = _removal_gain(rs[ia], pos_a, dist)
        new_ls = list(ls)

        if rng.random() < 0.5 and len(rs[ia]) - 1 >= floor_q and len(rs[ib]) + 1 <= ceil_q:
            kind = "relocate"
            cost, ins = _insertion_cost(rs[ib], a, dist)
            new_ls[ia] = ls[ia] - gain_a
            new_ls[ib] = ls[ib] + cost
        else:
            kind = "swap"
            pos_b = rs[ib].index(b)
            gain_b = _removal_gain(rs[ib], pos_b, dist)
            ra = rs[ia][:pos_a] + rs[ia][pos_a + 1 :]
            rb = rs[ib][:pos_b] + rs[ib][pos_b + 1 :]
            cost_b, ins_b = _insertion_cost(ra, b, dist)
            cost_a, ins_a = _insertion_cost(rb, a, dist)
            new_ls[ia] = ls[ia] - gain_a + cost_b
            new_ls[ib] = ls[ib] - gain_b + cost_a

        new_f = _objective(new_ls, lam)
        delta = new_f - cur_f
        if delta < 0 or rng.random() < math.exp(-delta / max(T, 1e-12)):
            if kind == "relocate":
                rs[ia].pop(pos_a)
                rs[ib].insert(ins, a)
                wh[a] = ib
            else:
                ra.insert(ins_b, b)
                rb.insert(ins_a, a)
                rs[ia], rs[ib] = ra, rb
                wh[a], wh[b] = ib, ia
            ls, cur_f = new_ls, new_f
            if cur_f < best_f - 1e-9:
                best_f, best_rs = cur_f, [list(r) for r in rs]

    return [two_opt(r, dist) for r in best_rs]


def _format_whatsapp_message(tech_name: str, dist_km: float, stops: List[Dict[str, Any]]) -> str:
    lines = [
        f"*PENUGASAN RUTE {tech_name.upper()}*",
        f"Total Tugas: {len(stops)} tiket | Estimasi Jarak: {dist_km:.2f} km",
        "",
    ]
    for s in stops:
        odp_part = f" ({s['titik_distribusi']})" if s["titik_distribusi"] not in ("", "-") else ""
        lines.append(
            f"{s['seq']}. *{s['id_tiket']}*{odp_part}\n"
            f"   Alamat: {s['alamat']}\n"
            f"   Maps: https://www.google.com/maps?q={s['latitude']:.6f},{s['longitude']:.6f}"
        )
    return "\n".join(lines)


def optimize_koorlap_routes(
    df: pd.DataFrame,
    k: int = 5,
    depot: Optional[List[float]] = None,
    tech_names: Optional[List[str]] = None,
) -> Dict[str, Any]:
    t0 = time.time()
    depot_coord = depot or list(DEFAULT_DEPOT)
    norm = _normalize_df(df, depot=depot_coord)
    n = len(norm)
    if n == 0:
        raise ValueError("Daftar tiket masih kosong. Tambahkan tiket atau muat data terlebih dahulu.")
    if k < 1:
        raise ValueError("Jumlah teknisi minimal 1 orang.")
    if k > n:
        raise ValueError(f"Jumlah teknisi ({k}) tidak boleh melebihi jumlah tiket aktif ({n}).")

    coords = norm[["latitude", "longitude"]].values.astype(float)
    dist = haversine_matrix([depot_coord] + coords.tolist())
    route_groups = _balance_and_optimize_routes(coords, dist, k)

    names: List[str] = []
    provided = [nm.strip() for nm in (tech_names or []) if nm.strip()]
    for i in range(k):
        names.append(provided[i] if i < len(provided) else f"Teknisi {i + 1}")

    routes_detail = []
    km_list = []
    cnt_list = []
    for tid, pts in enumerate(route_groups):
        route_dist = round(route_length(pts, dist), 2)
        km_list.append(route_dist)
        cnt_list.append(len(pts))
        stops = []
        for seq, t_idx in enumerate(pts, start=1):
            row = norm.iloc[t_idx - 1]
            lat_f = float(row["latitude"])
            lon_f = float(row["longitude"])
            stops.append(
                {
                    "seq": seq,
                    "index_1based": int(t_idx),
                    "id_tiket": str(row["id_tiket"]),
                    "titik_distribusi": str(row["titik_distribusi"]),
                    "alamat": str(row["alamat"]),
                    "latitude": lat_f,
                    "longitude": lon_f,
                    "jarak_depot_km": float(row["jarak_depot_km"]),
                    "maps_url": f"https://www.google.com/maps?q={lat_f:.6f},{lon_f:.6f}",
                }
            )
        routes_detail.append(
            {
                "tech_id": tid + 1,
                "tech_name": names[tid],
                "distance_km": route_dist,
                "ticket_count": len(stops),
                "wa_message": _format_whatsapp_message(names[tid], route_dist, stops),
                "stops": stops,
            }
        )

    total_km = round(sum(km_list), 2)
    max_km = round(max(km_list), 2) if km_list else 0.0
    min_km = round(min(km_list), 2) if km_list else 0.0
    avg_km = round(total_km / k, 2) if k > 0 else 0.0
    floor_q, ceil_q = divmod(n, k)

    return {
        "config": {
            "n_tickets": n,
            "k": k,
            "depot": depot_coord,
            "quota_label": f"{floor_q} tiket/teknisi" if ceil_q == 0 else f"{floor_q}–{floor_q + 1} tiket/teknisi",
        },
        "summary": {
            "total_tickets": n,
            "k": k,
            "total_km": total_km,
            "max_km": max_km,
            "min_km": min_km,
            "avg_km": avg_km,
            "runtime_s": round(time.time() - t0, 2),
        },
        "routes": routes_detail,
    }
