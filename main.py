import os
import sys
import math
import re
import numpy as np
import pandas as pd
import folium
from folium import plugins
from folium.plugins import MeasureControl, MiniMap, HeatMap, Fullscreen, Draw
import itertools

from functions import excel_Localizacion, save_csv, excel_Linea, excel_Circulo, excel_PuntoDistAng
from eqa2utm import gms2utm, utm2gms
from distAndAngle import distanceAndAngle, distance2points, distanceAndAngleInterpolation, haversine_distance, rf_signal_decay, smooth_radiation_perimeter
from rf_propagation import compute_pattern_rf_coverage, normalize_rf_config
from scaletemplate import leyenda

def formatoMouse(my_map):
    formatter = "function(num) {return L.Util.formatNum(num, 6) + ' º ';};"
    return plugins.MousePosition(
        position='topright',
        separator=' | ',
        empty_string='NaN',
        lng_first=True,
        num_digits=6,
        prefix='Coordenadas:',
        lat_formatter=formatter,
        lng_formatter=formatter,
    ).add_to(my_map)

def agregar_grilla(group, grid_step=1.0, bounds=None, coord_system='wgs84'):
    """
    Genera una grilla visible con líneas contrastadas y etiquetas de coordenadas en los bordes del plano (WGS-84 o UTM).
    """
    try:
        step = float(grid_step) if float(grid_step) > 0 else 1.0
    except (ValueError, TypeError):
        step = 1.0

    if bounds:
        min_lat = max(-89.9, bounds[0][0])
        max_lat = min(89.9, bounds[1][0])
        min_lon = max(-179.9, bounds[0][1])
        max_lon = min(179.9, bounds[1][1])
    else:
        min_lat, max_lat = -85.0, 85.0
        min_lon, max_lon = -180.0, 180.0

    system = str(coord_system).lower()

    if system == 'utm':
        # Grilla UTM
        lat_ctr = (min_lat + max_lat) / 2.0
        lon_ctr = (min_lon + max_lon) / 2.0
        n_ctr, e_ctr, huso = gms2utm(lat_ctr, lon_ctr)

        n_sw, e_sw, _ = gms2utm(min_lat, min_lon)
        n_ne, e_ne, _ = gms2utm(max_lat, max_lon)

        min_e, max_e = min(e_sw, e_ne), max(e_sw, e_ne)
        min_n, max_n = min(n_sw, n_ne), max(n_sw, n_ne)

        if step <= 0.001: step_m = 100
        elif step <= 0.005: step_m = 500
        elif step <= 0.01: step_m = 1000
        elif step <= 0.05: step_m = 5000
        elif step <= 0.1: step_m = 10000
        elif step <= 0.5: step_m = 50000
        elif step <= 1.0: step_m = 100000
        else: step_m = 500000

        start_e = math.floor(min_e / step_m) * step_m
        end_e = math.ceil(max_e / step_m) * step_m
        start_n = math.floor(min_n / step_m) * step_m
        end_n = math.ceil(max_n / step_m) * step_m

        e_steps = np.arange(start_e, end_e + step_m * 0.5, step_m)
        n_steps = np.arange(start_n, end_n + step_m * 0.5, step_m)

        max_l = 100
        if len(e_steps) > max_l: e_steps = e_steps[::int(len(e_steps)/max_l) + 1]
        if len(n_steps) > max_l: n_steps = n_steps[::int(len(n_steps)/max_l) + 1]

        # Líneas Verticales UTM (Este)
        for e_val in e_steps:
            lat1, lon1 = utm2gms(start_n, e_val, huso)
            lat2, lon2 = utm2gms(end_n, e_val, huso)

            folium.PolyLine(
                [[lat1, lon1], [lat2, lon2]],
                weight=1.5,
                color="#059669",
                opacity=0.6,
                dash_array="4, 4",
                tooltip=f"UTM Este: {e_val:.0f} m (Huso {huso})"
            ).add_to(group)

            # Etiqueta en Borde Superior
            folium.Marker(
                [lat2, lon2],
                icon=folium.DivIcon(
                    class_name="grid-edge-marker",
                    icon_size=None,
                    html=f'<div class="grid-edge-label grid-edge-top">E: {e_val:.0f} m</div>'
                )
            ).add_to(group)

            # Etiqueta en Borde Inferior
            folium.Marker(
                [lat1, lon1],
                icon=folium.DivIcon(
                    class_name="grid-edge-marker",
                    icon_size=None,
                    html=f'<div class="grid-edge-label grid-edge-bottom">E: {e_val:.0f} m</div>'
                )
            ).add_to(group)

        # Líneas Horizontales UTM (Norte)
        for n_val in n_steps:
            lat1, lon1 = utm2gms(n_val, start_e, huso)
            lat2, lon2 = utm2gms(n_val, end_e, huso)

            folium.PolyLine(
                [[lat1, lon1], [lat2, lon2]],
                weight=1.5,
                color="#059669",
                opacity=0.6,
                dash_array="4, 4",
                tooltip=f"UTM Norte: {n_val:.0f} m (Huso {huso})"
            ).add_to(group)

            # Etiqueta en Borde Izquierdo
            folium.Marker(
                [lat1, lon1],
                icon=folium.DivIcon(
                    class_name="grid-edge-marker",
                    icon_size=None,
                    html=f'<div class="grid-edge-label grid-edge-left">N: {n_val:.0f} m</div>'
                )
            ).add_to(group)

            # Etiqueta en Borde Derecho
            folium.Marker(
                [lat2, lon2],
                icon=folium.DivIcon(
                    class_name="grid-edge-marker",
                    icon_size=None,
                    html=f'<div class="grid-edge-label grid-edge-right">N: {n_val:.0f} m</div>'
                )
            ).add_to(group)

    else:
        # Grilla WGS-84
        start_lat = math.floor(min_lat / step) * step
        end_lat = math.ceil(max_lat / step) * step
        start_lon = math.floor(min_lon / step) * step
        end_lon = math.ceil(max_lon / step) * step

        lat_steps = np.arange(start_lat, end_lat + step * 0.5, step)
        lon_steps = np.arange(start_lon, end_lon + step * 0.5, step)

        max_lines = 100
        if len(lat_steps) > max_lines: lat_steps = lat_steps[::int(len(lat_steps)/max_lines) + 1]
        if len(lon_steps) > max_lines: lon_steps = lon_steps[::int(len(lon_steps)/max_lines) + 1]

        # Líneas de Latitud (Horizontales)
        for lat in lat_steps:
            lat_val = round(float(lat), 6)
            folium.PolyLine(
                [[lat_val, start_lon], [lat_val, end_lon]],
                weight=1.5,
                color="#2563eb",
                opacity=0.6,
                dash_array="4, 4",
                tooltip=f"Latitud: {lat_val:.4f}º"
            ).add_to(group)

            hemi_n = 'N' if lat_val >= 0 else 'S'
            lbl_lat = f"{abs(lat_val):.4f}º {hemi_n}"

            # Etiqueta Borde Izquierdo
            folium.Marker(
                [lat_val, start_lon],
                icon=folium.DivIcon(
                    class_name="grid-edge-marker",
                    icon_size=None,
                    html=f'<div class="grid-edge-label grid-edge-left">{lbl_lat}</div>'
                )
            ).add_to(group)

            # Etiqueta Borde Derecho
            folium.Marker(
                [lat_val, end_lon],
                icon=folium.DivIcon(
                    class_name="grid-edge-marker",
                    icon_size=None,
                    html=f'<div class="grid-edge-label grid-edge-right">{lbl_lat}</div>'
                )
            ).add_to(group)

        # Líneas de Longitud (Verticales)
        for lon in lon_steps:
            lon_val = round(float(lon), 6)
            folium.PolyLine(
                [[start_lat, lon_val], [end_lat, lon_val]],
                weight=1.5,
                color="#2563eb",
                opacity=0.6,
                dash_array="4, 4",
                tooltip=f"Longitud: {lon_val:.4f}º"
            ).add_to(group)

            hemi_e = 'E' if lon_val >= 0 else 'W'
            lbl_lon = f"{abs(lon_val):.4f}º {hemi_e}"

            # Etiqueta Borde Superior
            folium.Marker(
                [end_lat, lon_val],
                icon=folium.DivIcon(
                    class_name="grid-edge-marker",
                    icon_size=None,
                    html=f'<div class="grid-edge-label grid-edge-top">{lbl_lon}</div>'
                )
            ).add_to(group)

            # Etiqueta Borde Inferior
            folium.Marker(
                [start_lat, lon_val],
                icon=folium.DivIcon(
                    class_name="grid-edge-marker",
                    icon_size=None,
                    html=f'<div class="grid-edge-label grid-edge-bottom">{lbl_lon}</div>'
                )
            ).add_to(group)

