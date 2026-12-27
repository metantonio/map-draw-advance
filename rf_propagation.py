"""
rf_propagation.py - Motor de Propagación RF con Interferencia Topográfica y Escala en dBu (dBµV/m)

Calcula la intensidad de campo eléctrico E (dBµV/m = dBu) a lo largo de perfiles topográficos reales:
- Obtiene elevaciones reales del terreno (DEM) mediante AWS Terrain Tiles (Terrarium, 30-75 m global)
  con caché local en disco y memoria, y respaldo con Open-Meteo Elevation API.
- Modela la curvatura terrestre efectiva (k = 4/3, R_eff ≈ 8495 km).
- Calcula pérdidas por difracción topográfica (ITU-R P.526 Bullington / Knife-Edge + obstrucción de zona de Fresnel).
- Calcula intensidad de campo en espacio libre + atenuación por entorno + difracción topográfica -> E (dBu).
- Determina el alcance efectivo recortado por el relieve para el umbral en dBu configurado.
"""

import os
import io
import math
import numpy as np
import requests
from PIL import Image

from distAndAngle import distanceAndAngle

EARTH_RADIUS_M = 6371008.8
EFFECTIVE_EARTH_RADIUS_M = EARTH_RADIUS_M * (4.0 / 3.0)  # k = 4/3 estándar RF
SPEED_OF_LIGHT_MHZ_M = 299.792458

TERRAIN_CACHE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '.terrain_cache'))

DEFAULT_RF_CONFIG = {
    'freq_mhz': 100.0,
    'tx_power_w': 1000.0,
    'tx_gain_dbi': 3.0,
    'tx_losses_db': 1.0,
    'tx_height_m': 30.0,
    'rx_height_m': 2.0,
    'environment': 'open',   # 'open', 'suburban', 'urban'
    'threshold_dbu': 60.0,
    'dbu_min': 40.0,
    'dbu_max': 100.0,
    'use_terrain': True,
}

ENVIRONMENT_CLUTTER_DB = {
    'open': 0.0,
    'rural': 2.0,
    'suburban': 8.0,
    'urban': 15.0,
}


def normalize_rf_config(rf_config=None):
    """Normaliza y valida los parámetros RF asegurando valores físicos seguros."""
    cfg = dict(DEFAULT_RF_CONFIG)
    if isinstance(rf_config, dict):
        for k in cfg:
            if k in rf_config and rf_config[k] is not None and rf_config[k] != '':
                if k == 'environment':
                    cfg[k] = str(rf_config[k]).strip().lower()
                elif k == 'use_terrain':
                    val = rf_config[k]
                    if isinstance(val, str):
                        cfg[k] = val.strip().lower() in ('true', '1', 'yes', 'on')
                    else:
                        cfg[k] = bool(val)
                else:
                    try:
                        cfg[k] = float(rf_config[k])
                    except (ValueError, TypeError):
                        pass

    cfg['freq_mhz'] = max(1.0, min(100000.0, cfg['freq_mhz']))
    cfg['tx_power_w'] = max(0.001, cfg['tx_power_w'])
    cfg['tx_height_m'] = max(1.0, cfg['tx_height_m'])
    cfg['rx_height_m'] = max(0.5, cfg['rx_height_m'])
    if cfg['dbu_max'] <= cfg['dbu_min'] + 5.0:
        cfg['dbu_max'] = cfg['dbu_min'] + 60.0
    if cfg['environment'] not in ENVIRONMENT_CLUTTER_DB:
        cfg['environment'] = 'open'
    return cfg


