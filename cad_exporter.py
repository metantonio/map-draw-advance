"""
cad_exporter.py - Módulo de Exportación a AutoCAD y Open CAD (DXF & COM)
Permite exportar capas geoespaciales (Puntos, Polilíneas, Círculos, Radiales)
a formato universal DXF compatible con AutoCAD, LibreCAD, QCAD, FreeCAD,
y enviar directamente a una instancia activa de AutoCAD en Windows vía COM.
"""

import os
import io
import math
import json
import socket
import shutil
import subprocess
import requests
from PIL import Image
import ezdxf
from ezdxf import colors
from eqa2utm import gms2utm

BASEMAP_TILE_URLS = {
    'satellite': 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    'osm': 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    'topo': 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}',
    'google_sat': 'https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}',
    'google_streets': 'https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}',
}

def _latlon_to_tile_xy(lat, lon, zoom):
    lat_c = max(-85.0511, min(85.0511, float(lat)))
    lon_c = ((float(lon) + 180.0) % 360.0) - 180.0
    n = 2.0 ** zoom
    x = int(math.floor((lon_c + 180.0) / 360.0 * n))
    lat_rad = math.radians(lat_c)
    y = int(math.floor((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n))
    return max(0, min(int(n) - 1, x)), max(0, min(int(n) - 1, y))

def _tile_xy_to_latlon(tx, ty, zoom):
    n = 2.0 ** zoom
    lon = (tx / n) * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1.0 - 2.0 * ty / n)))
    lat = math.degrees(lat_rad)
    return lat, lon

def _collect_geographic_bounds(localizacion, linea, circulo, radiacion):
    """Calcula el bounding box geográfico (lat_min, lon_min, lat_max, lon_max) de todas las geometrías."""
    lats, lons = [], []

    def add_pt(lat, lon):
        try:
            la, lo = float(lat), float(lon)
            if -85.0 <= la <= 85.0 and -180.0 <= lo <= 180.0 and (abs(la) > 0.0001 or abs(lo) > 0.0001):
                lats.append(la)
                lons.append(lo)
        except (ValueError, TypeError):
            pass

    for pt in (localizacion or []):
        add_pt(pt.get('norte'), pt.get('este'))

    for pt in (linea or []):
        add_pt(pt.get('norte'), pt.get('este'))

    for c in (circulo or []):
        try:
            la, lo = float(c.get('norte', 0.0)), float(c.get('este', 0.0))
            rad_m = float(c.get('radio', 100.0))
            if abs(la) > 0.0001 or abs(lo) > 0.0001:
                d_lat = rad_m / 111320.0
                d_lon = rad_m / max(1000.0, 111320.0 * math.cos(math.radians(la)))
                add_pt(la - d_lat, lo - d_lon)
                add_pt(la + d_lat, lo + d_lon)
        except (ValueError, TypeError):
            pass

    for r in (radiacion or []):
        try:
            la, lo = float(r.get('norte', 0.0)), float(r.get('este', 0.0))
            ang = float(r.get('angulo', 0.0))
            dist_km = float(r.get('distancia', 1.0))
            if abs(la) > 0.0001 or abs(lo) > 0.0001:
                add_pt(la, lo)
                R = 6378.137
                brng = math.radians(ang)
                r_lat1, r_lon1 = math.radians(la), math.radians(lo)
                r_lat2 = math.asin(math.sin(r_lat1) * math.cos(dist_km / R) +
                                   math.cos(r_lat1) * math.sin(dist_km / R) * math.cos(brng))
                r_lon2 = r_lon1 + math.atan2(math.sin(brng) * math.sin(dist_km / R) * math.cos(r_lat1),
                                             math.cos(dist_km / R) - math.sin(r_lat1) * math.sin(r_lat2))
                add_pt(math.degrees(r_lat2), math.degrees(r_lon2))
        except (ValueError, TypeError):
            pass

    if not lats or not lons:
        return None

    lat_min, lat_max = min(lats), max(lats)
    lon_min, lon_max = min(lons), max(lons)

    # Añadir margen del 20% alrededor de los datos (o mínimo ~500m si es un solo punto)
    pad_lat = max(0.0045, (lat_max - lat_min) * 0.20)
    pad_lon = max(0.0045, (lon_max - lon_min) * 0.20)

    return (
        max(-84.5, lat_min - pad_lat),
        max(-179.9, lon_min - pad_lon),
        min(84.5, lat_max + pad_lat),
        min(179.9, lon_max + pad_lon),
    )

