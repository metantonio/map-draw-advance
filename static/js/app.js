// Estado Global de la Aplicación
let currentData = {
  localizacion: [],
  linea: [],
  circulo: [],
  radiacion: []
};

let currentProject = ''; // Nombre del proyecto activo, o '' si es un proyecto nuevo
let autoUpdateTimer = null;
let loadingSafetyTimeout = null;

document.addEventListener('DOMContentLoaded', () => {
  try { initTabs(); } catch (e) { console.error('Error initTabs:', e); }
  try { loadInitialData(); } catch (e) { console.error('Error loadInitialData:', e); }
  try { bindEvents(); } catch (e) { console.error('Error bindEvents:', e); }
  try { initRadCurveModal(); } catch (e) { console.error('Error initRadCurveModal:', e); }
  try { initCADFeatures(); } catch (e) { console.error('Error initCADFeatures:', e); }
  try { initAIAssistant(); } catch (e) { console.error('Error initAIAssistant:', e); }
});

// Inicializar Pestañas del Editor
function initTabs() {
  const tabBtns = document.querySelectorAll('.tab-btn');
  tabBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));

      btn.classList.add('active');
      const tabId = btn.getAttribute('data-tab');
      document.getElementById(tabId).classList.add('active');
    });
  });
}

// ----------------------------------------------------
// Gestión de Proyectos Guardados (Biblioteca de Proyectos)
// ----------------------------------------------------
async function fetchProjectsList(selectProject = null) {
  try {
    const res = await fetch('/api/projects');
    const json = await res.json();
    if (json.status === 'ok' && json.projects) {
      renderProjectOptions(json.projects, selectProject);
    }
  } catch (err) {
    console.warn('Error al cargar la lista de proyectos:', err);
  }
}

function renderProjectOptions(projects, selectProject = null) {
  const select = document.getElementById('projectSelect');
  if (!select) return;

  select.innerHTML = '<option value="">-- Nuevo Proyecto (Limpio) --</option>';
  projects.forEach(p => {
    const opt = document.createElement('option');
    opt.value = p.name;
    opt.textContent = `📁 ${p.name} (${p.mtime})`;
    select.appendChild(opt);
  });

  if (selectProject !== null) {
    select.value = selectProject;
    currentProject = selectProject;
  } else if (currentProject) {
    select.value = currentProject;
  }
  updateProjectDeleteButtonVisibility();
}

function updateProjectDeleteButtonVisibility() {
  const btnDel = document.getElementById('btnDeleteProject');
  const select = document.getElementById('projectSelect');
  if (btnDel && select) {
    btnDel.style.display = select.value ? 'inline-flex' : 'none';
  }
}

async function loadProject(projectName) {
  if (!projectName) {
    // Modo Proyecto Nuevo y Limpio (sin precarga)
    currentProject = '';
    currentData = {
      localizacion: [],
      linea: [],
      circulo: [],
      radiacion: []
    };
    renderAllTables();
    await generateMap(false);
    updateProjectDeleteButtonVisibility();
    return;
  }

  showLoading(true);
  try {
    const res = await fetch(`/api/projects/${encodeURIComponent(projectName)}`);
    const json = await res.json();
    if (json.status === 'ok' && json.data) {
      currentProject = projectName;
      currentData = json.data;
      renderAllTables();
      await generateMap(false);
    } else {
      alert('⚠️ Error al cargar el proyecto: ' + (json.message || 'No se encontró'));
    }
  } catch (err) {
    alert('❌ Error al cargar el proyecto: ' + err);
  } finally {
    showLoading(false);
    updateProjectDeleteButtonVisibility();
  }
}

async function saveCurrentProject(name) {
  if (!name || name.trim() === '') {
    alert('Por favor especifique un nombre para el proyecto.');
    return;
  }
  collectCurrentDataFromDOM();
  showLoading(true);
  try {
    const res = await fetch('/api/projects/save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        project_name: name.trim(),
        ...currentData
      })
    });
    const json = await res.json();
    if (json.status === 'ok') {
      currentProject = json.project_name;
      renderProjectOptions(json.projects, currentProject);
      const modal = document.getElementById('saveProjectModal');
      if (modal) modal.style.display = 'none';
    } else {
      alert('⚠️ Error al guardar: ' + json.message);
    }
  } catch (err) {
    alert('❌ Error de comunicación al guardar proyecto: ' + err);
  } finally {
    showLoading(false);
  }
}

async function deleteProject(projectName) {
  if (!projectName) return;
  if (!confirm(`¿Está seguro de eliminar el proyecto "${projectName}" de la biblioteca?`)) {
    return;
  }
  showLoading(true);
  try {
    const res = await fetch(`/api/projects/${encodeURIComponent(projectName)}`, {
      method: 'DELETE'
    });
    const json = await res.json();
    if (json.status === 'ok') {
      currentProject = '';
      renderProjectOptions(json.projects, '');
      currentData = { localizacion: [], linea: [], circulo: [], radiacion: [] };
      renderAllTables();
      generateMap(true);
    } else {
      alert('⚠️ No se pudo eliminar: ' + json.message);
    }
  } catch (err) {
    alert('❌ Error al eliminar proyecto: ' + err);
  } finally {
    showLoading(false);
  }
}

// Cargar Datos Iniciales (Arranque limpio: sin precargar tablas, cargando biblioteca de proyectos)
async function loadInitialData() {
  try {
    // 1. Obtener la lista de proyectos disponibles
    await fetchProjectsList();

    // 2. Iniciar sesión limpia (0 filas)
    currentProject = '';
    currentData = {
      localizacion: [],
      linea: [],
      circulo: [],
      radiacion: []
    };
    renderAllTables();
    
    // Auto-generar mapa limpio en el primer inicio
    generateMap(true);
  } catch (err) {
    console.warn('No se pudieron inicializar los datos:', err);
  }
}