class TerrainElevationService:
    """
    Servicio de elevación del terreno con caché en disco + memoria.
    Usa AWS Terrarium DEM tiles (global, sin API key) con respaldo Open-Meteo.
    """

    def __init__(self, cache_dir=TERRAIN_CACHE_DIR):
        self.cache_dir = cache_dir
        self._tile_mem_cache = {}
        self._failed_tiles = set()
        self.last_source = "DEM Terrarium"
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
        except Exception:
            pass

    @staticmethod
    def _latlon_to_tile_float(lat, lon, zoom):
        lat_clamped = max(-85.0511, min(85.0511, float(lat)))
        lon_clamped = ((float(lon) + 180.0) % 360.0) - 180.0
        n = 2.0 ** zoom
        x = (lon_clamped + 180.0) / 360.0 * n
        lat_rad = math.radians(lat_clamped)
        y = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
        return x, y

    def _get_terrarium_tile(self, z, tx, ty):
        key = (z, tx, ty)
        if key in self._tile_mem_cache:
            return self._tile_mem_cache[key]
        if key in self._failed_tiles:
            return None

        cache_path = os.path.join(self.cache_dir, f"terrarium_z{z}_{tx}_{ty}.png")
        img = None

        if os.path.exists(cache_path):
            try:
                img = Image.open(cache_path).convert('RGB')
            except Exception:
                img = None

        if img is None:
            url = f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{tx}/{ty}.png"
            try:
                resp = requests.get(url, timeout=4.0)
                if resp.status_code == 200 and resp.content:
                    img = Image.open(io.BytesIO(resp.content)).convert('RGB')
                    try:
                        with open(cache_path, 'wb') as f:
                            f.write(resp.content)
                    except Exception:
                        pass
                else:
                    self._failed_tiles.add(key)
                    return None
            except Exception:
                self._failed_tiles.add(key)
                return None

        arr = np.asarray(img, dtype=np.float32)
        elev = (arr[:, :, 0] * 256.0 + arr[:, :, 1] + arr[:, :, 2] / 256.0) - 32768.0
        self._tile_mem_cache[key] = elev
        return elev

    def _sample_terrarium_batch(self, coords, zoom=11):
        """
        Obtiene elevaciones en metros para una lista de (lat, lon) usando Terrarium tiles
        con interpolación bilineal. Retorna (elevations_list, success_ratio).
        """
        if not coords:
            return [], 1.0

        # Precalcular tiles necesarios
        tile_coords = []
        needed_tiles = set()
        for lat, lon in coords:
            xf, yf = self._latlon_to_tile_float(lat, lon, zoom)
            tx = int(math.floor(xf))
            ty = int(math.floor(yf))
            px = (xf - tx) * 255.0
            py = (yf - ty) * 255.0
            tile_coords.append((tx, ty, px, py))
            needed_tiles.add((zoom, tx, ty))

        # Descargar / cargar tiles únicos (máx 16 tiles por seguridad de rendimiento)
        if len(needed_tiles) > 16 and zoom > 9:
            return self._sample_terrarium_batch(coords, zoom=zoom - 1)

        loaded = {}
        for z, tx, ty in needed_tiles:
            tile = self._get_terrarium_tile(z, tx, ty)
            if tile is not None:
                loaded[(tx, ty)] = tile

        if not loaded:
            return None, 0.0

        elevs = []
        hits = 0
        for tx, ty, px, py in tile_coords:
            tile = loaded.get((tx, ty))
            if tile is None:
                elevs.append(0.0)
                continue
            hits += 1
            x0 = max(0, min(255, int(math.floor(px))))
            y0 = max(0, min(255, int(math.floor(py))))
            x1 = min(255, x0 + 1)
            y1 = min(255, y0 + 1)
            dx = px - x0
            dy = py - y0

            v00 = float(tile[y0, x0])
            v10 = float(tile[y0, x1])
            v01 = float(tile[y1, x0])
            v11 = float(tile[y1, x1])
            val = (v00 * (1 - dx) * (1 - dy) +
                   v10 * dx * (1 - dy) +
                   v01 * (1 - dx) * dy +
                   v11 * dx * dy)
            elevs.append(val)

        return elevs, hits / float(len(coords))

    def _sample_open_meteo_batch(self, coords):
        """Respaldo usando Open-Meteo Elevation API en bloques de 90 puntos."""
        elevs = []
        try:
            batch_size = 90
            for start in range(0, len(coords), batch_size):
                chunk = coords[start:start + batch_size]
                lats = ",".join(f"{c[0]:.5f}" for c in chunk)
                lons = ",".join(f"{c[1]:.5f}" for c in chunk)
                url = f"https://api.open-meteo.com/v1/elevation?latitude={lats}&longitude={lons}"
                resp = requests.get(url, timeout=4.0)
                if resp.status_code != 200:
                    return None
                data = resp.json()
                vals = data.get('elevation')
                if not isinstance(vals, list) or len(vals) != len(chunk):
                    return None
                elevs.extend([float(v) if v is not None else 0.0 for v in vals])
            return elevs
        except Exception:
            return None

    def get_elevations(self, coords, max_dist_km=10.0, use_terrain=True):
        """
        Retorna una lista de elevaciones (m s.n.m.) para coords=[(lat, lon), ...].
        """
        if not coords:
            return []
        if not use_terrain:
            self.last_source = "Terreno Plano (Desactivado)"
            return [0.0] * len(coords)

        zoom = 12 if max_dist_km <= 6.0 else (11 if max_dist_km <= 35.0 else 10)
        elevs, ratio = self._sample_terrarium_batch(coords, zoom=zoom)
        if elevs is not None and ratio > 0.5:
            self.last_source = f"DEM Terrarium (z{zoom})"
            return elevs

        # Intentar respaldo Open-Meteo si Terrarium falló
        if len(coords) <= 360:
            om_elevs = self._sample_open_meteo_batch(coords)
            if om_elevs is not None:
                self.last_source = "DEM Open-Meteo"
                return om_elevs

        self.last_source = "Sin conexión DEM (Terreno Plano)"
        return [0.0] * len(coords)