def build_folium_map(data_localizacion, data_linea, data_circulo, data_radiacion, grid_step=1.0, coord_system='wgs84', show_perimeter_markers=False, cajetin_info=None, rf_config=None, output_file='Mapa.html'):
    """
    Construye y guarda el mapa Folium con marcadores de perímetro opcionales, etiquetas visibles bajo marcadores,
    cálculo de propagación RF topográfica en dBu (ITU-R P.526) y datos del Cajetín de Plano.
    """
    rf_cfg = normalize_rf_config(rf_config)
    all_coords = []
    default_location = [10.4806, -66.9036]

    # Extraer arrays de datos
    norte_GMS = [row['norte'] for row in data_localizacion]
    este_GMS = [row['este'] for row in data_localizacion]
    coordenadas = [[row['norte'], row['este']] for row in data_localizacion]
    colorM = [row.get('color', 'blue') for row in data_localizacion]
    tipoIcon = [row.get('tipo', 'Default') for row in data_localizacion]
    direccion = [row.get('direccion', '') for row in data_localizacion]
    sobrenombre = [row.get('sobrenombre', f'Punto_{i+1}') for i, row in enumerate(data_localizacion)]

    norte_GMSL = [row['norte'] for row in data_linea]
    este_GMSL = [row['este'] for row in data_linea]
    coordenadasL = [[row['norte'], row['este']] for row in data_linea]

    norte_GMSC = [row['norte'] for row in data_circulo]
    este_GMSC = [row['este'] for row in data_circulo]
    coordenadasC = [[row['norte'], row['este']] for row in data_circulo]
    radio = [row.get('radio', 100.0) for row in data_circulo]

    # Transformación a UTM
    df_loc, df_lin, df_cir, df_rad_g, df_rad_utm = pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    puntos_cajetin = []
    if norte_GMS:
        n_utm, e_utm, h_utm = zip(*[gms2utm(n, e) for n, e in zip(norte_GMS, este_GMS)])
        df_loc = pd.DataFrame({'Norte': n_utm, 'Este': e_utm, 'Huso': h_utm})

        for i in range(len(norte_GMS)):
            if abs(norte_GMS[i]) > 0.0001 and abs(este_GMS[i]) > 0.0001:
                puntos_cajetin.append({
                    'nombre': sobrenombre[i] if i < len(sobrenombre) else f"Punto_{i+1}",
                    'wgs84': f"{norte_GMS[i]:.5f}º, {este_GMS[i]:.5f}º",
                    'utm': f"{n_utm[i]:.0f} N, {e_utm[i]:.0f} E ({h_utm[i]})"
                })

    if norte_GMSL:
        n_utm, e_utm, h_utm = zip(*[gms2utm(n, e) for n, e in zip(norte_GMSL, este_GMSL)])
        df_lin = pd.DataFrame({'Norte': n_utm, 'Este': e_utm, 'Huso': h_utm})

    if norte_GMSC:
        n_utm, e_utm, h_utm = zip(*[gms2utm(n, e) for n, e in zip(norte_GMSC, este_GMSC)])
        df_cir = pd.DataFrame({'Norte': n_utm, 'Este': e_utm, 'Huso': h_utm})

    # Agrupar data_radiacion por Patrón
    PALETA_PATRONES = ['#8e44ad', '#e74c3c', '#2980b9', '#27ae60', '#e67e22', '#16a085', '#d35400', '#2c3e50', '#f39c12']
    patrones_dict = {}

    for row in data_radiacion:
        n_c = float(row.get('norte', 0.0))
        e_c = float(row.get('este', 0.0))
        ang = float(row.get('angulo', 0.0))
        dist = float(row.get('distancia', 1.0))
        etiq = str(row.get('etiqueta', '')).strip()
        color_user = str(row.get('color', '')).strip()

        # Buscar si ya existe un patrón coincidente (mismo centro y misma etiqueta si especificada)
        found_key = None
        for pkey, pval in patrones_dict.items():
            same_center = (abs(pval['centro'][0] - n_c) < 0.0001 and abs(pval['centro'][1] - e_c) < 0.0001)
            base_p = re.sub(r'_\d+$', '', pval['raw_etiqueta']).strip() if pval['raw_etiqueta'] else ''
            base_e = re.sub(r'_\d+$', '', etiq).strip() if etiq else ''
            same_label = (pval['raw_etiqueta'] == etiq or (base_p and base_p == base_e)) if (etiq and pval['raw_etiqueta']) else True
            
            if same_center and same_label:
                found_key = pkey
                break

        if found_key:
            key = found_key
        else:
            p_idx = len(patrones_dict) + 1
            key = f"patron_{p_idx}"
            clean_etiq = re.sub(r'_\d+$', '', etiq).strip() if etiq else ''
            display_label = clean_etiq if clean_etiq else (etiq if etiq else f"Patrón {p_idx}")
            color = color_user if color_user else PALETA_PATRONES[(p_idx - 1) % len(PALETA_PATRONES)]

            patrones_dict[key] = {
                'key': key,
                'etiqueta': display_label,
                'raw_etiqueta': etiq,
                'color': color,
                'centro': [n_c, e_c],
                'angulos': [],
                'distancias': []
            }

        if color_user:
            patrones_dict[key]['color'] = color_user

        patrones_dict[key]['angulos'].append(ang)
        patrones_dict[key]['distancias'].append(dist)

    norte_GMSP2, este_GMSP2, dataHeatMap = [], [], []
    patrones_cajetin = []
    terrain_source_used = "DEM Terrarium"
    eirp_dbm_summary = None

    all_rad_n2, all_rad_e2, all_rad_ang, all_rad_dist, all_rad_patron = [], [], [], [], []
    all_rad_eff_dist, all_rad_edge_dbu, all_rad_diff_db = [], [], []

    for pkey, p in patrones_dict.items():
        n_c, e_c = p['centro'][0], p['centro'][1]

        # Cálculo de propagación RF con interferencia topográfica (DEM + ITU-R P.526) en dBu
        rf_res = compute_pattern_rf_coverage(n_c, e_c, p['angulos'], p['distancias'], rf_config=rf_cfg)
        p['rf_result'] = rf_res
        terrain_source_used = rf_res.get('terrain_source', terrain_source_used)
        eirp_dbm_summary = rf_res.get('eirp_dbm', eirp_dbm_summary)

        eff_dists = rf_res.get('effective_distances', [])
        max_d_eff = max(eff_dists) if eff_dists else (max(p['distancias']) if p['distancias'] else 0.0)
        max_d_nom = max(p['distancias']) if p['distancias'] else 0.0

        if abs(n_c) > 0.0001 and abs(e_c) > 0.0001:
            n_utm, e_utm, h_utm = gms2utm(n_c, e_c)
            patrones_cajetin.append({
                'etiqueta': p['etiqueta'],
                'color': p['color'],
                'wgs84': f"{n_c:.5f}º, {e_c:.5f}º",
                'utm': f"{n_utm:.0f} N, {e_utm:.0f} E ({h_utm})",
                'max_dist': f"{max_d_eff:.2f} km (nom. {max_d_nom:.2f} km)"
            })

        for r in rf_res.get('radials', []):
            n2, e2 = r['eff_lat'], r['eff_lon']
            norte_GMSP2.append(n2)
            este_GMSP2.append(e2)
            all_rad_n2.append(n2)
            all_rad_e2.append(e2)
            all_rad_ang.append(r['angle'])
            all_rad_dist.append(r['nominal_dist_km'])
            all_rad_eff_dist.append(r['effective_dist_km'])
            all_rad_edge_dbu.append(r['edge_dbu'])
            all_rad_diff_db.append(r['max_diff_loss_db'])
            all_rad_patron.append(p['etiqueta'])

        for hpt in rf_res.get('heatmap_points', []):
            dataHeatMap.append(hpt)

    if all_rad_n2:
        df_rad_g = pd.DataFrame({
            'Patron': all_rad_patron,
            'Norte Latitud(deg)': all_rad_n2,
            'Este Longitud(deg)': all_rad_e2,
            'Angulo (deg)': all_rad_ang,
            'Distancia Nominal (km)': all_rad_dist,
            'Alcance Topografico (km)': all_rad_eff_dist,
            'Campo Borde (dBu)': all_rad_edge_dbu,
            'Difraccion Max (dB)': all_rad_diff_db
        })
        n_utm, e_utm, h_utm = zip(*[gms2utm(n, e) for n, e in zip(all_rad_n2, all_rad_e2)])
        df_rad_utm = pd.DataFrame({
            'Patron': all_rad_patron,
            'Norte': n_utm,
            'Este': e_utm,
            'Huso': h_utm,
            'Angulo (deg)': all_rad_ang,
            'Alcance Topografico (km)': all_rad_eff_dist,
            'Campo Borde (dBu)': all_rad_edge_dbu
        })

    # Exportar Excel UTM
    try:
        sheets_written = False
        with pd.ExcelWriter('resultsUTM.xlsx', mode='w', engine='openpyxl') as writer:
            if not df_loc.empty:
                df_loc.to_excel(writer, sheet_name="LOCALIZACION")
                sheets_written = True
            if not df_lin.empty:
                df_lin.to_excel(writer, sheet_name="LINEA")
                sheets_written = True
            if not df_cir.empty:
                df_cir.to_excel(writer, sheet_name="CIRCULO")
                sheets_written = True
            if not df_rad_g.empty:
                df_rad_g.to_excel(writer, sheet_name="P_DIST_ANG_G")
                sheets_written = True
            if not df_rad_utm.empty:
                df_rad_utm.to_excel(writer, sheet_name="P_DIST_ANG_UTM")
                sheets_written = True
            if not sheets_written:
                pd.DataFrame({'Info': ['Sin datos']}).to_excel(writer, sheet_name="DATOS")
    except Exception as e:
        print(f"[!] No se pudo guardar resultsUTM.xlsx: {e}")

    # Filtrar coordenadas válidas
    valid_initial = [c for c in coordenadas if abs(c[0]) > 0.0001 and abs(c[1]) > 0.0001]
    if not valid_initial:
        valid_initial = [c for c in coordenadasL if abs(c[0]) > 0.0001 and abs(c[1]) > 0.0001]
    
    initial_center = valid_initial[0] if valid_initial else default_location

    # Inicializar Folium Map con tiles=None y Zoom Suave Intermedio (zoom_snap=0.25)
    myMap = folium.Map(location=initial_center, zoom_start=12, control_scale=False, tiles=None, zoom_snap=0.25, zoom_delta=0.25)

    # Añadir Capas Base Estándar
    folium.TileLayer('openstreetmap', name='OpenStreetMap (Estándar)').add_to(myMap)
    folium.TileLayer('cartodbpositron', name='CartoDB Positron (Modo Claro)').add_to(myMap)
    folium.TileLayer('cartodbdarkmatter', name='CartoDB Dark Matter (Modo Oscuro)').add_to(myMap)

    folium.TileLayer(
        tiles='https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
        attr='Esri World Imagery',
        name='Esri Satellite HD',
        overlay=False,
        control=True
    ).add_to(myMap)

    folium.TileLayer(
        tiles='https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}',
        attr='Esri World Topo Map',
        name='Esri Topográfico',
        overlay=False,
        control=True
    ).add_to(myMap)

    folium.raster_layers.TileLayer(
        tiles="https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}",
        attr="Google Maps",
        name="Google Satellite",
        max_zoom=20,
        overlay=False,
        control=True,
    ).add_to(myMap)

    folium.raster_layers.TileLayer(
        tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
        attr="Google Maps",
        name="Google Maps (Calles)",
        max_zoom=20,
        overlay=False,
        control=True,
    ).add_to(myMap)

    # GRUPOS DE CAPAS DE ELEMENTOS
    fg_localizacion = folium.FeatureGroup(name="📍 Puntos de Localización")
    fg_lineas = folium.FeatureGroup(name="📏 Polilíneas")
    fg_circulos = folium.FeatureGroup(name="⭕ Círculos")
    fg_perimetro = folium.FeatureGroup(name=f"🚩 Contorno RF Topográfico (≥ {rf_cfg['threshold_dbu']:.0f} dBu)", show=True)
    fg_perimetro_marcadores = folium.FeatureGroup(name="📌 Vértices Contorno RF (Marcadores)", show=show_perimeter_markers)
    fg_heatmap = folium.FeatureGroup(name="🔥 Campo Eléctrico RF Topográfico (dBu)", show=bool(dataHeatMap))
    grid_sys_lbl = "UTM (m)" if coord_system.lower() == "utm" else "WGS-84 (º)"
    fg_grilla = folium.FeatureGroup(name=f"🌐 Grilla {grid_sys_lbl}", show=True)

    # 1. Puntos Localización (CON ETIQUETAS PERMANENTES VISIBLES DEBAJO DEL MARCADOR)
    if coordenadas:
        for i in range(len(coordenadas)):
            if abs(coordenadas[i][0]) > 0.0001 and abs(coordenadas[i][1]) > 0.0001:
                all_coords.append(coordenadas[i])
                icon_color = colorM[i] if i < len(colorM) and str(colorM[i]) != 'nan' and colorM[i] in ['red', 'blue', 'green', 'purple', 'orange', 'darkred', 'lightred', 'beige', 'darkblue', 'darkgreen', 'cadetblue', 'darkpurple', 'white', 'pink', 'lightblue', 'lightgreen', 'gray', 'black', 'lightgray'] else 'blue'
                tipo = tipoIcon[i] if i < len(tipoIcon) else 'Default'
                dir_icon = direccion[i] if i < len(direccion) else ''
                nombre = sobrenombre[i] if i < len(sobrenombre) else f"Punto_{i+1}"

                if tipo != "Default" and dir_icon and os.path.exists(dir_icon):
                    icon_obj = folium.features.CustomIcon(dir_icon, icon_size=(40, 40))
                else:
                    icon_obj = folium.Icon(color=icon_color, icon='info-sign')

                popup_html = f"""
                <div style="font-family: sans-serif; min-width: 180px;">
                    <h4 style="margin: 0 0 8px 0; color: #2c3e50;">📍 {nombre}</h4>
                    <table style="width: 100%; border-collapse: collapse; font-size: 12px;">
                        <tr><td><b>Latitud:</b></td><td>{coordenadas[i][0]:.6f} º</td></tr>
                        <tr><td><b>Longitud:</b></td><td>{coordenadas[i][1]:.6f} º</td></tr>
                        <tr><td><b>Índice:</b></td><td>#{i+1}</td></tr>
                    </table>
                </div>
                """

                # Tooltip permanente posicionado debajo del marcador
                perm_tooltip = folium.Tooltip(
                    text=f"<b>{nombre}</b>",
                    permanent=True,
                    direction="bottom",
                    offset=[0, 10],
                    style="background-color: rgba(255, 255, 255, 0.92); border: 1px solid #1e293b; border-radius: 4px; color: #0f172a; font-weight: bold; font-size: 11px; padding: 2px 6px; box-shadow: 0 2px 6px rgba(0,0,0,0.25);"
                )

                folium.Marker(
                    coordenadas[i],
                    icon=icon_obj,
                    popup=folium.Popup(popup_html, max_width=300),
                    tooltip=perm_tooltip
                ).add_to(fg_localizacion)

    # 2. Marcadores del perímetro de radiación (Capa Independiente Opcional)
    if norte_GMSP2:
        for i in range(len(norte_GMSP2)):
            coord = [norte_GMSP2[i], este_GMSP2[i]]
            if abs(coord[0]) > 0.0001 and abs(coord[1]) > 0.0001:
                all_coords.append(coord)
                folium.Marker(
                    coord,
                    icon=folium.Icon(color='red', icon='crosshairs', prefix='fa'),
                    popup=f"Vértice Radiación #{i+1}<br>N: {coord[0]:.6f}º<br>E: {coord[1]:.6f}º<br>Atenuación RF: 0%",
                    tooltip=f"Perímetro RF #{i+1}"
                ).add_to(fg_perimetro_marcadores)

    # 3. Polilíneas
    valid_L = [c for c in coordenadasL if abs(c[0]) > 0.0001 and abs(c[1]) > 0.0001]
    if valid_L:
        for c in valid_L: all_coords.append(c)
        dist_linea = []
        for i in range(len(valid_L) - 1):
            d_km = haversine_distance(valid_L[i], valid_L[i+1])
            dist_linea.append(round(d_km, 3))

        folium.PolyLine(
            valid_L,
            color="#e74c3c",
            weight=3.5,
            opacity=0.9,
            popup=f"<b>Polilínea Principal</b><br>Tramos (km): {dist_linea}<br>Total: {sum(dist_linea):.2f} km",
            tooltip="Línea trazada"
        ).add_to(fg_lineas)

    # 4. Perímetro de Radiación Topográfico en dBu con CURVAS SUAVES (por cada Patrón)
    if patrones_dict:
        for pkey, p in patrones_dict.items():
            lat_c, lon_c = p['centro'][0], p['centro'][1]
            rf_res = p.get('rf_result') or {}
            radials = rf_res.get('radials', [])
            if abs(lat_c) > 0.0001 and abs(lon_c) > 0.0001 and radials:
                patron_color = p['color']
                thr_dbu = rf_cfg['threshold_dbu']

                # Trazar los rayos individuales con información de campo dBu y difracción topográfica
                for i, r in enumerate(radials):
                    a_ray = r['angle']
                    d_nom = r['nominal_dist_km']
                    d_eff = r['effective_dist_km']
                    obs_txt = "⛰️ Obstruido por relieve" if r['obstructed'] else "✅ Línea de vista (LOS)"
                    folium.PolyLine(
                        [[lat_c, lon_c], [r['eff_lat'], r['eff_lon']]],
                        color=patron_color,
                        weight=2.0,
                        opacity=0.8,
                        dash_array='4, 4',
                        popup=(
                            f"<b>Radial #{i+1} ({p['etiqueta']})</b><br>"
                            f"Azimut: <b>{a_ray}º</b><br>"
                            f"Alcance efectivo (≥ {thr_dbu:.0f} dBu): <b>{d_eff:.2f} km</b> (nom. {d_nom:.2f} km)<br>"
                            f"Campo en borde nominal: <b>{r['edge_dbu']:.1f} dBu</b><br>"
                            f"Difracción topográfica máx: <b>{r['max_diff_loss_db']:.1f} dB</b><br>"
                            f"Elevación TX / RX: {r['tx_elev_m']:.0f} m / {r['rx_elev_m']:.0f} m<br>"
                            f"Estado: {obs_txt}"
                        ),
                        tooltip=f"Radial #{i+1}: {a_ray}º · {d_eff:.2f} km ({r['edge_dbu']:.1f} dBu · Difr. {r['max_diff_loss_db']:.1f} dB)"
                    ).add_to(fg_perimetro)

                eff_angs = rf_res.get('effective_angles', p['angulos'])
                eff_dists = rf_res.get('effective_distances', p['distancias'])
                smooth_eff_coords = smooth_radiation_perimeter(lat_c, lon_c, eff_angs, eff_dists)
                for sc in smooth_eff_coords:
                    all_coords.append(sc)

                # Referencia nominal sutil (punteada) para comparar contra el recorte topográfico
                smooth_nom_coords = smooth_radiation_perimeter(lat_c, lon_c, p['angulos'], p['distancias'])
                if smooth_nom_coords:
                    folium.PolyLine(
                        smooth_nom_coords,
                        color=patron_color,
                        weight=1.5,
                        opacity=0.4,
                        dash_array='6, 6',
                        tooltip=f"Alcance nominal sin recorte — {p['etiqueta']}"
                    ).add_to(fg_perimetro)

                max_d_eff = max(eff_dists) if eff_dists else 0.0
                obs_count = sum(1 for r in radials if r['obstructed'])

                folium.PolyLine(
                    smooth_eff_coords,
                    color=patron_color,
                    weight=3.5,
                    opacity=0.95,
                    smooth_factor=1.0,
                    popup=(
                        f"<b>Contorno RF Topográfico: {p['etiqueta']}</b><br>"
                        f"Umbral de cobertura: <b>≥ {thr_dbu:.0f} dBu</b><br>"
                        f"Frecuencia: {rf_cfg['freq_mhz']:.1f} MHz · EIRP: {rf_res.get('eirp_dbm', 0):.1f} dBm<br>"
                        f"Centro: {lat_c:.5f}º, {lon_c:.5f}º ({rf_res.get('tx_elev_m', 0):.0f} m s.n.m.)<br>"
                        f"Alcance Máx Efectivo: <b>{max_d_eff:.2f} km</b><br>"
                        f"Radiales obstruidos: {obs_count}/{len(radials)}<br>"
                        f"Fuente Topografía: {terrain_source_used}"
                    ),
                    tooltip=f"Contorno ≥ {thr_dbu:.0f} dBu — {p['etiqueta']}"
                ).add_to(fg_perimetro)

    # 5. Círculos
    if coordenadasC:
        for i in range(len(coordenadasC)):
            if abs(coordenadasC[i][0]) > 0.0001 and abs(coordenadasC[i][1]) > 0.0001:
                all_coords.append(coordenadasC[i])
                rad = radio[i] if i < len(radio) else 100
                folium.Circle(
                    coordenadasC[i],
                    radius=rad,
                    popup=f"<b>Círculo #{i+1}</b><br>Centro: {coordenadasC[i]}<br>Radio: {rad} m",
                    color='#3498db',
                    fill_color='#3498db',
                    fill=True,
                    fill_opacity=0.3
                ).add_to(fg_circulos)

    # 6. Heatmap de Intensidad de Campo Eléctrico en dBu (con sombras topográficas reales)
    if dataHeatMap:
        HeatMap(
            dataHeatMap,
            name="Campo Eléctrico RF (dBu)",
            min_opacity=0.25,
            radius=26,
            blur=18,
            max_zoom=18,
            gradient={0.0: '#ffcdfd', 0.25: '#819fdd', 0.5: '#00af50', 0.75: '#ffff00', 1.0: '#ff0000'}
        ).add_to(fg_heatmap)

    rf_summary = {
        'freq_mhz': rf_cfg['freq_mhz'],
        'tx_power_w': rf_cfg['tx_power_w'],
        'eirp_dbm': eirp_dbm_summary if eirp_dbm_summary is not None else round(10.0 * math.log10(rf_cfg['tx_power_w'] * 1000.0) + rf_cfg['tx_gain_dbi'] - rf_cfg['tx_losses_db'], 1),
        'threshold_dbu': rf_cfg['threshold_dbu'],
        'dbu_min': rf_cfg['dbu_min'],
        'dbu_max': rf_cfg['dbu_max'],
        'environment': rf_cfg['environment'],
        'use_terrain': rf_cfg['use_terrain'],
        'terrain_source': terrain_source_used,
    }

    leyenda(myMap, cajetin_info=cajetin_info, puntos_cajetin=puntos_cajetin, patrones_cajetin=patrones_cajetin, rf_summary=rf_summary)

    # Determinar Encuadre / Bounds SOLO con coordenadas geográficas válidas
    bounds = None
    valid_coords = [c for c in all_coords if abs(c[0]) > 0.0001 and abs(c[1]) > 0.0001]
    if valid_coords:
        lats = [c[0] for c in valid_coords]
        lons = [c[1] for c in valid_coords]
        south_west = [min(lats), min(lons)]
        north_east = [max(lats), max(lons)]
        if south_west == north_east:
            south_west = [south_west[0] - 0.01, south_west[1] - 0.01]
            north_east = [north_east[0] + 0.01, north_east[1] + 0.01]
        bounds = [south_west, north_east]
        myMap.fit_bounds(bounds)

    # Generar Grilla Dinámica con contraste mejorado y etiquetas de borde
    agregar_grilla(fg_grilla, grid_step=grid_step, bounds=bounds, coord_system=coord_system)

    # Añadir FeatureGroups al mapa
    fg_localizacion.add_to(myMap)
    fg_lineas.add_to(myMap)
    fg_circulos.add_to(myMap)
    fg_perimetro.add_to(myMap)
    fg_perimetro_marcadores.add_to(myMap)
    fg_heatmap.add_to(myMap)
    fg_grilla.add_to(myMap)

    # Controles Interactivos
    folium.LayerControl(collapsed=False).add_to(myMap)
    formatoMouse(myMap)
    myMap.add_child(MeasureControl(position='bottomleft'))
    myMap.add_child(MiniMap(toggle_display=True, position='bottomleft'))
    Draw(export=True, filename='mis_dibujos.geojson', position='topleft').add_to(myMap)

    # Inyectar Script para Forzar Invalidador de Tamaño de Mapa Leaflet y Grilla Dinámica Adaptativa al Zoom y PDF
    grid_js = f"""
    <script src="https://cdnjs.cloudflare.com/ajax/libs/proj4js/2.9.0/proj4.js"></script>
    <script>
    window.MAP_COORD_SYSTEM = "{coord_system}";

    function latLonToUtmJS(lat, lon) {{
        var clampedLon = Math.max(-179.99999, Math.min(179.99999, lon));
        var clampedLat = Math.max(-80.0, Math.min(84.0, lat));
        var zone = Math.floor((clampedLon + 180) / 6) + 1;
        zone = Math.max(1, Math.min(60, zone));
        var south = clampedLat < 0;
        try {{
            var projStr = "+proj=utm +zone=" + zone + (south ? " +south" : "") + " +datum=WGS84 +units=m +no_defs";
            var res = proj4("EPSG:4326", projStr, [clampedLon, clampedLat]);
            return {{ easting: res[0], northing: res[1], zone: zone + (south ? "S" : "N") }};
        }} catch(e) {{
            return {{ easting: 0, northing: 0, zone: zone }};
        }}
    }}

    function utmToLatLonJS(easting, northing, zoneStr) {{
        var zoneNum = parseInt(zoneStr);
        var south = (zoneStr + "").indexOf("S") !== -1;
        try {{
            var projStr = "+proj=utm +zone=" + zoneNum + (south ? " +south" : "") + " +datum=WGS84 +units=m +no_defs";
            var res = proj4(projStr, "EPSG:4326", [easting, northing]);
            return {{ lat: res[1], lon: res[0] }};
        }} catch(e) {{
            return {{ lat: 0, lon: 0 }};
        }}
    }}

    function getLeafletMapScale(mapObj) {{
        if (!mapObj) {{
            for (var key in window) {{
                try {{
                    if (window[key] && window[key] instanceof L.Map) {{
                        mapObj = window[key];
                        break;
                    }}
                }} catch(e) {{}}
            }}
        }}
        if (!mapObj) return "1:250000";
        try {{
            var center = mapObj.getCenter();
            var zoom = mapObj.getZoom();
            var earthM = 40075016.686;
            var latRad = center.lat * Math.PI / 180;
            var metersPerPx = (earthM * Math.cos(latRad)) / (256 * Math.pow(2, zoom));
            var pxSizeM = 0.000264583;
            var rawScale = metersPerPx / pxSizeM;
            var rounded = Math.round(rawScale / 100) * 100;
            if (rounded >= 10000) {{
                rounded = Math.round(rounded / 1000) * 1000;
            }}
            return "1:" + rounded;
        }} catch(e) {{
            return "1:250000";
        }}
    }}

    var dynamicGridLayerGroup = null;

    function fixLeafletMapSize() {{
        for (var key in window) {{
            try {{
                if (window[key] && window[key] instanceof L.Map) {{
                    window[key].invalidateSize();
                }}
            }} catch(e) {{}}
        }}
        updateGridEdgeBounds();
    }}

    function centerLeafletMapOnPoints(externalPts) {{
        var mapObj = null;
        for (var key in window) {{
            try {{
                if (window[key] && window[key] instanceof L.Map) {{
                    mapObj = window[key];
                    break;
                }}
            }} catch(e) {{}}
        }}
        if (!mapObj) return false;

        var pts = Array.isArray(externalPts) ? externalPts.slice() : [];

        // Incluir también puntos/geometrías dibujadas manualmente en el mapa (Leaflet.Draw o capas activas)
        mapObj.eachLayer(function(layer) {{
            try {{
                if (dynamicGridLayerGroup && dynamicGridLayerGroup.hasLayer(layer)) return;
                if (layer instanceof L.Marker) {{
                    var ic = layer.options && layer.options.icon;
                    if (ic && ic.options && ic.options.className === 'grid-edge-marker') return;
                    var ll = layer.getLatLng();
                    if (ll && (Math.abs(ll.lat) > 0.0001 || Math.abs(ll.lng) > 0.0001)) {{
                        pts.push([ll.lat, ll.lng]);
                    }}
                }} else if (layer instanceof L.Circle && typeof layer.getLatLng === 'function') {{
                    var cll = layer.getLatLng();
                    if (cll && (Math.abs(cll.lat) > 0.0001 || Math.abs(cll.lng) > 0.0001)) {{
                        pts.push([cll.lat, cll.lng]);
                    }}
                }}
            }} catch(e) {{}}
        }});

        if (pts.length === 0) return false;

        var haversineKm = function(a, b) {{
            var toRad = function(d) {{ return d * Math.PI / 180; }};
            var dLat = toRad(b[0] - a[0]);
            var dLon = toRad(b[1] - a[1]);
            var s = Math.pow(Math.sin(dLat / 2), 2) +
                    Math.cos(toRad(a[0])) * Math.cos(toRad(b[0])) * Math.pow(Math.sin(dLon / 2), 2);
            return 6371.0088 * 2 * Math.atan2(Math.sqrt(s), Math.sqrt(1 - s));
        }};

        // Seleccionar el clúster con mayor cantidad de puntos si existen puntos muy dispersos (>150 km)
        var targetPts = pts;
        if (pts.length > 2) {{
            var maxSpan = 0;
            for (var i = 0; i < pts.length; i++) {{
                for (var j = i + 1; j < pts.length; j++) {{
                    var d = haversineKm(pts[i], pts[j]);
                    if (d > maxSpan) maxSpan = d;
                }}
            }}
            if (maxSpan > 150) {{
                var visited = new Array(pts.length).fill(false);
                var bestCluster = [];
                for (var a = 0; a < pts.length; a++) {{
                    if (visited[a]) continue;
                    var cluster = [];
                    var queue = [a];
                    visited[a] = true;
                    while (queue.length > 0) {{
                        var curr = queue.shift();
                        cluster.push(pts[curr]);
                        for (var b = 0; b < pts.length; b++) {{
                            if (!visited[b] && haversineKm(pts[curr], pts[b]) <= 100) {{
                                visited[b] = true;
                                queue.push(b);
                            }}
                        }}
                    }}
                    if (cluster.length > bestCluster.length) {{
                        bestCluster = cluster;
                    }}
                }}
                if (bestCluster.length > 0) targetPts = bestCluster;
            }}
        }}

        if (targetPts.length === 1) {{
            mapObj.setView(targetPts[0], 14, {{ animate: true }});
        }} else {{
            mapObj.fitBounds(L.latLngBounds(targetPts), {{ padding: [45, 45], maxZoom: 16, animate: true }});
        }}
        setTimeout(updateGridEdgeBounds, 350);
        return true;
    }}

    function updateGridEdgeBounds() {{
        var mapObj = null;
        for (var key in window) {{
            try {{
                if (window[key] && window[key] instanceof L.Map) {{
                    mapObj = window[key];
                    break;
                }}
            }} catch(e) {{}}
        }}
        if (!mapObj) return;

        // Actualizar Escala en vivo en el Cajetín si no es personalizada
        var elEscala = document.getElementById('cj-val-escala');
        if (elEscala && (!elEscala.getAttribute('data-custom') || elEscala.getAttribute('data-custom') === 'false')) {{
            elEscala.textContent = getLeafletMapScale(mapObj);
        }}

        if (!dynamicGridLayerGroup) {{
            dynamicGridLayerGroup = L.layerGroup().addTo(mapObj);
        }} else {{
            dynamicGridLayerGroup.clearLayers();
        }}

        var bounds = mapObj.getBounds();
        var south = bounds.getSouth();
        var north = bounds.getNorth();
        var west = bounds.getWest();
        var east = bounds.getEast();
        var zoom = mapObj.getZoom();

        var sz = mapObj.getSize();
        var pad = 14;
        var topLat = mapObj.containerPointToLatLng([sz.x / 2, pad]).lat;
        var botLat = mapObj.containerPointToLatLng([sz.x / 2, sz.y - pad]).lat;
        var lftLon = mapObj.containerPointToLatLng([pad, sz.y / 2]).lng;
        var rgtLon = mapObj.containerPointToLatLng([sz.x - pad, sz.y / 2]).lng;

        var system = (window.MAP_COORD_SYSTEM || "wgs84").toLowerCase();

        if (system === "utm") {{
            var swUtm = latLonToUtmJS(south, west);
            var neUtm = latLonToUtmJS(north, east);
            var zoneStr = swUtm.zone;

            var eMin = Math.min(swUtm.easting, neUtm.easting);
            var eMax = Math.max(swUtm.easting, neUtm.easting);
            var nMin = Math.min(swUtm.northing, neUtm.northing);
            var nMax = Math.max(swUtm.northing, neUtm.northing);

            var stepM = 100000;
            if (zoom >= 17) stepM = 100;
            else if (zoom >= 16) stepM = 250;
            else if (zoom >= 15) stepM = 500;
            else if (zoom >= 14) stepM = 1000;
            else if (zoom >= 13) stepM = 2500;
            else if (zoom >= 12) stepM = 5000;
            else if (zoom >= 10) stepM = 10000;
            else if (zoom >= 8) stepM = 25000;
            else if (zoom >= 6) stepM = 50000;

            var startE = Math.floor(eMin / stepM) * stepM;
            var endE = Math.ceil(eMax / stepM) * stepM;
            var startN = Math.floor(nMin / stepM) * stepM;
            var endN = Math.ceil(nMax / stepM) * stepM;

            var maxLines = 30;
            var eCount = Math.floor((endE - startE) / stepM);
            if (eCount > maxLines) stepM *= Math.ceil(eCount / maxLines);

            // Líneas Verticales UTM (Este)
            for (var eVal = startE; eVal <= endE; eVal += stepM) {{
                var ptBot = utmToLatLonJS(eVal, nMin, zoneStr);
                var ptTop = utmToLatLonJS(eVal, nMax, zoneStr);

                L.polyline([[ptBot.lat, ptBot.lon], [ptTop.lat, ptTop.lon]], {{
                    color: "#059669", weight: 1.5, opacity: 0.6, dashArray: "4, 4"
                }}).addTo(dynamicGridLayerGroup);

                var eLbl = "E: " + Math.round(eVal) + " m";

                // Borde Superior (Interno)
                L.marker([topLat, ptTop.lon], {{
                    icon: L.divIcon({{
                        className: "grid-edge-marker",
                        iconSize: null,
                        html: '<div class="grid-edge-label grid-edge-top">' + eLbl + '</div>'
                    }})
                }}).addTo(dynamicGridLayerGroup);

                // Borde Inferior (Interno)
                L.marker([botLat, ptBot.lon], {{
                    icon: L.divIcon({{
                        className: "grid-edge-marker",
                        iconSize: null,
                        html: '<div class="grid-edge-label grid-edge-bottom">' + eLbl + '</div>'
                    }})
                }}).addTo(dynamicGridLayerGroup);
            }}

            // Líneas Horizontales UTM (Norte)
            for (var nVal = startN; nVal <= endN; nVal += stepM) {{
                var ptLft = utmToLatLonJS(eMin, nVal, zoneStr);
                var ptRgt = utmToLatLonJS(eMax, nVal, zoneStr);

                L.polyline([[ptLft.lat, ptLft.lon], [ptRgt.lat, ptRgt.lon]], {{
                    color: "#059669", weight: 1.5, opacity: 0.6, dashArray: "4, 4"
                }}).addTo(dynamicGridLayerGroup);

                var nLbl = "N: " + Math.round(nVal) + " m";

                // Borde Izquierdo (Interno)
                L.marker([ptLft.lat, lftLon], {{
                    icon: L.divIcon({{
                        className: "grid-edge-marker",
                        iconSize: null,
                        html: '<div class="grid-edge-label grid-edge-left">' + nLbl + '</div>'
                    }})
                }}).addTo(dynamicGridLayerGroup);

                // Borde Derecho (Interno)
                L.marker([ptRgt.lat, rgtLon], {{
                    icon: L.divIcon({{
                        className: "grid-edge-marker",
                        iconSize: null,
                        html: '<div class="grid-edge-label grid-edge-right">' + nLbl + '</div>'
                    }})
                }}).addTo(dynamicGridLayerGroup);
            }}

        }} else {{
            // Sistema WGS-84
            var stepDeg = 1.0;
            if (zoom >= 17) stepDeg = 0.001;
            else if (zoom >= 15) stepDeg = 0.002;
            else if (zoom >= 14) stepDeg = 0.005;
            else if (zoom >= 13) stepDeg = 0.01;
            else if (zoom >= 11) stepDeg = 0.02;
            else if (zoom >= 10) stepDeg = 0.05;
            else if (zoom >= 8) stepDeg = 0.1;
            else if (zoom >= 7) stepDeg = 0.2;
            else if (zoom >= 6) stepDeg = 0.5;

            var startLat = Math.floor(south / stepDeg) * stepDeg;
            var endLat = Math.ceil(north / stepDeg) * stepDeg;
            var startLon = Math.floor(west / stepDeg) * stepDeg;
            var endLon = Math.ceil(east / stepDeg) * stepDeg;

            var maxLines = 30;
            var latCount = Math.floor((endLat - startLat) / stepDeg);
            if (latCount > maxLines) stepDeg *= Math.ceil(latCount / maxLines);

            // Líneas de Latitud (Horizontales)
            for (var lat = startLat; lat <= endLat; lat += stepDeg) {{
                var latVal = parseFloat(lat.toFixed(6));
                L.polyline([[latVal, west], [latVal, east]], {{
                    color: "#2563eb", weight: 1.5, opacity: 0.6, dashArray: "4, 4"
                }}).addTo(dynamicGridLayerGroup);

                var hemiN = latVal >= 0 ? "N" : "S";
                var lblLat = Math.abs(latVal).toFixed(4) + "º " + hemiN;

                // Borde Izquierdo (Interno)
                L.marker([latVal, lftLon], {{
                    icon: L.divIcon({{
                        className: "grid-edge-marker",
                        iconSize: null,
                        html: '<div class="grid-edge-label grid-edge-left">' + lblLat + '</div>'
                    }})
                }}).addTo(dynamicGridLayerGroup);

                // Borde Derecho (Interno)
                L.marker([latVal, rgtLon], {{
                    icon: L.divIcon({{
                        className: "grid-edge-marker",
                        iconSize: null,
                        html: '<div class="grid-edge-label grid-edge-right">' + lblLat + '</div>'
                    }})
                }}).addTo(dynamicGridLayerGroup);
            }}

            // Líneas de Longitud (Verticales)
            for (var lon = startLon; lon <= endLon; lon += stepDeg) {{
                var lonVal = parseFloat(lon.toFixed(6));
                L.polyline([[south, lonVal], [north, lonVal]], {{
                    color: "#2563eb", weight: 1.5, opacity: 0.6, dashArray: "4, 4"
                }}).addTo(dynamicGridLayerGroup);

                var hemiE = lonVal >= 0 ? "E" : "W";
                var lblLon = Math.abs(lonVal).toFixed(4) + "º " + hemiE;

                // Borde Superior (Interno)
                L.marker([topLat, lonVal], {{
                    icon: L.divIcon({{
                        className: "grid-edge-marker",
                        iconSize: null,
                        html: '<div class="grid-edge-label grid-edge-top">' + lblLon + '</div>'
                    }})
                }}).addTo(dynamicGridLayerGroup);

                // Borde Inferior (Interno)
                L.marker([botLat, lonVal], {{
                    icon: L.divIcon({{
                        className: "grid-edge-marker",
                        iconSize: null,
                        html: '<div class="grid-edge-label grid-edge-bottom">' + lblLon + '</div>'
                    }})
                }}).addTo(dynamicGridLayerGroup);
            }}
        }}
    }}

    function initDynamicGridListener() {{
        for (var key in window) {{
            try {{
                if (window[key] && window[key] instanceof L.Map) {{
                    var map = window[key];
                    if (!window.METRIC_SCALE_ADDED) {{
                        L.control.scale({{ position: 'bottomleft', metric: true, imperial: false, maxWidth: 160 }}).addTo(map);
                        window.METRIC_SCALE_ADDED = true;
                    }}
                    map.off('moveend zoomend resize', updateGridEdgeBounds);
                    map.on('moveend zoomend resize', updateGridEdgeBounds);
                    updateGridEdgeBounds();
                    break;
                }}
            }} catch(e) {{}}
        }}
    }}

    window.addEventListener('load', function() {{
        setTimeout(initDynamicGridListener, 100);
        setTimeout(initDynamicGridListener, 400);
        setTimeout(initDynamicGridListener, 1000);
    }});

    window.addEventListener('resize', fixLeafletMapSize);
    window.addEventListener('beforeprint', fixLeafletMapSize);
    </script>
    """
    myMap.get_root().html.add_child(folium.Element(grid_js))

    # Guardar mapa en ruta absoluta
    abs_output = os.path.abspath(output_file)
    myMap.save(abs_output)
    print(f" [OK] Mapa generado exitosamente en: {abs_output} (Grilla: {grid_step}º)")
    return abs_output