// Eventos de Botones e Inputs
function bindEvents() {
  // Selector de Proyectos Guardados
  const projectSelect = document.getElementById('projectSelect');
  if (projectSelect) {
    projectSelect.addEventListener('change', (e) => {
      loadProject(e.target.value);
    });
  }

  // Botón Nuevo Proyecto
  const btnNewProject = document.getElementById('btnNewProject');
  if (btnNewProject) {
    btnNewProject.addEventListener('click', () => {
      if (projectSelect) projectSelect.value = '';
      loadProject('');
    });
  }

  // Botón Abrir Modal Guardar Proyecto
  const btnSaveProject = document.getElementById('btnSaveProject');
  const saveModal = document.getElementById('saveProjectModal');
  const txtProjectName = document.getElementById('txtProjectName');
  if (btnSaveProject && saveModal) {
    btnSaveProject.addEventListener('click', () => {
      if (txtProjectName) {
        if (currentProject) {
          txtProjectName.value = currentProject.replace(/\.(xlsx|xls)$/i, '');
        } else {
          const now = new Date();
          const pad = n => n.toString().padStart(2, '0');
          txtProjectName.value = `Proyecto_${now.getFullYear()}${pad(now.getMonth()+1)}${pad(now.getDate())}_${pad(now.getHours())}${pad(now.getMinutes())}`;
        }
      }
      saveModal.style.display = 'flex';
      if (txtProjectName) txtProjectName.focus();
    });
  }

  const btnCloseSaveProject = document.getElementById('btnCloseSaveProject');
  if (btnCloseSaveProject && saveModal) {
    btnCloseSaveProject.addEventListener('click', () => saveModal.style.display = 'none');
  }

  const btnCancelSaveProject = document.getElementById('btnCancelSaveProject');
  if (btnCancelSaveProject && saveModal) {
    btnCancelSaveProject.addEventListener('click', () => saveModal.style.display = 'none');
  }

  const btnConfirmSaveProject = document.getElementById('btnConfirmSaveProject');
  if (btnConfirmSaveProject && txtProjectName) {
    btnConfirmSaveProject.addEventListener('click', () => {
      saveCurrentProject(txtProjectName.value);
    });
  }

  // Botón Eliminar Proyecto
  const btnDeleteProject = document.getElementById('btnDeleteProject');
  if (btnDeleteProject) {
    btnDeleteProject.addEventListener('click', () => {
      if (projectSelect && projectSelect.value) {
        deleteProject(projectSelect.value);
      }
    });
  }

  // Subir Excel
  document.getElementById('btnUploadExcel').addEventListener('click', () => {
    document.getElementById('excelFileInput').click();
  });

  document.getElementById('excelFileInput').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;

    showLoading(true);
    const formData = new FormData();
    formData.append('file', file);
    formData.append('grid_step', document.getElementById('gridStepSelect').value);
    formData.append('coord_system', document.getElementById('coordSystemSelect').value);
    formData.append('show_perimeter_markers', document.getElementById('chkShowPerimeterMarkers').checked);
    formData.append('rf_config', JSON.stringify(getRfConfigFromDOM()));

    try {
      const res = await fetch('/api/upload-excel', {
        method: 'POST',
        body: formData
      });
      const json = await res.json();
      if (json.status === 'ok' && json.data) {
        currentData = json.data;
        currentProject = json.project_name || file.name;
        renderAllTables();
        reloadMapFrame(json.map_url);
        if (json.projects) {
          renderProjectOptions(json.projects, currentProject);
        } else {
          fetchProjectsList(currentProject);
        }
      } else {
        showLoading(false);
        alert('⚠️ Error al procesar Excel: ' + (json.message || 'Formato no válido'));
      }
    } catch (err) {
      showLoading(false);
      alert('❌ Error al subir archivo Excel: ' + err);
    }
  });

  // Cambio de Sistema de Coordenadas -> Auto Actualizar
  document.getElementById('coordSystemSelect').addEventListener('change', (e) => {
    const modalSelect = document.getElementById('modal_coord_system');
    if (modalSelect) modalSelect.value = e.target.value;
    triggerAutoUpdateMap(true);
  });

  // Cambio de Grilla -> Auto Actualizar
  document.getElementById('gridStepSelect').addEventListener('change', () => {
    triggerAutoUpdateMap(true);
  });

  // Toggle de Marcadores RF -> Auto Actualizar
  document.getElementById('chkShowPerimeterMarkers').addEventListener('change', () => {
    triggerAutoUpdateMap(true);
  });

  // Panel de Parámetros RF & Topografía (dBu)
  const btnToggleRfParams = document.getElementById('btnToggleRfParams');
  const rfParamsPanel = document.getElementById('rfParamsPanel');
  if (btnToggleRfParams && rfParamsPanel) {
    btnToggleRfParams.addEventListener('click', () => {
      const open = rfParamsPanel.style.display !== 'none';
      rfParamsPanel.style.display = open ? 'none' : 'block';
      btnToggleRfParams.classList.toggle('btn-primary', !open);
      btnToggleRfParams.classList.toggle('btn-outline', open);
    });
    rfParamsPanel.addEventListener('change', () => {
      updateRfSummaryBadge();
      triggerAutoUpdateMap(true);
    });
    rfParamsPanel.addEventListener('input', () => {
      updateRfSummaryBadge();
    });
    updateRfSummaryBadge();
  }

  // Escuchar edición en vivo en las tablas (delegación de eventos)
  const editorPanel = document.querySelector('.editor-panel');
  if (editorPanel) {
    editorPanel.addEventListener('input', (e) => {
      if (e.target.tagName === 'INPUT') {
        e.target.title = e.target.value;
        triggerAutoUpdateMap(true);
      }
    });
  }

  // Control para Ocultar / Mostrar el Menú Lateral de Coordenadas
  const mainLayout = document.querySelector('.main-layout');
  const btnToggleSidebar = document.getElementById('btnToggleSidebar');
  const btnCollapseSidebar = document.getElementById('btnCollapseSidebar');
  const btnRestoreSidebar = document.getElementById('btnRestoreSidebar');

  function toggleSidebar(collapse) {
    if (!mainLayout) return;
    const shouldCollapse = collapse !== undefined ? collapse : !mainLayout.classList.contains('sidebar-collapsed');
    
    if (shouldCollapse) {
      mainLayout.classList.add('sidebar-collapsed');
      if (btnToggleSidebar) {
        btnToggleSidebar.innerHTML = '<i class="fa-solid fa-table-columns"></i> Mostrar Menú';
        btnToggleSidebar.classList.add('btn-primary');
        btnToggleSidebar.classList.remove('btn-outline');
      }
      if (btnRestoreSidebar) btnRestoreSidebar.style.display = 'flex';
    } else {
      mainLayout.classList.remove('sidebar-collapsed');
      if (btnToggleSidebar) {
        btnToggleSidebar.innerHTML = '<i class="fa-solid fa-table-columns"></i> Ocultar Menú';
        btnToggleSidebar.classList.remove('btn-primary');
        btnToggleSidebar.classList.add('btn-outline');
      }
      if (btnRestoreSidebar) btnRestoreSidebar.style.display = 'none';
    }

    // Notificar al iframe del mapa para que invalide su tamaño y ocupe el 100% de la pantalla
    setTimeout(() => {
      try {
        const iframe = document.getElementById('mapFrame');
        if (iframe && iframe.contentWindow && iframe.contentWindow.fixLeafletMapSize) {
          iframe.contentWindow.fixLeafletMapSize();
        }
      } catch (err) {}
      updatePdfPreviewMetrics();
    }, 360);
  }

  if (btnToggleSidebar) btnToggleSidebar.addEventListener('click', () => toggleSidebar());
  if (btnCollapseSidebar) btnCollapseSidebar.addEventListener('click', () => toggleSidebar(true));
  if (btnRestoreSidebar) btnRestoreSidebar.addEventListener('click', () => toggleSidebar(false));

  // Generar Mapa Manual
  document.getElementById('btnGenerateMap').addEventListener('click', () => generateMap(false));

  // Exportar Mapa como Imagen PNG
  document.getElementById('btnExportPNG').addEventListener('click', exportMapPNG);

  // Botón Centrar Mapa en la mayor concentración de puntos dibujados
  const btnCenterMap = document.getElementById('btnCenterMap');
  if (btnCenterMap) {
    btnCenterMap.addEventListener('click', centerMapOnMainPoints);
  }

  // Toggle de Capa Semi-Transparente de Vista Previa PDF
  const btnTogglePdfPreview = document.getElementById('btnTogglePdfPreview');
  if (btnTogglePdfPreview) {
    btnTogglePdfPreview.addEventListener('click', () => {
      const overlay = document.getElementById('pdfPreviewOverlay');
      if (!overlay) return;
      const isVisible = overlay.style.display !== 'none';
      if (isVisible) {
        overlay.style.display = 'none';
        btnTogglePdfPreview.classList.remove('btn-pdf-preview-active');
      } else {
        overlay.style.display = 'block';
        btnTogglePdfPreview.classList.add('btn-pdf-preview-active');
        updatePdfPreviewMetrics();
      }
    });
  }

  // Abrir Modal de Configuración de Cajetín para Exportar PDF
  const cajModal = document.getElementById('cajetinModal');
  const chkIncludeCajetin = document.getElementById('chkIncludeCajetin');
  const cajFieldsGroup = document.getElementById('cajetinFieldsGroup');

  document.getElementById('btnExportPDF').addEventListener('click', () => {
    const now = new Date();
    const formattedDate = `${now.getDate().toString().padStart(2, '0')}/${(now.getMonth() + 1).toString().padStart(2, '0')}/${now.getFullYear()}`;
    document.getElementById('caj_fecha').value = formattedDate;
    
    const navSys = document.getElementById('coordSystemSelect');
    const modalSys = document.getElementById('modal_coord_system');
    if (navSys && modalSys) {
      modalSys.value = navSys.value;
    }
    
    // Obtener la Escala Real calculada del mapa Leaflet
    try {
      const iframe = document.getElementById('mapFrame');
      if (iframe && iframe.contentWindow && typeof iframe.contentWindow.getLeafletMapScale === 'function') {
        document.getElementById('caj_escala').value = iframe.contentWindow.getLeafletMapScale();
      } else {
        document.getElementById('caj_escala').value = '1:250000';
      }
    } catch(e) {
      document.getElementById('caj_escala').value = '1:250000';
    }

    cajModal.style.display = 'flex';
  });

  chkIncludeCajetin.addEventListener('change', () => {
    cajFieldsGroup.style.opacity = chkIncludeCajetin.checked ? '1' : '0.4';
    cajFieldsGroup.style.pointerEvents = chkIncludeCajetin.checked ? 'auto' : 'none';
    updatePdfPreviewMetrics();
  });

  document.getElementById('btnCloseCajetin').addEventListener('click', () => cajModal.style.display = 'none');
  document.getElementById('btnCancelCajetin').addEventListener('click', () => cajModal.style.display = 'none');

  // Confirmar Impresión de PDF actualizando el Cajetín en vivo (o bien ocultándolo si es opcional)
  document.getElementById('btnConfirmPrintPDF').addEventListener('click', async () => {
    cajModal.style.display = 'none';
    const includeCajetin = chkIncludeCajetin.checked;

    const selectedSys = document.getElementById('modal_coord_system').value;
    const currentNavSys = document.getElementById('coordSystemSelect').value;
    
    if (selectedSys !== currentNavSys) {
      document.getElementById('coordSystemSelect').value = selectedSys;
      await generateMap(true);
    }
    
    const caj_titulo = document.getElementById('caj_titulo').value || 'MAP DRAW ADVANCE v2.0 — PLANO GEOESPACIAL';
    const caj_proyecto = document.getElementById('caj_proyecto').value || 'Levantamiento de Coordenadas & Patrón de Radiación RF';
    const caj_cliente = document.getElementById('caj_cliente').value || 'General';
    const caj_autor = document.getElementById('caj_autor').value || 'Antonio Martínez (@metantonio)';
    const caj_revisado = document.getElementById('caj_revisado').value || 'Ing. Coordinador';
    const caj_fecha = document.getElementById('caj_fecha').value || new Date().toLocaleDateString();
    const caj_escala = document.getElementById('caj_escala').value || '1:250000';
    
    let defaultNotas = selectedSys === 'utm' ? 'SISTEMA: UTM Transverse Mercator (Proyectado)' : 'SISTEMA: WGS-84 (Geográfico Lat/Lon)';
    const caj_notas = document.getElementById('caj_notas').value || defaultNotas;

    // Actualizar directamente el DOM del iFrame sin reiniciar Leaflet
    const iframe = document.getElementById('mapFrame');
    try {
      const iframeDoc = iframe.contentDocument || iframe.contentWindow.document;
      if (iframeDoc) {
        const cajetinEl = iframeDoc.getElementById('cajetin-plano');
        if (cajetinEl) {
          if (includeCajetin) {
            cajetinEl.classList.remove('hide-cajetin-print');
          } else {
            cajetinEl.classList.add('hide-cajetin-print');
          }
        }

        const elTitulo = iframeDoc.getElementById('cj-hdr-titulo');
        if (elTitulo) elTitulo.textContent = caj_titulo;

        const elProyecto = iframeDoc.getElementById('cj-val-proyecto');
        if (elProyecto) elProyecto.textContent = caj_proyecto;

        const elCliente = iframeDoc.getElementById('cj-val-cliente');
        if (elCliente) elCliente.textContent = caj_cliente;

        const elAutor = iframeDoc.getElementById('cj-val-autor');
        if (elAutor) elAutor.textContent = caj_autor;

        const elRevisado = iframeDoc.getElementById('cj-val-revisado');
        if (elRevisado) elRevisado.textContent = caj_revisado;

        const elFecha = iframeDoc.getElementById('cj-val-fecha');
        if (elFecha) elFecha.textContent = caj_fecha;

        const elEscala = iframeDoc.getElementById('cj-val-escala');
        if (elEscala) elEscala.textContent = caj_escala;

        const elNotas = iframeDoc.getElementById('cj-val-notas');
        if (elNotas) elNotas.textContent = caj_notas;
      }
    } catch(e) {
      console.warn("No se pudo actualizar el DOM del Cajetín en iFrame:", e);
    }

    // Disparar la impresión inmediata conservando encuadre, zoom y capa activa
    setTimeout(() => {
      exportMapPDF();
    }, 200);
  });

  // Modal de Créditos
  const modal = document.getElementById('creditsModal');
  document.getElementById('btnOpenCredits').addEventListener('click', () => {
    modal.style.display = 'flex';
  });

  document.getElementById('btnCloseCredits').addEventListener('click', () => {
    modal.style.display = 'none';
  });

  modal.addEventListener('click', (e) => {
    if (e.target === modal) modal.style.display = 'none';
  });

  // Ocultar overlay al terminar de cargar el iFrame
  const mapFrameEl = document.getElementById('mapFrame');
  if (mapFrameEl) {
    mapFrameEl.addEventListener('load', () => {
      showLoading(false);
    });
  }

  // Ajustar tamaño del mapa Leaflet al redimensionar la ventana para garantizar 100% de pantalla visible
  let resizeTimer = null;
  window.addEventListener('resize', () => {
    if (resizeTimer) clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      try {
        const frame = document.getElementById('mapFrame');
        if (frame && frame.contentWindow && typeof frame.contentWindow.fixLeafletMapSize === 'function') {
          frame.contentWindow.fixLeafletMapSize();
        }
      } catch (e) {}
      updatePdfPreviewMetrics();
    }, 150);
  });
}