# Instancia compartida para reutilizar caché de tiles entre llamadas
_terrain_service = TerrainElevationService()


def knife_edge_loss_db(nu):
    """
    Pérdida por difracción en filo de cuchillo ITU-R P.526 J(ν) en dB.
    """
    if nu <= -0.78:
        return 0.0
    term = math.sqrt((nu - 0.1) ** 2 + 1.0) + (nu - 0.1)
    if term <= 0.0:
        return 0.0
    return max(0.0, 6.9 + 20.0 * math.log10(term))


def compute_bullington_diffraction_loss(dists_m, elevs_m, h_tx_m, h_rx_m, wavelength_m):
    """
    Calcula la pérdida por difracción topográfica (dB) desde el índice 0 hasta cada
    punto i del perfil radial usando curvatura terrestre (k=4/3) y el método de
    filo de cuchillo equivalente de Bullington (ITU-R P.526) + intrusión de zona de Fresnel.

    Retorna (losses_db, obstructed_flags).
    """
    n = len(dists_m)
    losses = [0.0] * n
    obstructed = [False] * n
    if n < 2:
        return losses, obstructed

    h_tx_amsl = elevs_m[0] + h_tx_m

    for i in range(1, n):
        d_total = dists_m[i]
        if d_total <= 1.0 or i < 2:
            continue

        h_rx_amsl = elevs_m[i] + h_rx_m
        s_los = (h_rx_amsl - h_tx_amsl) / d_total

        max_nu = -10.0
        s_tx_max = -1e9
        s_rx_max = -1e9
        is_obstructed = False

        for k in range(1, i):
            d1 = dists_m[k]
            d2 = d_total - d1
            if d1 <= 0.5 or d2 <= 0.5:
                continue

            # Curvatura terrestre efectiva (k = 4/3)
            bulge = (d1 * d2) / (2.0 * EFFECTIVE_EARTH_RADIUS_M)
            z_eff = elevs_m[k] + bulge

            # Altura de la línea de vista en d1
            h_los = h_tx_amsl + s_los * d1
            h_obs = z_eff - h_los

            if h_obs > 0.0:
                is_obstructed = True

            # Parámetro de Fresnel-Kirchhoff en este punto
            nu_k = h_obs * math.sqrt((2.0 * d_total) / (wavelength_m * d1 * d2))
            if nu_k > max_nu:
                max_nu = nu_k

            # Pendientes de horizonte desde TX y RX para Bullington
            s_tx = (z_eff - h_tx_amsl) / d1
            if s_tx > s_tx_max:
                s_tx_max = s_tx

            s_rx = (z_eff - h_rx_amsl) / d2
            if s_rx > s_rx_max:
                s_rx_max = s_rx

        nu_eff = max_nu

        # Si hay obstrucción directa de línea de vista, calcular filo de cuchillo equivalente de Bullington
        if is_obstructed and (s_tx_max + s_rx_max) > 1e-9:
            d_b = (h_rx_amsl - h_tx_amsl + s_rx_max * d_total) / (s_tx_max + s_rx_max)
            d_b = max(0.01 * d_total, min(0.99 * d_total, d_b))
            h_b_amsl = h_tx_amsl + s_tx_max * d_b
            h_b_obs = h_b_amsl - (h_tx_amsl + s_los * d_b)
            if h_b_obs > 0.0:
                nu_b = h_b_obs * math.sqrt((2.0 * d_total) / (wavelength_m * d_b * (d_total - d_b)))
                if nu_b > nu_eff:
                    nu_eff = nu_b

        losses[i] = round(knife_edge_loss_db(nu_eff), 2)
        obstructed[i] = is_obstructed

    return losses, obstructed