def menuPpal(user):
    data, norte_GMS, este_GMS, coordenadas, colorM, tipoIcon, direccion, sobrenombre = excel_Localizacion()
    dataL, norte_GMSL, este_GMSL, coordenadasL = excel_Linea()
    dataC, norte_GMSC, este_GMSC, coordenadasC, radio = excel_Circulo()
    dataP, norte_GMSP, este_GMSP, coordenadasP, anguloP, distanciaP, heatmapP = excel_PuntoDistAng()

    loc_list = [{'norte': norte_GMS[i], 'este': este_GMS[i], 'color': colorM[i], 'tipo': tipoIcon[i], 'direccion': direccion[i], 'sobrenombre': sobrenombre[i]} for i in range(len(norte_GMS))]
    lin_list = [{'norte': norte_GMSL[i], 'este': este_GMSL[i]} for i in range(len(norte_GMSL))]
    cir_list = [{'norte': norte_GMSC[i], 'este': este_GMSC[i], 'radio': radio[i]} for i in range(len(norte_GMSC))]
    rad_list = [{'norte': norte_GMSP[i], 'este': este_GMSP[i], 'angulo': anguloP[i], 'distancia': distanciaP[i]} for i in range(len(norte_GMSP))]

    grid_step = 1.0
    try:
        g_in = input(" Ingrese paso de la grilla en grados [ej: 0.01, 0.1, 1.0] (def 1.0): ").strip()
        if g_in: grid_step = float(g_in)
    except Exception:
        pass

    build_folium_map(loc_list, lin_list, cir_list, rad_list, grid_step=grid_step, output_file='Mapa.html')
    return folium.Map()

if __name__ == '__main__':
    menuPpal(4)