// Disparador de actualización automática con debounce (500ms)
function triggerAutoUpdateMap(silent = true) {
  if (autoUpdateTimer) clearTimeout(autoUpdateTimer);
  autoUpdateTimer = setTimeout(() => {
    generateMap(silent);
  }, 500);
}

// Mostrar / Ocultar Overlay de Carga (Loading Bar con temporizador de seguridad)
function showLoading(show) {
  const overlay = document.getElementById('loadingOverlay');
  if (!overlay) return;

  if (loadingSafetyTimeout) {
    clearTimeout(loadingSafetyTimeout);
    loadingSafetyTimeout = null;
  }

  if (show) {
    overlay.style.display = 'flex';
    // Temporizador de seguridad máximo de 2 segundos para evitar que se quede pegado
    loadingSafetyTimeout = setTimeout(() => {
      overlay.style.display = 'none';
    }, 2000);
  } else {
    overlay.style.display = 'none';
  }
}

// Recopilar datos exactos desde los inputs del DOM
function collectCurrentDataFromDOM() {
  // Localización
  const locRows = document.querySelectorAll('#table-loc tbody tr');
  const locList = [];
  locRows.forEach(tr => {
    const inputs = tr.querySelectorAll('input');
    if (inputs.length >= 4) {
      const n = parseFloat(inputs[0].value);
      const e = parseFloat(inputs[1].value);
      if (!isNaN(n) && !isNaN(e)) {
        locList.push({
          norte: n,
          este: e,
          color: inputs[2].value || 'blue',
          sobrenombre: inputs[3].value || ''
        });
      }
    }
  });

  // Línea
  const linRows = document.querySelectorAll('#table-lin tbody tr');
  const linList = [];
  linRows.forEach(tr => {
    const inputs = tr.querySelectorAll('input');
    if (inputs.length >= 2) {
      const n = parseFloat(inputs[0].value);
      const e = parseFloat(inputs[1].value);
      if (!isNaN(n) && !isNaN(e)) {
        linList.push({ norte: n, este: e });
      }
    }
  });

  // Círculo
  const cirRows = document.querySelectorAll('#table-cir tbody tr');
  const cirList = [];
  cirRows.forEach(tr => {
    const inputs = tr.querySelectorAll('input');
    if (inputs.length >= 3) {
      const n = parseFloat(inputs[0].value);
      const e = parseFloat(inputs[1].value);
      const r = parseFloat(inputs[2].value);
      if (!isNaN(n) && !isNaN(e)) {
        cirList.push({ norte: n, este: e, radio: isNaN(r) ? 100 : r });
      }
    }
  });

  // Radiación (gestionada mediante curvas agrupadas; se preserva el arreglo fuente)
  const radList = Array.isArray(currentData.radiacion) ? currentData.radiacion : [];

  currentData = {
    localizacion: locList,
    linea: linList,
    circulo: cirList,
    radiacion: radList
  };

  computeRadiationDefaults();
  return currentData;
}

// Renderizar todas las tablas
function renderAllTables() {
  computeRadiationDefaults();
  renderTableLoc();
  renderTableLin();
  renderTableCir();
  renderTableRad();
  updateCounts();
}

function updateCounts() {
  document.getElementById('count-loc').textContent = currentData.localizacion.length;
  document.getElementById('count-lin').textContent = currentData.linea.length;
  document.getElementById('count-cir').textContent = currentData.circulo.length;
  const curves = groupRadiationCurves(currentData.radiacion);
  const radCountEl = document.getElementById('count-rad');
  if (radCountEl) {
    radCountEl.textContent = curves.length;
    radCountEl.title = `${curves.length} curva(s) · ${currentData.radiacion.length} punto(s) totales`;
  }
}

// 1. Tabla Localizaciones
function renderTableLoc() {
  const tbody = document.querySelector('#table-loc tbody');
  tbody.innerHTML = '';
  currentData.localizacion.forEach((item, index) => {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td><input type="number" step="any" value="${item.norte}" title="${item.norte}" placeholder="Lat"></td>
      <td><input type="number" step="any" value="${item.este}" title="${item.este}" placeholder="Lon"></td>
      <td><input type="text" value="${item.color || 'blue'}" title="${item.color || 'blue'}"></td>
      <td><input type="text" value="${item.sobrenombre || ''}" title="${item.sobrenombre || ''}"></td>
      <td><button class="btn-danger-icon" onclick="removeRow('localizacion', ${index})" title="Eliminar"><i class="fa-solid fa-trash"></i></button></td>
    `;
    tbody.appendChild(tr);
  });
}

// 2. Tabla Polilínea
function renderTableLin() {
  const tbody = document.querySelector('#table-lin tbody');
  tbody.innerHTML = '';
  currentData.linea.forEach((item, index) => {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td><input type="number" step="any" value="${item.norte}" title="${item.norte}" placeholder="Lat"></td>
      <td><input type="number" step="any" value="${item.este}" title="${item.este}" placeholder="Lon"></td>
      <td><button class="btn-danger-icon" onclick="removeRow('linea', ${index})" title="Eliminar"><i class="fa-solid fa-trash"></i></button></td>
    `;
    tbody.appendChild(tr);
  });
}