def build_georeferenced_basemap(localizacion, linea, circulo, radiacion, coord_system='utm', basemap_style='satellite', output_png_path='mapa_fondo.png'):
    """
    Descarga y ensambla los tiles del mapa base cubriendo exactamente los datos del proyecto
    y calcula las coordenadas de inserción y escala real en unidades CAD (metros UTM o grados WGS-84).
    """
    bounds = _collect_geographic_bounds(localizacion, linea, circulo, radiacion)
    if not bounds:
        return None

    lat_min, lon_min, lat_max, lon_max = bounds
    url_tpl = BASEMAP_TILE_URLS.get(str(basemap_style).lower(), BASEMAP_TILE_URLS['satellite'])

    # Seleccionar el nivel de zoom más alto cuyo mosaico no exceda 5x5 tiles (hasta 1280x1280 px)
    chosen_zoom = 12
    tx_min = tx_max = ty_min = ty_max = 0
    for z in range(18, 3, -1):
        x0, y0 = _latlon_to_tile_xy(lat_max, lon_min, z)
        x1, y1 = _latlon_to_tile_xy(lat_min, lon_max, z)
        nx = (x1 - x0) + 1
        ny = (y1 - y0) + 1
        if nx <= 5 and ny <= 5 and (nx * ny) <= 25:
            chosen_zoom = z
            tx_min, tx_max, ty_min, ty_max = x0, x1, y0, y1
            break

    nx = (tx_max - tx_min) + 1
    ny = (ty_max - ty_min) + 1
    tile_size = 256
    canvas = Image.new('RGB', (nx * tile_size, ny * tile_size), (235, 238, 242))

    headers = {'User-Agent': 'MapDrawAdvance/2.0 (CAD Georeferenced Basemap Exporter)'}
    downloaded = 0
    for ty in range(ty_min, ty_max + 1):
        for tx in range(tx_min, tx_max + 1):
            url = url_tpl.format(z=chosen_zoom, x=tx, y=ty)
            try:
                resp = requests.get(url, headers=headers, timeout=4.0)
                if resp.status_code == 200 and resp.content:
                    tile_img = Image.open(io.BytesIO(resp.content)).convert('RGB')
                    canvas.paste(tile_img, ((tx - tx_min) * tile_size, (ty - ty_min) * tile_size))
                    downloaded += 1
            except Exception:
                continue

    if downloaded == 0:
        return None

    abs_png = os.path.abspath(output_png_path)
    canvas.save(abs_png, format='PNG')

    # Calcular límites geográficos exactos del mosaico de tiles ensamblado
    lat_north, lon_west = _tile_xy_to_latlon(tx_min, ty_min, chosen_zoom)
    lat_south, lon_east = _tile_xy_to_latlon(tx_max + 1, ty_max + 1, chosen_zoom)

    if coord_system == 'utm':
        n_sw, e_sw, _ = gms2utm(lat_south, lon_west)
        n_se, e_se, _ = gms2utm(lat_south, lon_east)
        n_nw, e_nw, _ = gms2utm(lat_north, lon_west)
        n_ne, e_ne, _ = gms2utm(lat_north, lon_east)
        insert_x = float(e_sw)
        insert_y = float(n_sw)
        width_units = float(((e_se - e_sw) + (e_ne - e_nw)) / 2.0)
        height_units = float(((n_nw - n_sw) + (n_ne - n_se)) / 2.0)
    else:
        insert_x = float(lon_west)
        insert_y = float(lat_south)
        width_units = float(lon_east - lon_west)
        height_units = float(lat_north - lat_south)

    return {
        'png_path': abs_png,
        'png_filename': os.path.basename(abs_png),
        'px_width': canvas.width,
        'px_height': canvas.height,
        'insert_x': insert_x,
        'insert_y': insert_y,
        'width_units': abs(width_units),
        'height_units': abs(height_units),
        'zoom': chosen_zoom,
        'tiles_count': downloaded,
    }