def free_space_field_dbu(eirp_w, dist_m):
    """
    Intensidad de campo eléctrico en espacio libre E_fs en dBµV/m (dBu):
    E_fs(dBu) = 134.7712 + 10*log10(EIRP_W) - 20*log10(d_m)
    Verificación: para ERP = 1 kW (EIRP = 1640 W) a 1 km -> 106.92 dBu.
    """
    d_safe = max(10.0, float(dist_m))
    return 134.7712125 + 10.0 * math.log10(max(1e-6, eirp_w)) - 20.0 * math.log10(d_safe)


def compute_pattern_rf_coverage(lat_c, lon_c, angulos, distancias, rf_config=None, num_samples=28):
    """
    Calcula la cobertura RF topográfica completa en dBu para un patrón de radiación:
    1. Evalúa el perfil topográfico y campo E (dBu) en cada radial definido por el usuario.
    2. Determina el alcance efectivo recortado por topografía según `threshold_dbu`.
    3. Genera una malla polar densa (hasta 36 azimuts × num_samples) para el mapa de calor en dBu,
       permitiendo visualizar sombras reales de montañas y valles en el mapa.

    Retorna dict con:
      - 'radials': lista de dicts por radial del usuario (angle, nominal_dist_km, effective_dist_km,
                   edge_dbu, max_diff_loss_db, obstructed, tx_elev_m, rx_elev_m, tip_lat, tip_lon, eff_lat, eff_lon)
      - 'effective_angles': lista de ángulos
      - 'effective_distances': lista de alcances efectivos en km (limitados por topografía + umbral dBu)
      - 'heatmap_points': lista de [lat, lon, weight_0_1] escalada según [dbu_min, dbu_max]
      - 'tx_elev_m': elevación en metros del transmisor
      - 'eirp_w': EIRP en Watts
      - 'eirp_dbm': EIRP en dBm
      - 'terrain_source': fuente DEM utilizada
      - 'rf_config': configuración normalizada utilizada
    """
    cfg = normalize_rf_config(rf_config)
    freq_mhz = cfg['freq_mhz']
    wavelength_m = SPEED_OF_LIGHT_MHZ_M / freq_mhz
    eirp_w = cfg['tx_power_w'] * (10.0 ** ((cfg['tx_gain_dbi'] - cfg['tx_losses_db']) / 10.0))
    eirp_dbm = 10.0 * math.log10(eirp_w * 1000.0)
    clutter_db = ENVIRONMENT_CLUTTER_DB.get(cfg['environment'], 0.0)
    threshold_dbu = cfg['threshold_dbu']
    dbu_min = cfg['dbu_min']
    dbu_max = cfg['dbu_max']
    dbu_span = max(1.0, dbu_max - dbu_min)

    if not angulos or not distancias:
        return {
            'radials': [],
            'effective_angles': [],
            'effective_distances': [],
            'heatmap_points': [],
            'tx_elev_m': 0.0,
            'eirp_w': eirp_w,
            'eirp_dbm': eirp_dbm,
            'terrain_source': _terrain_service.last_source,
            'rf_config': cfg,
        }

    # Construir lista de azimuts a muestrear: todos los radiales del usuario + relleno angular para heatmap 2D
    pairs = sorted(zip([float(a) for a in angulos], [max(0.05, float(d)) for d in distancias]), key=lambda x: x[0])
    max_dist_km = max(d for _, d in pairs)

    # Generar azimuts interpolados para el heatmap (cada ~10º dentro del arco del patrón)
    user_angs = [p[0] for p in pairs]
    user_dists = [p[1] for p in pairs]
    span = user_angs[-1] - user_angs[0]
    is_full_circle = (len(user_angs) >= 3) and (
        span >= 300.0 or (360.0 - span) <= (user_angs[1] - user_angs[0]) * 1.5
    )

    dense_rays = []  # (angle, max_d_km, is_user_radial, user_idx)
    for idx, (a, d) in enumerate(pairs):
        dense_rays.append((a, d, True, idx))

    if len(pairs) >= 2:
        interp_pairs = list(pairs)
        if is_full_circle and interp_pairs[-1][0] < 360.0:
            interp_pairs.append((interp_pairs[0][0] + 360.0, interp_pairs[0][1]))
        for i in range(len(interp_pairs) - 1):
            a1, d1 = interp_pairs[i]
            a2, d2 = interp_pairs[i + 1]
            da = a2 - a1
            if da > 12.0:
                n_sub = max(1, min(12, int(round(da / 10.0)) - 1))
                for s in range(1, n_sub + 1):
                    t = s / float(n_sub + 1)
                    a_sub = (a1 + t * da) % 360.0
                    d_sub = d1 + t * (d2 - d1)
                    dense_rays.append((a_sub, d_sub, False, -1))

    # Generar todas las coordenadas de muestreo en un solo lote para máxima velocidad DEM
    all_sample_coords = [(lat_c, lon_c)]  # índice 0 = centro TX
    ray_sample_slices = []

    for a, d_km, is_user, u_idx in dense_rays:
        n_pts = num_samples if is_user else max(16, num_samples - 8)
        start_idx = len(all_sample_coords)
        ray_dists_m = [0.0]
        for s in range(1, n_pts + 1):
            dist_k = (s / float(n_pts)) * d_km
            lat_s, lon_s = distanceAndAngle(lat_c, lon_c, a, dist_k)
            all_sample_coords.append((lat_s, lon_s))
            ray_dists_m.append(dist_k * 1000.0)
        ray_sample_slices.append((a, d_km, is_user, u_idx, start_idx, n_pts, ray_dists_m))

    # Consultar elevaciones reales en un solo batch
    all_elevs = _terrain_service.get_elevations(
        all_sample_coords,
        max_dist_km=max_dist_km,
        use_terrain=cfg['use_terrain']
    )
    tx_elev_m = all_elevs[0] if all_elevs else 0.0

    user_radial_results = [None] * len(pairs)
    heatmap_points = []

    # Punto central TX en heatmap (campo máximo normalizado)
    center_dbu = free_space_field_dbu(eirp_w, 50.0) - clutter_db
    center_w = max(0.05, min(1.0, (center_dbu - dbu_min) / dbu_span))
    heatmap_points.append([lat_c, lon_c, round(center_w, 4)])

    for a, d_km, is_user, u_idx, start_idx, n_pts, ray_dists_m in ray_sample_slices:
        elevs_profile = [tx_elev_m] + all_elevs[start_idx:start_idx + n_pts]
        diff_losses, obs_flags = compute_bullington_diffraction_loss(
            ray_dists_m, elevs_profile, cfg['tx_height_m'], cfg['rx_height_m'], wavelength_m
        )

        dbu_profile = [center_dbu]
        for s in range(1, n_pts + 1):
            e_fs = free_space_field_dbu(eirp_w, ray_dists_m[s])
            e_dbu = e_fs - diff_losses[s] - clutter_db
            dbu_profile.append(e_dbu)

            # Añadir al heatmap si el campo supera o está cerca del mínimo de la escala dBu
            if e_dbu >= dbu_min:
                norm_w = max(0.02, min(1.0, (e_dbu - dbu_min) / dbu_span))
                lat_s, lon_s = all_sample_coords[start_idx + s - 1]
                heatmap_points.append([lat_s, lon_s, round(norm_w, 4)])

        if is_user:
            # Calcular alcance efectivo donde E >= threshold_dbu (primer cruce sostenido o último punto válido)
            eff_dist_km = 0.05
            for s in range(1, n_pts + 1):
                if dbu_profile[s] >= threshold_dbu:
                    eff_dist_km = ray_dists_m[s] / 1000.0
                else:
                    # Interpolación lineal en el primer punto donde cae bajo el umbral
                    if s > 1 and dbu_profile[s - 1] >= threshold_dbu:
                        dv = dbu_profile[s - 1] - dbu_profile[s]
                        if dv > 0.01:
                            frac = (dbu_profile[s - 1] - threshold_dbu) / dv
                            d_prev = ray_dists_m[s - 1] / 1000.0
                            d_curr = ray_dists_m[s] / 1000.0
                            eff_dist_km = d_prev + max(0.0, min(1.0, frac)) * (d_curr - d_prev)
                    break

            eff_dist_km = max(0.05, min(d_km, round(eff_dist_km, 3)))
            tip_lat, tip_lon = all_sample_coords[start_idx + n_pts - 1]
            eff_lat, eff_lon = distanceAndAngle(lat_c, lon_c, a, eff_dist_km)

            user_radial_results[u_idx] = {
                'angle': a,
                'nominal_dist_km': round(d_km, 3),
                'effective_dist_km': eff_dist_km,
                'edge_dbu': round(dbu_profile[-1], 1),
                'max_diff_loss_db': round(max(diff_losses), 1),
                'edge_diff_loss_db': round(diff_losses[-1], 1),
                'obstructed': any(obs_flags),
                'tx_elev_m': round(tx_elev_m, 1),
                'rx_elev_m': round(elevs_profile[-1], 1),
                'tip_lat': tip_lat,
                'tip_lon': tip_lon,
                'eff_lat': eff_lat,
                'eff_lon': eff_lon,
            }

    effective_angles = [r['angle'] for r in user_radial_results if r is not None]
    effective_distances = [r['effective_dist_km'] for r in user_radial_results if r is not None]

    return {
        'radials': [r for r in user_radial_results if r is not None],
        'effective_angles': effective_angles,
        'effective_distances': effective_distances,
        'heatmap_points': heatmap_points,
        'tx_elev_m': round(tx_elev_m, 1),
        'eirp_w': round(eirp_w, 1),
        'eirp_dbm': round(eirp_dbm, 1),
        'terrain_source': _terrain_service.last_source,
        'rf_config': cfg,
    }