// 3. Tabla Círculos
function renderTableCir() {
  const tbody = document.querySelector('#table-cir tbody');
  tbody.innerHTML = '';
  currentData.circulo.forEach((item, index) => {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td><input type="number" step="any" value="${item.norte}" title="${item.norte}" placeholder="Lat"></td>
      <td><input type="number" step="any" value="${item.este}" title="${item.este}" placeholder="Lon"></td>
      <td><input type="number" step="any" value="${item.radio || 100}" title="${item.radio || 100} m"></td>
      <td><button class="btn-danger-icon" onclick="removeRow('circulo', ${index})" title="Eliminar"><i class="fa-solid fa-trash"></i></button></td>
    `;
    tbody.appendChild(tr);
  });
}

// 4. Gestión de Curvas / Perímetros Radiales (compatible 100% con Excel y backend)
const RAD_PALETTE = ['#8e44ad', '#e74c3c', '#2980b9', '#27ae60', '#e67e22', '#16a085', '#d35400', '#2c3e50', '#f39c12'];

function normalizeRadColorHex(colorStr, fallbackHex = '#8e44ad') {
  if (!colorStr || typeof colorStr !== 'string') return fallbackHex;
  const c = colorStr.trim();
  if (/^#[0-9a-fA-F]{6}$/.test(c)) return c;
  if (/^#[0-9a-fA-F]{3}$/.test(c)) {
    return '#' + c[1] + c[1] + c[2] + c[2] + c[3] + c[3];
  }
  const named = {
    red: '#e74c3c', blue: '#2980b9', green: '#27ae60', purple: '#8e44ad',
    orange: '#e67e22', yellow: '#f1c40f', cyan: '#00bcd4', magenta: '#e91e63',
    black: '#1e293b', gray: '#64748b', grey: '#64748b'
  };
  return named[c.toLowerCase()] || fallbackHex;
}

// Agrupa el arreglo plano currentData.radiacion con la misma lógica que main.py (centro + etiqueta base)
function groupRadiationCurves(radList) {
  const curves = [];
  if (!Array.isArray(radList)) return curves;

  radList.forEach((item, idx) => {
    const n = parseFloat(item.norte);
    const e = parseFloat(item.este);
    if (isNaN(n) || isNaN(e)) return;

    const rawLabel = (item.etiqueta || '').toString().trim();
    const baseLabel = rawLabel ? rawLabel.replace(/_\d+$/, '').trim() : '';
    const colorUser = (item.color || '').toString().trim();

    let match = curves.find(c => {
      const sameCenter = Math.abs(c.norte - n) < 0.0001 && Math.abs(c.este - e) < 0.0001;
      if (!sameCenter) return false;
      if (rawLabel && c.rawLabel) {
        return c.rawLabel === rawLabel || (baseLabel && c.baseLabel === baseLabel);
      }
      if (!rawLabel && !c.rawLabel) return true;
      return false;
    });

    if (!match) {
      const cIdx = curves.length;
      const defaultColor = RAD_PALETTE[cIdx % RAD_PALETTE.length];
      match = {
        index: cIdx,
        norte: n,
        este: e,
        rawLabel: rawLabel,
        baseLabel: baseLabel,
        etiqueta: baseLabel || rawLabel || `Patrón ${cIdx + 1}`,
        color: normalizeRadColorHex(colorUser, defaultColor),
        points: [],
        sourceIndices: []
      };
      curves.push(match);
    } else if (colorUser) {
      match.color = normalizeRadColorHex(colorUser, match.color);
    }

    match.points.push({
      angulo: isNaN(parseFloat(item.angulo)) ? 0 : parseFloat(item.angulo),
      distancia: isNaN(parseFloat(item.distancia)) ? 1.0 : parseFloat(item.distancia)
    });
    match.sourceIndices.push(idx);
  });

  return curves;
}

function computeRadiationDefaults() {
  if (!currentData || !Array.isArray(currentData.radiacion)) return;
  const curves = groupRadiationCurves(currentData.radiacion);
  curves.forEach(curve => {
    curve.sourceIndices.forEach(srcIdx => {
      const item = currentData.radiacion[srcIdx];
      if (!item) return;
      if (!item.etiqueta || item.etiqueta.toString().trim() === '') {
        item.etiqueta = curve.etiqueta;
      }
      if (!item.color || item.color.toString().trim() === '') {
        item.color = curve.color;
      }
    });
  });
}

function escapeRadHtml(text) {
  return (text || '').toString()
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function renderTableRad() {
  computeRadiationDefaults();
  const container = document.getElementById('rad-curves-list');
  if (!container) return;

  const curves = groupRadiationCurves(currentData.radiacion);
  container.innerHTML = '';

  if (curves.length === 0) {
    container.innerHTML = `
      <div class="rad-empty-state">
        <i class="fa-solid fa-tower-broadcast"></i>
        <strong>Sin curvas radiales</strong>
        <p>Crea una nueva curva para configurar su nombre, color, centro y agregar los puntos de su perímetro, o sube un archivo Excel.</p>
        <button type="button" class="btn btn-xs btn-success" onclick="openRadCurveModal(-1)">
          <i class="fa-solid fa-plus"></i> Crear Primera Curva
        </button>
      </div>
    `;
    return;
  }

  curves.forEach((curve, curveIdx) => {
    const maxDist = curve.points.reduce((m, p) => Math.max(m, p.distancia), 0);
    const card = document.createElement('div');
    card.className = 'rad-curve-card';
    card.style.borderLeftColor = curve.color;

    card.innerHTML = `
      <div class="rad-curve-card-top">
        <div class="rad-curve-title-row">
          <span class="rad-curve-swatch" style="background:${curve.color};"></span>
          <span class="rad-curve-name" title="${escapeRadHtml(curve.etiqueta)}">${escapeRadHtml(curve.etiqueta)}</span>
        </div>
        <span class="rad-curve-badge">${curve.points.length} ${curve.points.length === 1 ? 'punto' : 'puntos'}</span>
      </div>
      <div class="rad-curve-card-meta">
        <span><i class="fa-solid fa-location-crosshairs"></i> ${curve.norte.toFixed(5)}º, ${curve.este.toFixed(5)}º</span>
        <span><i class="fa-solid fa-ruler-horizontal"></i> Máx: ${maxDist.toFixed(2)} km</span>
      </div>
      <div class="rad-curve-card-actions">
        <button type="button" class="btn btn-xs btn-outline" onclick="openRadCurveModal(${curveIdx})" title="Editar propiedades y puntos de esta curva">
          <i class="fa-solid fa-pen-to-square"></i> Editar Puntos
        </button>
        <button type="button" class="btn-danger-icon" onclick="deleteRadCurve(${curveIdx})" title="Eliminar curva completa">
          <i class="fa-solid fa-trash"></i>
        </button>
      </div>
    `;
    container.appendChild(card);
  });
}

// Estado temporal del Modal Editor de Curva Radial
let editingRadCurveIndex = -1; // -1 = nueva curva
let modalRadPoints = [];

function initRadCurveModal() {
  const modal = document.getElementById('radCurveModal');
  if (!modal) return;

  const btnClose = document.getElementById('btnCloseRadCurveModal');
  const btnCancel = document.getElementById('btnCancelRadCurve');
  const btnSave = document.getElementById('btnSaveRadCurve');
  const btnAddPt = document.getElementById('btnAddRadModalPoint');
  const btnQuickGen = document.getElementById('btnQuickGenRadPoints');
  const btnClearPts = document.getElementById('btnClearRadModalPoints');
  const colorInput = document.getElementById('radCurveColor');
  const colorHex = document.getElementById('radCurveColorHex');

  const closeModal = () => { modal.style.display = 'none'; };

  if (btnClose) btnClose.addEventListener('click', closeModal);
  if (btnCancel) btnCancel.addEventListener('click', closeModal);
  modal.addEventListener('click', (e) => {
    if (e.target === modal) closeModal();
  });

  if (colorInput && colorHex) {
    colorInput.addEventListener('input', () => {
      colorHex.textContent = colorInput.value.toUpperCase();
    });
  }

  if (btnAddPt) {
    btnAddPt.addEventListener('click', () => {
      syncModalRadPointsFromDOM();
      let nextAng = 0;
      let nextDist = 1.0;
      const len = modalRadPoints.length;
      if (len >= 2) {
        const diff = modalRadPoints[len - 1].angulo - modalRadPoints[len - 2].angulo;
        const step = diff > 0 ? diff : 45;
        nextAng = (modalRadPoints[len - 1].angulo + step) % 360;
        nextDist = modalRadPoints[len - 1].distancia;
      } else if (len === 1) {
        nextAng = (modalRadPoints[0].angulo + 45) % 360;
        nextDist = modalRadPoints[0].distancia;
      }
      modalRadPoints.push({ angulo: Number(nextAng.toFixed(2)), distancia: nextDist });
      renderRadModalPointsTable();
      // Enfocar el nuevo input de distancia/ángulo al final
      const wrapper = modal.querySelector('.rad-modal-table-wrapper');
      if (wrapper) wrapper.scrollTop = wrapper.scrollHeight;
    });
  }

  if (btnQuickGen) {
    btnQuickGen.addEventListener('click', () => {
      const stepVal = parseFloat(document.getElementById('radQuickStep').value);
      const distVal = parseFloat(document.getElementById('radQuickDist').value);
      if (isNaN(stepVal) || stepVal <= 0 || stepVal > 180) {
        alert('Indica un paso angular válido entre 1º y 180º.');
        return;
      }
      const dist = (!isNaN(distVal) && distVal > 0) ? distVal : 1.0;
      const generated = [];
      for (let a = 0; a < 360; a += stepVal) {
        generated.push({ angulo: Number(a.toFixed(2)), distancia: dist });
      }
      modalRadPoints = generated;
      renderRadModalPointsTable();
    });
  }

  if (btnClearPts) {
    btnClearPts.addEventListener('click', () => {
      modalRadPoints = [];
      renderRadModalPointsTable();
    });
  }

  if (btnSave) {
    btnSave.addEventListener('click', saveRadCurveFromModal);
  }
}

function openRadCurveModal(curveIndex = -1) {
  const modal = document.getElementById('radCurveModal');
  if (!modal) return;

  const curves = groupRadiationCurves(currentData.radiacion);
  editingRadCurveIndex = curveIndex;

  const titleEl = document.getElementById('radCurveModalTitle');
  const labelEl = document.getElementById('radCurveLabel');
  const colorEl = document.getElementById('radCurveColor');
  const colorHexEl = document.getElementById('radCurveColorHex');
  const norteEl = document.getElementById('radCurveNorte');
  const esteEl = document.getElementById('radCurveEste');

  if (curveIndex >= 0 && curves[curveIndex]) {
    const curve = curves[curveIndex];
    if (titleEl) titleEl.innerHTML = `<i class="fa-solid fa-tower-broadcast"></i> Editar Curva: ${escapeRadHtml(curve.etiqueta)}`;
    labelEl.value = curve.etiqueta;
    colorEl.value = curve.color;
    if (colorHexEl) colorHexEl.textContent = curve.color.toUpperCase();
    norteEl.value = curve.norte;
    esteEl.value = curve.este;
    modalRadPoints = curve.points.map(p => ({ angulo: p.angulo, distancia: p.distancia }));
  } else {
    const nextNum = curves.length + 1;
    const defaultColor = RAD_PALETTE[(nextNum - 1) % RAD_PALETTE.length];
    const refCenter = curves.length > 0
      ? { norte: curves[curves.length - 1].norte, este: curves[curves.length - 1].este }
      : (currentData.localizacion.length > 0
        ? { norte: currentData.localizacion[0].norte, este: currentData.localizacion[0].este }
        : { norte: 10.488767, este: -66.889464 });

    if (titleEl) titleEl.innerHTML = '<i class="fa-solid fa-tower-broadcast"></i> Nueva Curva / Perímetro Radial';
    labelEl.value = `Patrón ${nextNum}`;
    colorEl.value = defaultColor;
    if (colorHexEl) colorHexEl.textContent = defaultColor.toUpperCase();
    norteEl.value = refCenter.norte;
    esteEl.value = refCenter.este;
    modalRadPoints = [
      { angulo: 0, distancia: 2.0 },
      { angulo: 90, distancia: 2.0 },
      { angulo: 180, distancia: 2.0 },
      { angulo: 270, distancia: 2.0 }
    ];
  }

  renderRadModalPointsTable();
  modal.style.display = 'flex';
  if (labelEl) labelEl.focus();
}

function syncModalRadPointsFromDOM() {
  const rows = document.querySelectorAll('#table-rad-modal tbody tr');
  const synced = [];
  rows.forEach(tr => {
    const inputs = tr.querySelectorAll('input');
    if (inputs.length >= 2) {
      const ang = parseFloat(inputs[0].value);
      const dist = parseFloat(inputs[1].value);
      synced.push({
        angulo: isNaN(ang) ? 0 : ang,
        distancia: isNaN(dist) ? 1.0 : dist
      });
    }
  });
  modalRadPoints = synced;
}

function renderRadModalPointsTable() {
  const tbody = document.querySelector('#table-rad-modal tbody');
  const countEl = document.getElementById('radModalPointsCount');
  if (!tbody) return;

  if (countEl) countEl.textContent = modalRadPoints.length;
  tbody.innerHTML = '';

  if (modalRadPoints.length === 0) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td colspan="4" style="text-align:center; padding:16px; color:var(--text-muted);">Sin puntos aún. Usa "Añadir Punto" o "Generar" para agregar los radiales de esta curva.</td>`;
    tbody.appendChild(tr);
    return;
  }

  modalRadPoints.forEach((pt, idx) => {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td style="text-align:center; color:var(--text-muted); font-weight:600;">${idx + 1}</td>
      <td><input type="number" step="any" value="${pt.angulo}" placeholder="0"></td>
      <td><input type="number" step="any" value="${pt.distancia}" placeholder="1.0"></td>
      <td style="text-align:center;">
        <button type="button" class="btn-danger-icon" onclick="removeRadModalPoint(${idx})" title="Eliminar punto">
          <i class="fa-solid fa-trash"></i>
        </button>
      </td>
    `;
    tbody.appendChild(tr);
  });
}

function removeRadModalPoint(ptIdx) {
  syncModalRadPointsFromDOM();
  modalRadPoints.splice(ptIdx, 1);
  renderRadModalPointsTable();
}

function saveRadCurveFromModal() {
  syncModalRadPointsFromDOM();

  const label = (document.getElementById('radCurveLabel').value || '').trim();
  const color = (document.getElementById('radCurveColor').value || '#8e44ad').trim();
  const norte = parseFloat(document.getElementById('radCurveNorte').value);
  const este = parseFloat(document.getElementById('radCurveEste').value);

  if (isNaN(norte) || isNaN(este)) {
    alert('Por favor ingresa coordenadas válidas de Centro (Norte y Este).');
    return;
  }
  if (modalRadPoints.length === 0) {
    alert('Agrega al menos un punto (ángulo y distancia) a la curva antes de guardar.');
    return;
  }

  const curves = groupRadiationCurves(currentData.radiacion);
  const finalLabel = label || `Patrón ${editingRadCurveIndex >= 0 ? editingRadCurveIndex + 1 : curves.length + 1}`;

  const newEntries = modalRadPoints.map(pt => ({
    norte: norte,
    este: este,
    angulo: pt.angulo,
    distancia: pt.distancia,
    etiqueta: finalLabel,
    color: color
  }));

  if (editingRadCurveIndex >= 0 && curves[editingRadCurveIndex]) {
    const oldCurve = curves[editingRadCurveIndex];
    const removeSet = new Set(oldCurve.sourceIndices);
    const insertAt = oldCurve.sourceIndices.length > 0 ? oldCurve.sourceIndices[0] : currentData.radiacion.length;
    const before = [];
    const after = [];
    currentData.radiacion.forEach((item, idx) => {
      if (removeSet.has(idx)) return;
      if (idx < insertAt) before.push(item);
      else after.push(item);
    });
    currentData.radiacion = [...before, ...newEntries, ...after];
  } else {
    currentData.radiacion = [...currentData.radiacion, ...newEntries];
  }

  const modal = document.getElementById('radCurveModal');
  if (modal) modal.style.display = 'none';

  renderAllTables();
  triggerAutoUpdateMap(true);
}

function deleteRadCurve(curveIndex) {
  const curves = groupRadiationCurves(currentData.radiacion);
  const curve = curves[curveIndex];
  if (!curve) return;
  if (!confirm(`¿Eliminar la curva "${curve.etiqueta}" y sus ${curve.points.length} punto(s)?`)) {
    return;
  }
  const removeSet = new Set(curve.sourceIndices);
  currentData.radiacion = currentData.radiacion.filter((_, idx) => !removeSet.has(idx));
  renderAllTables();
  triggerAutoUpdateMap(true);
}

// Añadir Fila -> Auto Actualizar Mapa
function addRow(tableId) {
  collectCurrentDataFromDOM();
  if (tableId === 'table-loc') {
    const last = currentData.localizacion[currentData.localizacion.length - 1] || { norte: 10.48, este: -66.89 };
    currentData.localizacion.push({ norte: last.norte, este: last.este, color: 'blue', tipo: 'Default', direccion: '', sobrenombre: `Punto_${currentData.localizacion.length + 1}` });
  } else if (tableId === 'table-lin') {
    const last = currentData.linea[currentData.linea.length - 1] || { norte: 10.48, este: -66.89 };
    currentData.linea.push({ norte: last.norte, este: last.este });
  } else if (tableId === 'table-cir') {
    const last = currentData.circulo[currentData.circulo.length - 1] || { norte: 10.48, este: -66.89 };
    currentData.circulo.push({ norte: last.norte, este: last.este, radio: 100 });
  } else if (tableId === 'table-rad') {
    const last = currentData.radiacion[currentData.radiacion.length - 1] || { norte: 10.48, este: -66.89, etiqueta: '', color: '' };
    currentData.radiacion.push({
      norte: last.norte,
      este: last.este,
      angulo: 0,
      distancia: 1.0,
      etiqueta: last.etiqueta || '',
      color: last.color || ''
    });
  }
  renderAllTables();
  triggerAutoUpdateMap(true);
}

// Eliminar Fila -> Auto Actualizar Mapa
function removeRow(type, index) {
  collectCurrentDataFromDOM();
  if (currentData[type]) {
    currentData[type].splice(index, 1);
    renderAllTables();
    triggerAutoUpdateMap(true);
  }
}

// Recargar el iframe asegurando que cargue la versión fresca del mapa
function reloadMapFrame(url) {
  const iframe = document.getElementById('mapFrame');
  const targetUrl = url || `/Mapa.html?t=${Date.now()}`;
  iframe.src = targetUrl;
}

// Obtener parámetros RF & Topografía (dBu) desde el DOM
function getRfConfigFromDOM() {
  const numVal = (id, def) => {
    const el = document.getElementById(id);
    if (!el) return def;
    const v = parseFloat(el.value);
    return isNaN(v) ? def : v;
  };
  const envEl = document.getElementById('rfEnvironment');
  const terrainEl = document.getElementById('rfUseTerrain');
  return {
    freq_mhz: numVal('rfFreqMhz', 100),
    tx_power_w: numVal('rfTxPowerW', 1000),
    tx_gain_dbi: numVal('rfTxGainDbi', 3),
    tx_losses_db: numVal('rfTxLossesDb', 1),
    tx_height_m: numVal('rfTxHeightM', 30),
    rx_height_m: numVal('rfRxHeightM', 2),
    threshold_dbu: numVal('rfThresholdDbu', 60),
    dbu_min: numVal('rfDbuMin', 40),
    dbu_max: numVal('rfDbuMax', 100),
    environment: envEl ? envEl.value : 'open',
    use_terrain: terrainEl ? terrainEl.checked : true
  };
}

function updateRfSummaryBadge() {
  const badge = document.getElementById('rfSummaryBadge');
  if (!badge) return;
  const cfg = getRfConfigFromDOM();
  const terrainIcon = cfg.use_terrain ? '⛰️' : '—';
  badge.textContent = `${cfg.freq_mhz} MHz · ${cfg.tx_power_w} W · ≥${cfg.threshold_dbu} dBu ${terrainIcon}`;
}

// Generar Mapa enviando datos al Backend
async function generateMap(silent = false, cajetin_info = null) {
  const btn = document.getElementById('btnGenerateMap');
  btn.disabled = true;
  btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Generando...';
  
  if (!silent) {
    showLoading(true);
  }

  // Recopilar valores más recientes del DOM
  collectCurrentDataFromDOM();
  const grid_step = document.getElementById('gridStepSelect').value;
  const coord_system = document.getElementById('coordSystemSelect').value;
  const show_perimeter_markers = document.getElementById('chkShowPerimeterMarkers').checked;
  const rf_config = getRfConfigFromDOM();

  try {
    const res = await fetch('/api/generate-map', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ...currentData,
        grid_step: grid_step,
        coord_system: coord_system,
        show_perimeter_markers: show_perimeter_markers,
        cajetin_info: cajetin_info,
        rf_config: rf_config
      })
    });

    const json = await res.json();
    if (json.status === 'ok') {
      reloadMapFrame(json.map_url);
    } else {
      showLoading(false);
      if (!silent) alert('⚠️ No se pudo generar el mapa: ' + json.message);
    }
  } catch (err) {
    showLoading(false);
    if (!silent) alert('❌ Error de comunicación al generar el mapa: ' + err);
  } finally {
    btn.disabled = false;
    btn.innerHTML = '<i class="fa-solid fa-bolt"></i> Generar Mapa';
  }
}

// Exportar Mapa como Imagen (PNG) usando html2canvas (Excluyendo modales y controles superpuestos)
async function exportMapPNG() {
  const container = document.getElementById('mapExportContainer');
  const iframe = document.getElementById('mapFrame');
  if (!container || !iframe) return;

  const btn = document.getElementById('btnExportPNG');
  const origBtnHtml = btn ? btn.innerHTML : '';
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Exportando...';
  }

  // Elementos a ocultar temporalmente para que no salgan sobre el mapa en el PNG
  const hiddenElements = [];
  const hideElement = (el) => {
    if (el) {
      hiddenElements.push({
        el: el,
        prevDisplay: el.style.display,
        prevVisibility: el.style.visibility
      });
      el.style.display = 'none';
      el.style.visibility = 'hidden';
      el.setAttribute('data-html2canvas-ignore', 'true');
    }
  };

  try {
    const iframeDoc = iframe.contentDocument || iframe.contentWindow.document;

    // 1. Ocultar modales y elementos flotantes dentro del iframe del mapa
    if (iframeDoc) {
      // Modal / leyenda flotante de la escala RF y botón PDF
      hideElement(iframeDoc.getElementById('maplegend'));
      // Cajetín si estuviese visible
      hideElement(iframeDoc.getElementById('cajetin-plano'));
      // Controles interactivos de Leaflet (botones de zoom, capas, regla, minimap, herramientas de dibujo)
      iframeDoc.querySelectorAll('.leaflet-control-container, .leaflet-popup, .leaflet-tooltip-pane .leaflet-popup').forEach(el => {
        hideElement(el);
      });
    }

    // 2. Ocultar modales, overlays y controles en la página principal
    hideElement(document.getElementById('loadingOverlay'));
    hideElement(document.getElementById('btnRestoreSidebar'));
    hideElement(document.getElementById('pdfPreviewOverlay'));
    document.querySelectorAll('.modal-backdrop').forEach(el => hideElement(el));

    // Determinar el elemento exacto del mapa a capturar
    let targetElement = container;
    if (iframeDoc) {
      targetElement = iframeDoc.querySelector('.folium-map') || iframeDoc.getElementById('map') || iframeDoc.body;
    }

    const canvas = await html2canvas(targetElement, {
      useCORS: true,
      allowTaint: true,
      logging: false,
      scale: 3,
      imageTimeout: 0,
      ignoreElements: (element) => {
        if (!element) return false;
        if (element.getAttribute && element.getAttribute('data-html2canvas-ignore') === 'true') return true;
        const id = element.id || '';
        const className = typeof element.className === 'string' ? element.className : '';
        if (id === 'maplegend' || id === 'cajetin-plano' || id === 'loadingOverlay' || id === 'btnRestoreSidebar' || id === 'pdfPreviewOverlay') return true;
        if (className.includes('leaflet-control') || className.includes('modal-backdrop')) return true;
        return false;
      }
    });

    const image = canvas.toDataURL("image/png");
    const link = document.createElement('a');
    link.href = image;
    link.download = `Mapa_Draw_Advance_${Date.now()}.png`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  } catch (err) {
    console.warn("Fallo al capturar canvas PNG:", err);
    alert("⚠️ No se pudo generar la exportación PNG del mapa: " + err);
  } finally {
    // Restaurar visibilidad original de todos los elementos
    hiddenElements.forEach(item => {
      item.el.style.display = item.prevDisplay;
      item.el.style.visibility = item.prevVisibility;
      item.el.removeAttribute('data-html2canvas-ignore');
    });

    if (btn) {
      btn.disabled = false;
      btn.innerHTML = origBtnHtml;
    }
  }
}

// Centrar el mapa automáticamente hacia la mayor concentración de puntos dibujados
function centerMapOnMainPoints() {
  collectCurrentDataFromDOM();
  const pts = [];

  const pushValid = (lat, lon) => {
    const la = parseFloat(lat);
    const lo = parseFloat(lon);
    if (!isNaN(la) && !isNaN(lo) && la >= -90 && la <= 90 && lo >= -180 && lo <= 180) {
      if (Math.abs(la) > 0.0001 || Math.abs(lo) > 0.0001) {
        pts.push([la, lo]);
      }
    }
  };

  (currentData.localizacion || []).forEach(p => pushValid(p.norte, p.este));
  (currentData.linea || []).forEach(p => pushValid(p.norte, p.este));
  (currentData.circulo || []).forEach(p => pushValid(p.norte, p.este));
  (currentData.radiacion || []).forEach(p => {
    pushValid(p.norte, p.este);
    // Incluir también el extremo del radial para encuadrar la cobertura
    const lat1 = parseFloat(p.norte);
    const lon1 = parseFloat(p.este);
    const ang = parseFloat(p.angulo);
    const distKm = parseFloat(p.distancia);
    if (!isNaN(lat1) && !isNaN(lon1) && !isNaN(ang) && !isNaN(distKm) && distKm > 0) {
      const R = 6378.137;
      const brng = ang * Math.PI / 180;
      const rLat1 = lat1 * Math.PI / 180;
      const rLon1 = lon1 * Math.PI / 180;
      const rLat2 = Math.asin(Math.sin(rLat1) * Math.cos(distKm / R) + Math.cos(rLat1) * Math.sin(distKm / R) * Math.cos(brng));
      const rLon2 = rLon1 + Math.atan2(Math.sin(brng) * Math.sin(distKm / R) * Math.cos(rLat1), Math.cos(distKm / R) - Math.sin(rLat1) * Math.sin(rLat2));
      pushValid(rLat2 * 180 / Math.PI, rLon2 * 180 / Math.PI);
    }
  });

  const iframe = document.getElementById('mapFrame');
  if (!iframe || !iframe.contentWindow) return;

  try {
    if (typeof iframe.contentWindow.centerLeafletMapOnPoints === 'function') {
      const ok = iframe.contentWindow.centerLeafletMapOnPoints(pts);
      if (!ok) {
        alert('No hay puntos dibujados en el mapa para centrar.');
      }
      return;
    }

    // Respaldo directo con instancia L.Map si el iframe aún no se regeneró
    const win = iframe.contentWindow;
    let mapObj = null;
    for (const key in win) {
      try {
        if (win[key] && win.L && win[key] instanceof win.L.Map) {
          mapObj = win[key];
          break;
        }
      } catch (e) {}
    }
    if (!mapObj) return;

    const targetPts = selectDensestPointCluster(pts);
    if (!targetPts.length) {
      alert('No hay puntos dibujados en el mapa para centrar.');
      return;
    }
    if (targetPts.length === 1) {
      mapObj.setView(targetPts[0], 14, { animate: true });
    } else {
      mapObj.fitBounds(win.L.latLngBounds(targetPts), { padding: [45, 45], maxZoom: 16, animate: true });
    }
  } catch (err) {
    console.warn('Error al centrar el mapa:', err);
  }
}

// Selecciona el clúster con mayor cantidad de puntos (evita que un punto lejano/aislado aleje el zoom)
function selectDensestPointCluster(points) {
  if (!points || points.length <= 2) return points || [];

  const haversineKm = (a, b) => {
    const toRad = d => d * Math.PI / 180;
    const dLat = toRad(b[0] - a[0]);
    const dLon = toRad(b[1] - a[1]);
    const s = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a[0])) * Math.cos(toRad(b[0])) * Math.sin(dLon / 2) ** 2;
    return 6371.0088 * 2 * Math.atan2(Math.sqrt(s), Math.sqrt(1 - s));
  };

  // Si todos los puntos ya están en un radio razonable (< 150 km), encuadrar todos
  let maxSpanKm = 0;
  for (let i = 0; i < points.length; i++) {
    for (let j = i + 1; j < points.length; j++) {
      const d = haversineKm(points[i], points[j]);
      if (d > maxSpanKm) maxSpanKm = d;
    }
  }
  if (maxSpanKm <= 150) return points;

  // Agrupar en componentes conectados (umbral 100 km) y elegir el grupo con mayor cantidad de puntos
  const visited = new Array(points.length).fill(false);
  let bestCluster = [];
  for (let i = 0; i < points.length; i++) {
    if (visited[i]) continue;
    const cluster = [];
    const queue = [i];
    visited[i] = true;
    while (queue.length > 0) {
      const curr = queue.shift();
      cluster.push(points[curr]);
      for (let j = 0; j < points.length; j++) {
        if (!visited[j] && haversineKm(points[curr], points[j]) <= 100) {
          visited[j] = true;
          queue.push(j);
        }
      }
    }
    if (cluster.length > bestCluster.length) {
      bestCluster = cluster;
    }
  }
  return bestCluster.length ? bestCluster : points;
}

// Actualizar métricas y estado de la capa de Vista Previa PDF
function updatePdfPreviewMetrics() {
  const overlay = document.getElementById('pdfPreviewOverlay');
  if (!overlay || overlay.style.display === 'none') return;

  const container = document.getElementById('mapExportContainer');
  const frame = document.getElementById('pdfPreviewFrame');
  const warn = document.getElementById('pdfPreviewOverflowWarn');
  const cajGhost = document.getElementById('pdfPreviewCajetinGhost');
  const chkIncludeCajetin = document.getElementById('chkIncludeCajetin');

  if (cajGhost && chkIncludeCajetin) {
    cajGhost.style.display = chkIncludeCajetin.checked ? 'flex' : 'none';
  }

  if (container && frame && warn) {
    const cRect = container.getBoundingClientRect();
    const fRect = frame.getBoundingClientRect();
    const overflows = fRect.width > cRect.width + 2 || fRect.height > cRect.height + 2;
    warn.style.display = overflows ? 'inline' : 'none';
  }
}

// Exportar Mapa como PDF / Plano Técnico con Cajetín
function exportMapPDF() {
  const iframe = document.getElementById('mapFrame');
  try {
    if (iframe && iframe.contentWindow) {
      if (typeof iframe.contentWindow.fixLeafletMapSize === 'function') {
        iframe.contentWindow.fixLeafletMapSize();
      }
      iframe.contentWindow.focus();
      iframe.contentWindow.print();
    } else {
      window.print();
    }
  } catch (e) {
    window.print();
  }
}

// ----------------------------------------------------
// Exportación a AutoCAD y Open CAD (DXF y COM)
// ----------------------------------------------------
function initCADFeatures() {
  const btnOpenCADModal = document.getElementById('btnOpenCADModal');
  const cadModal = document.getElementById('cadModal');
  const btnCloseCADModal = document.getElementById('btnCloseCADModal');
  const btnConfirmExportDXF = document.getElementById('btnConfirmExportDXF');
  const btnSendToActiveAutoCAD = document.getElementById('btnSendToActiveAutoCAD');
  const chkCadBasemap = document.getElementById('cad_include_basemap');
  const cadBasemapStyleGroup = document.getElementById('cadBasemapStyleGroup');

  if (chkCadBasemap && cadBasemapStyleGroup) {
    chkCadBasemap.addEventListener('change', () => {
      cadBasemapStyleGroup.style.opacity = chkCadBasemap.checked ? '1' : '0.45';
      cadBasemapStyleGroup.style.pointerEvents = chkCadBasemap.checked ? 'auto' : 'none';
    });
  }

  if (btnOpenCADModal && cadModal) {
    btnOpenCADModal.addEventListener('click', () => {
      // Sincronizar el sistema seleccionado con el selector principal
      const mainSys = document.getElementById('coordSystemSelect');
      const cadSys = document.getElementById('cad_coord_system');
      if (mainSys && cadSys) {
        cadSys.value = mainSys.value === 'utm' ? 'utm' : 'utm'; // por defecto métrico para CAD
      }
      // Sugerir nombre de archivo basado en el proyecto actual
      const cadFilename = document.getElementById('cad_filename');
      if (cadFilename) {
        if (currentProject) {
          cadFilename.value = currentProject.replace(/\.(xlsx|xls)$/i, '') + '.dxf';
        } else {
          cadFilename.value = `Plano_CAD_${new Date().toISOString().slice(0,10)}.dxf`;
        }
      }
      cadModal.style.display = 'flex';
    });
  }

  if (btnCloseCADModal && cadModal) {
    btnCloseCADModal.addEventListener('click', () => cadModal.style.display = 'none');
  }

  if (cadModal) {
    cadModal.addEventListener('click', (e) => {
      if (e.target === cadModal) cadModal.style.display = 'none';
    });
  }

  // Descargar Archivo DXF (o ZIP con DXF + Mapa de Fondo PNG a escala)
  if (btnConfirmExportDXF) {
    btnConfirmExportDXF.addEventListener('click', async () => {
      const coordSys = document.getElementById('cad_coord_system').value || 'utm';
      const filename = document.getElementById('cad_filename').value.trim() || 'mapa_cad.dxf';
      const includeBasemap = document.getElementById('cad_include_basemap') ? document.getElementById('cad_include_basemap').checked : false;
      const basemapStyle = document.getElementById('cad_basemap_style') ? document.getElementById('cad_basemap_style').value : 'satellite';
      const data = collectCurrentDataFromDOM() || currentData || {};

      const origText = btnConfirmExportDXF.innerHTML;
      btnConfirmExportDXF.disabled = true;
      btnConfirmExportDXF.innerHTML = includeBasemap
        ? '<i class="fa-solid fa-spinner fa-spin"></i> Generando DXF + Mapa...'
        : '<i class="fa-solid fa-spinner fa-spin"></i> Generando DXF...';

      try {
        const res = await fetch('/api/cad/export-dxf', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            localizacion: data.localizacion || [],
            linea: data.linea || [],
            circulo: data.circulo || [],
            radiacion: data.radiacion || [],
            coord_system: coordSys,
            filename: filename,
            include_basemap: includeBasemap,
            basemap_style: basemapStyle
          })
        });

        if (res.ok) {
          const blob = await res.blob();
          const isZip = (res.headers.get('X-CAD-Format') === 'zip') || (res.headers.get('Content-Type') || '').includes('zip');
          const stem = filename.replace(/\.dxf$/i, '');
          const downloadName = isZip ? `${stem}_CAD_con_mapa.zip` : (filename.endsWith('.dxf') ? filename : filename + '.dxf');
          const downloadUrl = window.URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = downloadUrl;
          a.download = downloadName;
          document.body.appendChild(a);
          a.click();
          a.remove();
          window.URL.revokeObjectURL(downloadUrl);
          cadModal.style.display = 'none';
        } else {
          const errData = await res.json();
          alert('⚠️ Error al generar DXF: ' + (errData.message || 'Error desconocido'));
        }
      } catch (err) {
        alert('❌ Error de conexión al generar DXF: ' + err);
      } finally {
        btnConfirmExportDXF.disabled = false;
        btnConfirmExportDXF.innerHTML = origText;
      }
    });
  }

  // Enviar directamente a AutoCAD activo vía COM
  if (btnSendToActiveAutoCAD) {
    btnSendToActiveAutoCAD.addEventListener('click', async () => {
      const coordSys = document.getElementById('cad_coord_system').value || 'utm';
      const includeBasemap = document.getElementById('cad_include_basemap') ? document.getElementById('cad_include_basemap').checked : false;
      const basemapStyle = document.getElementById('cad_basemap_style') ? document.getElementById('cad_basemap_style').value : 'satellite';
      const data = collectCurrentDataFromDOM() || currentData || {};

      const origText = btnSendToActiveAutoCAD.innerHTML;
      btnSendToActiveAutoCAD.disabled = true;
      btnSendToActiveAutoCAD.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Conectando con AutoCAD...';

      try {
        const res = await fetch('/api/cad/send-active', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            localizacion: data.localizacion || [],
            linea: data.linea || [],
            circulo: data.circulo || [],
            radiacion: data.radiacion || [],
            coord_system: coordSys,
            include_basemap: includeBasemap,
            basemap_style: basemapStyle
          })
        });

        const json = await res.json();
        if (json.status === 'ok') {
          alert('✅ ' + json.message);
          cadModal.style.display = 'none';
        } else {
          alert('⚠️ ' + json.message);
        }
      } catch (err) {
        alert('❌ Error al comunicarse con AutoCAD: ' + err);
      } finally {
        btnSendToActiveAutoCAD.disabled = false;
        btnSendToActiveAutoCAD.innerHTML = origText;
      }
    });
  }

  const btnSendToOpenCAD = document.getElementById('btnSendToOpenCAD');
  if (btnSendToOpenCAD) {
    btnSendToOpenCAD.addEventListener('click', async () => {
      const data = collectCurrentDataFromDOM() || currentData || {};
      const coordSys = document.getElementById('cad_coord_system') ? document.getElementById('cad_coord_system').value : 'utm';
      const includeBasemap = document.getElementById('cad_include_basemap') ? document.getElementById('cad_include_basemap').checked : false;
      const basemapStyle = document.getElementById('cad_basemap_style') ? document.getElementById('cad_basemap_style').value : 'satellite';
      const origText = btnSendToOpenCAD.innerHTML;
      btnSendToOpenCAD.disabled = true;
      btnSendToOpenCAD.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Conectando con Open CAD Studio...';

      try {
        const res = await fetch('/api/cad/send-opencad', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            localizacion: data.localizacion || [],
            linea: data.linea || [],
            circulo: data.circulo || [],
            radiacion: data.radiacion || [],
            coord_system: coordSys,
            include_basemap: includeBasemap,
            basemap_style: basemapStyle
          })
        });

        const json = await res.json();
        if (json.status === 'ok') {
          alert('✅ ' + json.message);
          cadModal.style.display = 'none';
        } else {
          alert('⚠️ ' + json.message);
        }
      } catch (err) {
        alert('❌ Error al comunicarse con Open CAD Studio: ' + err);
      } finally {
        btnSendToOpenCAD.disabled = false;
        btnSendToOpenCAD.innerHTML = origText;
      }
    });
  }
}

// ----------------------------------------------------
// Asistente Inteligente de CAD & Órdenes en Lenguaje Natural
// ----------------------------------------------------
function initAIAssistant() {
  const btnToggleAIAssistant = document.getElementById('btnToggleAIAssistant');
  const aiDrawer = document.getElementById('aiAssistantDrawer');
  const btnCloseAIDrawer = document.getElementById('btnCloseAIDrawer');
  const btnToggleAISettings = document.getElementById('btnToggleAISettings');
  const aiSettingsPanel = document.getElementById('aiSettingsPanel');
  const btnRefreshOllamaModels = document.getElementById('btnRefreshOllamaModels');
  const btnSendAICommand = document.getElementById('btnSendAICommand');
  const aiPromptInput = document.getElementById('aiPromptInput');
  const aiChatFeed = document.getElementById('aiChatFeed');

  if (btnToggleAIAssistant && aiDrawer) {
    btnToggleAIAssistant.addEventListener('click', () => {
      const isVisible = aiDrawer.style.display === 'flex';
      aiDrawer.style.display = isVisible ? 'none' : 'flex';
      if (!isVisible && aiPromptInput) aiPromptInput.focus();
    });
  }

  if (btnCloseAIDrawer && aiDrawer) {
    btnCloseAIDrawer.addEventListener('click', () => {
      aiDrawer.style.display = 'none';
    });
  }

  if (btnToggleAISettings && aiSettingsPanel) {
    btnToggleAISettings.addEventListener('click', () => {
      aiSettingsPanel.style.display = aiSettingsPanel.style.display === 'none' ? 'block' : 'none';
    });
  }

  // Presets para alternar entre Ollama (11434) y llama.cpp (8080)
  const btnPresetOllama = document.getElementById('btnPresetOllama');
  const btnPresetLlamaCpp = document.getElementById('btnPresetLlamaCpp');
  const urlInput = document.getElementById('aiOllamaUrl');

  function updatePresetButtonsState(url) {
    if (!btnPresetOllama || !btnPresetLlamaCpp) return;
    if (url.includes('8080')) {
      btnPresetLlamaCpp.classList.add('active-preset');
      btnPresetOllama.classList.remove('active-preset');
    } else {
      btnPresetOllama.classList.add('active-preset');
      btnPresetLlamaCpp.classList.remove('active-preset');
    }
  }

  // Cargar URL previa guardada en localStorage si existe
  const savedUrl = localStorage.getItem('mapdraw_llm_url');
  if (savedUrl && urlInput) {
    urlInput.value = savedUrl;
    updatePresetButtonsState(savedUrl);
  }

  if (btnPresetOllama && urlInput) {
    btnPresetOllama.addEventListener('click', () => {
      urlInput.value = 'http://localhost:11434';
      localStorage.setItem('mapdraw_llm_url', urlInput.value);
      updatePresetButtonsState(urlInput.value);
      checkLLMStatus();
    });
  }

  if (btnPresetLlamaCpp && urlInput) {
    btnPresetLlamaCpp.addEventListener('click', () => {
      urlInput.value = 'http://localhost:8080';
      localStorage.setItem('mapdraw_llm_url', urlInput.value);
      updatePresetButtonsState(urlInput.value);
      checkLLMStatus();
    });
  }

  if (urlInput) {
    urlInput.addEventListener('change', () => {
      localStorage.setItem('mapdraw_llm_url', urlInput.value.trim());
      updatePresetButtonsState(urlInput.value.trim());
      checkLLMStatus();
    });
  }

  // Verificar estado del servidor LLM (Ollama o llama.cpp) y listar modelos
  async function checkLLMStatus() {
    const apiUrl = urlInput ? urlInput.value.trim() : 'http://localhost:11434';
    const dot = document.getElementById('ollamaStatusDot');
    const text = document.getElementById('ollamaStatusText');
    const modelSelect = document.getElementById('aiModelSelect');

    try {
      const res = await fetch(`/api/ollama/status?url=${encodeURIComponent(apiUrl)}`);
      const json = await res.json();
      if (json.online) {
        if (dot) {
          dot.className = 'status-dot dot-online';
        }
        const prov = json.provider || (apiUrl.includes('8080') ? 'llama.cpp' : 'Ollama');
        if (text) {
          text.textContent = `${prov} Conectado (${json.models.length} modelos)`;
          text.style.color = '#10b981';
        }
        if (modelSelect && json.models && json.models.length > 0) {
          const prevVal = modelSelect.value;
          modelSelect.innerHTML = '';
          json.models.forEach(m => {
            const opt = document.createElement('option');
            opt.value = m;
            opt.textContent = m;
            modelSelect.appendChild(opt);
          });
          if (json.models.includes(prevVal)) {
            modelSelect.value = prevVal;
          } else if (json.default_model && json.models.includes(json.default_model)) {
            modelSelect.value = json.default_model;
          }
        }
      } else {
        if (dot) {
          dot.className = 'status-dot dot-offline';
        }
        if (text) {
          const prov = apiUrl.includes('8080') ? 'llama.cpp' : 'Ollama';
          text.textContent = `${prov} Offline (Modo Local)`;
          text.style.color = '#f59e0b';
        }
      }
    } catch (e) {
      if (dot) dot.className = 'status-dot dot-offline';
      if (text) text.textContent = 'Servidor no detectado';
    }
  }

  if (btnRefreshOllamaModels) {
    btnRefreshOllamaModels.addEventListener('click', checkLLMStatus);
  }

  // Verificar al iniciar
  checkLLMStatus();

  // Chips de órdenes rápidas: solo copiar al input para permitir editar o revisar antes de enviar
  document.querySelectorAll('.ai-chip').forEach(chip => {
    chip.addEventListener('click', () => {
      const prompt = chip.getAttribute('data-prompt');
      if (prompt && aiPromptInput) {
        aiPromptInput.value = prompt;
        aiPromptInput.focus();
        aiPromptInput.setSelectionRange(aiPromptInput.value.length, aiPromptInput.value.length);
      }
    });
  });

  // Enviar comando con Enter (Shift+Enter para salto de línea)
  if (aiPromptInput) {
    aiPromptInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        submitAICommand();
      }
    });
  }

  if (btnSendAICommand) {
    btnSendAICommand.addEventListener('click', submitAICommand);
  }

  async function submitAICommand() {
    if (!aiPromptInput) return;
    const prompt = aiPromptInput.value.trim();
    if (!prompt) return;

    aiPromptInput.value = '';

    // Agregar burbuja del usuario
    appendChatMessage('user', escapeHtml(prompt));

    // Burbuja de espera / procesamiento
    const loadingId = 'ai-loading-' + Date.now();
    appendChatMessage('ai', '<i class="fa-solid fa-spinner fa-spin"></i> Interpretando orden geométrica...', loadingId);

    const modelSelect = document.getElementById('aiModelSelect');
    const urlInput = document.getElementById('aiOllamaUrl');
    const model = modelSelect ? modelSelect.value : 'qwen2.5-coder:7b';
    const apiUrl = urlInput ? urlInput.value.trim() : 'http://localhost:11434';

    try {
      const current = collectCurrentDataFromDOM() || currentData || {};
      const res = await fetch('/api/ai/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: prompt,
          data: current,
          model: model,
          api_url: apiUrl
        })
      });

      const json = await res.json();
      removeChatMessage(loadingId);

      if (json.status === 'ok') {
        let msgHtml = `<div>${escapeHtml(json.explanation)}</div>`;
        if (json.summary && json.summary.length > 0) {
          msgHtml += `<div style="margin-top:6px; font-size:0.78rem; color:#a7f3d0;"><i class="fa-solid fa-check"></i> <strong>Aplicado:</strong> ${json.summary.join(', ')}</div>`;
        }
        appendChatMessage('ai', msgHtml);

        // Actualizar datos globales y tablas
        if (json.data) {
          currentData = json.data;
          renderAllTables();
          // Regenerar el mapa para ver los cambios de inmediato
          generateMap(false);
        }
      } else {
        appendChatMessage('ai', `⚠️ <strong>Aviso:</strong> ${escapeHtml(json.message || 'No se pudo procesar la orden.')}`);
      }
    } catch (err) {
      removeChatMessage(loadingId);
      appendChatMessage('ai', `❌ <strong>Error:</strong> No se pudo conectar con el servidor: ${err}`);
    }
  }

  function appendChatMessage(sender, htmlContent, id = null) {
    if (!aiChatFeed) return;
    const msgDiv = document.createElement('div');
    msgDiv.className = `chat-msg msg-${sender}`;
    if (id) msgDiv.id = id;

    const bubble = document.createElement('div');
    bubble.className = 'msg-bubble';
    bubble.innerHTML = htmlContent;

    msgDiv.appendChild(bubble);
    aiChatFeed.appendChild(msgDiv);
    aiChatFeed.scrollTop = aiChatFeed.scrollHeight;
  }

  function removeChatMessage(id) {
    const el = document.getElementById(id);
    if (el) el.remove();
  }

  function escapeHtml(text) {
    const map = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' };
    return (text || '').replace(/[&<>"']/g, m => map[m]);
  }
}