# Mapeo de colores web a colores ACI (AutoCAD Color Index)
COLOR_MAP_ACI = {
    'red': 1,
    'yellow': 2,
    'green': 3,
    'cyan': 4,
    'blue': 5,
    'magenta': 6,
    'white': 7,
    'gray': 8,
    'grey': 8,
    'orange': 30,
    'purple': 210,
    'pink': 221,
    'black': 7
}

def get_aci_color(color_name):
    """Retorna el código de color ACI para AutoCAD / DXF."""
    if not color_name:
        return 7
    c = str(color_name).strip().lower()
    return COLOR_MAP_ACI.get(c, 7)

def export_to_dxf(localizacion, linea, circulo, radiacion, coord_system='utm', output_path='mapa_export.dxf', include_basemap=False, basemap_style='satellite', basemap_info_out=None):
    """
    Genera un archivo DXF estándar estructurado con capas organizadas.
    Opcionalmente inserta el mapa base georreferenciado a escala real en la capa MAPA_FONDO.
    Compatible con AutoCAD, LibreCAD, QCAD, BricsCAD, etc.
    """
    doc = ezdxf.new('R2010')
    msp = doc.modelspace()

    # Definir capas estándar con colores distintivos
    layers = [
        ('MAPA_FONDO', 8),         # Gris (imagen raster georreferenciada)
        ('LOCALIZACION', 4),       # Cian
        ('LOCALIZACION_TXT', 7),   # Blanco/Texto
        ('PERIMETRO_LINEAS', 3),   # Verde
        ('CIRCULOS', 6),           # Magenta
        ('RADIALES', 2),           # Amarillo
        ('RADIALES_PERIMETRO', 1), # Rojo
    ]
    for layer_name, color_aci in layers:
        if layer_name not in doc.layers:
            doc.layers.add(name=layer_name, color=color_aci)

    # 0. MAPA DE FONDO GEORREFERENCIADO A ESCALA (dibujado primero para quedar detrás de los vectores)
    if include_basemap:
        stem, _ = os.path.splitext(os.path.abspath(output_path))
        png_path = f"{stem}_fondo.png"
        bm = build_georeferenced_basemap(
            localizacion, linea, circulo, radiacion,
            coord_system=coord_system,
            basemap_style=basemap_style,
            output_png_path=png_path
        )
        if bm and bm['width_units'] > 0 and bm['height_units'] > 0:
            # Ruta relativa (solo nombre de archivo) para que AutoCAD encuentre el PNG en la misma carpeta del DXF
            image_def = doc.add_image_def(
                filename=bm['png_filename'],
                size_in_pixel=(bm['px_width'], bm['px_height'])
            )
            msp.add_image(
                insert=(bm['insert_x'], bm['insert_y']),
                size_in_units=(bm['width_units'], bm['height_units']),
                image_def=image_def,
                rotation=0,
                dxfattribs={'layer': 'MAPA_FONDO'}
            )
            if isinstance(basemap_info_out, dict):
                basemap_info_out.update(bm)

    def to_coords(lat, lon):
        """Convierte coordenadas a (X, Y) para CAD según el sistema elegido."""
        if coord_system == 'utm':
            try:
                if abs(lat) > 90 or abs(lon) > 180:
                    return float(lon), float(lat)
                n, e, _ = gms2utm(lat, lon)
                return float(e), float(n)  # En CAD X=Este, Y=Norte
            except Exception:
                return float(lon), float(lat)
        return float(lon), float(lat)

    # 1. PUNTOS DE LOCALIZACIÓN
    for i, pt in enumerate(localizacion):
        try:
            lat = float(pt.get('norte', 0.0))
            lon = float(pt.get('este', 0.0))
            if abs(lat) < 0.0001 and abs(lon) < 0.0001:
                continue
            x, y = to_coords(lat, lon)
            label = str(pt.get('sobrenombre') or f"P{i+1}")
            pt_color = get_aci_color(pt.get('color'))

            # Insertar punto CAD
            msp.add_point((x, y, 0), dxfattribs={'layer': 'LOCALIZACION', 'color': pt_color})
            
            # Texto identificador con pequeño offset
            txt_height = 15.0 if coord_system == 'utm' else 0.0002
            msp.add_text(label, dxfattribs={
                'layer': 'LOCALIZACION_TXT',
                'height': txt_height,
                'color': pt_color
            }).set_placement((x + txt_height * 0.5, y + txt_height * 0.5, 0))
        except Exception as e:
            print(f"[DXF] Error exportando punto {pt}: {e}")

    # 2. POLILÍNEA / LÍNEA
    if len(linea) > 1:
        pts_linea = []
        for pt in linea:
            try:
                lat = float(pt.get('norte', 0.0))
                lon = float(pt.get('este', 0.0))
                if abs(lat) < 0.0001 and abs(lon) < 0.0001:
                    continue
                pts_linea.append(to_coords(lat, lon))
            except Exception:
                continue
        if len(pts_linea) >= 2:
            msp.add_lwpolyline(pts_linea, dxfattribs={'layer': 'PERIMETRO_LINEAS', 'color': 3})

    # 3. CÍRCULOS
    for i, c in enumerate(circulo):
        try:
            lat = float(c.get('norte', 0.0))
            lon = float(c.get('este', 0.0))
            radio_m = float(c.get('radio', 100.0))
            if abs(lat) < 0.0001 and abs(lon) < 0.0001:
                continue
            x, y = to_coords(lat, lon)
            # En WGS84 1 grado ~= 111,320 m
            radius_cad = radio_m if coord_system == 'utm' else (radio_m / 111320.0)
            msp.add_circle((x, y, 0), radius=radius_cad, dxfattribs={'layer': 'CIRCULOS', 'color': 6})
        except Exception as e:
            print(f"[DXF] Error exportando círculo {c}: {e}")

    # 4. RADIALES
    if radiacion:
        grouped = {}
        for r in radiacion:
            try:
                lat = float(r.get('norte', 0.0))
                lon = float(r.get('este', 0.0))
                ang = float(r.get('angulo', 0.0))
                dist_km = float(r.get('distancia', 1.0))
                color = r.get('color', 'red')
                key = (round(lat, 6), round(lon, 6))
                if key not in grouped:
                    grouped[key] = []
                grouped[key].append((ang, dist_km, color))
            except Exception:
                continue

        for (c_lat, c_lon), rays in grouped.items():
            cx, cy = to_coords(c_lat, c_lon)
            rays.sort(key=lambda item: item[0])
            perimeter_pts = []

            for ang_deg, dist_km, col in rays:
                # En matemáticas de CAD: 0° azimut suele ser Norte (eje Y) o Este (eje X)
                # En geodesia/topografía: Azimut 0° es Norte, 90° es Este (sentido horario)
                ang_rad = math.radians(ang_deg)
                dist_m = dist_km * 1000.0

                if coord_system == 'utm':
                    # dx = d * sin(azimut), dy = d * cos(azimut)
                    dx = dist_m * math.sin(ang_rad)
                    dy = dist_m * math.cos(ang_rad)
                    end_x = cx + dx
                    end_y = cy + dy
                else:
                    # Aproximación en grados
                    d_deg = dist_km / 111.32
                    dx = d_deg * math.sin(ang_rad)
                    dy = d_deg * math.cos(ang_rad)
                    end_x = cx + dx
                    end_y = cy + dy

                perimeter_pts.append((end_x, end_y))
                rad_color = get_aci_color(col)
                # Dibujar rayo
                msp.add_line((cx, cy, 0), (end_x, end_y, 0), dxfattribs={'layer': 'RADIALES', 'color': rad_color})

            # Polígono perimetral que envuelve los radiales
            if len(perimeter_pts) >= 2:
                span = rays[-1][0] - rays[0][0]
                is_full = (span >= 330.0) or (len(rays) > 2 and (360.0 - span) <= (rays[1][0] - rays[0][0]) * 1.5)
                if is_full and len(perimeter_pts) >= 3:
                    closed_poly = perimeter_pts + [perimeter_pts[0]]
                else:
                    closed_poly = [(cx, cy)] + perimeter_pts + [(cx, cy)]
                msp.add_lwpolyline(closed_poly, dxfattribs={'layer': 'RADIALES_PERIMETRO', 'color': 1})

    doc.saveas(output_path)
    return output_path

def send_to_active_autocad(localizacion, linea, circulo, radiacion, coord_system='utm', include_basemap=False, basemap_style='satellite'):
    """
    Se conecta vía COM a una sesión de AutoCAD abierta en Windows
    y dibuja las entidades directamente en el ModelSpace activo.
    """
    try:
        import win32com.client
        import pythoncom
    except ImportError:
        return {'status': 'error', 'message': 'El módulo pywin32 no está disponible en este entorno.'}

    prog_ids = [
        "AutoCAD.Application",
        "AutoCAD.Application.25",
        "AutoCAD.Application.24.1",
        "AutoCAD.Application.24",
        "AutoCAD.Application.23.1",
        "AutoCAD.Application.23",
        "AutoCAD.Application.22",
        "AutoCAD.Application.21",
        "AutoCAD.Application.20.1",
        "AutoCAD.Application.20",
    ]

    app = None
    last_err = None
    for prog_id in prog_ids:
        try:
            app = win32com.client.GetActiveObject(prog_id)
            if app:
                break
        except Exception as e:
            last_err = e
            continue

    if not app:
        return {
            'status': 'error',
            'message': 'No se detectó ninguna instancia de AutoCAD en ejecución. Abre AutoCAD con un dibujo nuevo y vuelve a intentar.'
        }

    try:
        doc = app.ActiveDocument
        msp = doc.ModelSpace
    except Exception as e:
        return {'status': 'error', 'message': f'Error accediendo al espacio de dibujo activo de AutoCAD: {e}'}

    def _get_double_array(x, y, z=0.0):
        return win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, (float(x), float(y), float(z)))

    def to_coords(lat, lon):
        if coord_system == 'utm':
            try:
                if abs(lat) > 90 or abs(lon) > 180:
                    return float(lon), float(lat)
                n, e, _ = gms2utm(lat, lon)
                return float(e), float(n)
            except Exception:
                return float(lon), float(lat)
        return float(lon), float(lat)

    created_count = 0
    basemap_inserted = False

    # 0. Mapa de fondo georreferenciado (insertado primero para quedar debajo de los vectores)
    if include_basemap:
        try:
            projects_dir = os.path.abspath('projects')
            os.makedirs(projects_dir, exist_ok=True)
            png_path = os.path.join(projects_dir, 'autocad_mapa_fondo.png')
            bm = build_georeferenced_basemap(
                localizacion, linea, circulo, radiacion,
                coord_system=coord_system,
                basemap_style=basemap_style,
                output_png_path=png_path
            )
            if bm and bm['width_units'] > 0:
                raster = msp.AddRaster(
                    bm['png_path'],
                    _get_double_array(bm['insert_x'], bm['insert_y'], 0.0),
                    float(bm['width_units']),
                    0.0
                )
                try:
                    raster.ImageHeight = float(bm['height_units'])
                except Exception:
                    pass
                basemap_inserted = True
                created_count += 1
        except Exception as e:
            print(f"[AutoCAD COM] Aviso al insertar imagen de fondo: {e}")

    # 1. Puntos
    for pt in localizacion:
        try:
            lat = float(pt.get('norte', 0.0))
            lon = float(pt.get('este', 0.0))
            if abs(lat) < 0.0001 and abs(lon) < 0.0001: continue
            x, y = to_coords(lat, lon)
            msp.AddPoint(_get_double_array(x, y, 0.0))
            created_count += 1
        except Exception:
            continue

    # 2. Líneas
    if len(linea) > 1:
        for i in range(len(linea) - 1):
            try:
                p1, p2 = linea[i], linea[i+1]
                x1, y1 = to_coords(float(p1['norte']), float(p1['este']))
                x2, y2 = to_coords(float(p2['norte']), float(p2['este']))
                msp.AddLine(_get_double_array(x1, y1), _get_double_array(x2, y2))
                created_count += 1
            except Exception:
                continue

    # 3. Círculos
    for c in circulo:
        try:
            lat = float(c.get('norte', 0.0))
            lon = float(c.get('este', 0.0))
            radio_m = float(c.get('radio', 100.0))
            if abs(lat) < 0.0001 and abs(lon) < 0.0001: continue
            x, y = to_coords(lat, lon)
            rad = radio_m if coord_system == 'utm' else (radio_m / 111320.0)
            msp.AddCircle(_get_double_array(x, y), rad)
            created_count += 1
        except Exception:
            continue

    # 4. Radiales
    for r in radiacion:
        try:
            lat = float(r.get('norte', 0.0))
            lon = float(r.get('este', 0.0))
            ang = float(r.get('angulo', 0.0))
            dist_km = float(r.get('distancia', 1.0))
            cx, cy = to_coords(lat, lon)
            ang_rad = math.radians(ang)
            dist_m = dist_km * 1000.0
            dx = dist_m * math.sin(ang_rad) if coord_system == 'utm' else (dist_km / 111.32) * math.sin(ang_rad)
            dy = dist_m * math.cos(ang_rad) if coord_system == 'utm' else (dist_km / 111.32) * math.cos(ang_rad)
            msp.AddLine(_get_double_array(cx, cy), _get_double_array(cx + dx, cy + dy))
            created_count += 1
        except Exception:
            continue

    bg_msg = ' (incluyendo mapa de fondo georreferenciado a escala)' if basemap_inserted else ''
    return {
        'status': 'ok',
        'message': f'¡Se han dibujado exitosamente {created_count} entidades en AutoCAD{bg_msg}!',
        'count': created_count,
        'basemap_inserted': basemap_inserted
    }

def find_opencad_studio():
    """Busca la ruta del ejecutable de Open CAD Studio en el sistema."""
    candidates = [
        r"C:\Program Files\Open CAD Studio\OpenCADStudio.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Open CAD Studio\OpenCADStudio.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Open CAD Studio\OpenCADStudio.exe"),
        os.path.expandvars(r"%ProgramFiles%\Open CAD Studio\OpenCADStudio.exe"),
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return shutil.which("OpenCADStudio") or shutil.which("OpenCADStudio.exe")

def send_to_opencad_studio(localizacion, linea, circulo, radiacion, coord_system='utm', output_path='mapa_export.dxf', include_basemap=False, basemap_style='satellite'):
    """
    Exporta y abre directamente el dibujo en Open CAD Studio utilizando su API nativa.
    1. Genera el archivo DXF estándar R2010 con todas las capas y geometrías (y mapa de fondo opcional).
    2. Si hay un servidor de automatización Open CAD Studio activo (--serve --port 4242), envía la orden JSON por socket TCP.
    3. Si no hay socket activo, utiliza el ejecutable de Open CAD Studio para transferir el dibujo a la instancia en ejecución
       (OpenCAD Studio utiliza IPC nativo para insertar el dibujo como pestaña en el editor activo) o abrir una ventana nueva.
    """
    try:
        dxf_abs_path = os.path.abspath(output_path)
        export_to_dxf(
            localizacion, linea, circulo, radiacion,
            coord_system=coord_system,
            output_path=dxf_abs_path,
            include_basemap=include_basemap,
            basemap_style=basemap_style
        )

        # 1. Probar conexión TCP con servidor de automatización (OpenCADStudio --serve --port 4242)
        socket_sent = False
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(1.0)
            s.connect(('127.0.0.1', 4242))
            init_line = s.recv(1024).decode('utf-8', errors='ignore')
            cmd_payload = json.dumps({'op': 'open', 'path': dxf_abs_path}) + '\n'
            s.sendall(cmd_payload.encode('utf-8'))
            resp = s.recv(4096).decode('utf-8', errors='ignore')
            s.close()
            socket_sent = True
        except Exception:
            socket_sent = False

        if socket_sent:
            return {
                'status': 'ok',
                'message': '¡Geometría transmitida en tiempo real al servidor de Open CAD Studio (TCP 4242)!',
                'method': 'tcp_automation',
                'path': dxf_abs_path
            }

        # 2. Conectar a través del ejecutable oficial
        exe_path = find_opencad_studio()
        if not exe_path:
            return {
                'status': 'error',
                'message': 'No se detectó Open CAD Studio instalado en este equipo (buscado en C:\\Program Files\\Open CAD Studio\\OpenCADStudio.exe). Puedes usar la opción Descargar DXF para abrirlo en la versión web (opencadstudio.com).'
            }

        # Lanzar o transferir al editor activo (Open CAD Studio transfiere el archivo como pestaña a la instancia activa)
        subprocess.Popen([exe_path, dxf_abs_path])

        return {
            'status': 'ok',
            'message': '¡Dibujo enviado y abierto en Open CAD Studio con capas y coordenadas completas!',
            'method': 'desktop_ipc',
            'path': dxf_abs_path
        }
    except Exception as e:
        return {
            'status': 'error',
            'message': f'Error comunicando con Open CAD Studio: {str(e)}'
        }

