// Página del carro trazador. Todo lo que se dibuja sale del monitor serie (WebSocket /ws);
// sin conexión la página solo muestra cómo conectar.
'use strict';

const $ = (id) => document.getElementById(id);
const raiz = document.documentElement;
const color = (v) => getComputedStyle(raiz).getPropertyValue(v).trim();

const TIPOS = {
  cuadrado: { etiqueta: 'Cuadrado', medidas: { lado: 30 } },
  triangulo: { etiqueta: 'Triángulo', medidas: { lado: 25 } },
  rectangulo: { etiqueta: 'Rectángulo', medidas: { ancho: 30, alto: 20 } },
  circulo: { etiqueta: 'Círculo', medidas: { radio: 15 } },
  poligono: { etiqueta: 'Polígono', medidas: { lados: 6, lado: 20 } },
  estrella: { etiqueta: 'Estrella', medidas: { lado: 25 } },
  casa: { etiqueta: 'Casa', medidas: { lado: 15 } },
  casasol: { etiqueta: 'Casa con sol', medidas: { lado: 30 } },
  pino: { etiqueta: 'Pino', medidas: { alto: 30 } },
  texto: { etiqueta: 'Texto', medidas: { altura: 12 } },
  recta: { etiqueta: 'Prueba: recta', medidas: { largo: 30 } },
  giro: { etiqueta: 'Prueba: giro', medidas: { grados: 90 } },
  esquina: { etiqueta: 'Prueba: esquina', medidas: { lado: 10 } },
};
const UNIDAD = { lados: '', grados: ' (°)' };

let estado = { conectado: false };          // lo último que mandó el servidor
let seg = null;                              // seguimiento de la figura en curso
let rastro = [];                             // trazo real de la punta del plumón (cm); null = plumón arriba
let motores = [];                            // [ms, refL, refR, vL, vR]
let previa = null;                           // { figura, sim, inicio } para "Ver cómo la dibuja"
let elegida = null;                          // figura del panel (vista previa del servidor)
let pedido = { tipo: 'cuadrado', medidas: { ...TIPOS.cuadrado.medidas }, horario: true, texto: null, palabra: 'ROBOTICA' };
let molde = null;
let sucio = true;

// ---- Tema ------------------------------------------------------------------------------
function ponerTema(t) {
  raiz.dataset.tema = t;
  try { localStorage.setItem('tema', t); } catch {}
  document.querySelectorAll('.temas button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.tema === t));
  sucio = true;
}
document.querySelectorAll('.temas button').forEach((b) => b.addEventListener('click', () => ponerTema(b.dataset.tema)));
ponerTema(raiz.dataset.tema || 'ambar');

// ---- Servidor ------------------------------------------------------------------------------
async function api(ruta, cuerpo) {
  const r = await fetch(ruta, cuerpo === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(datos.detail || `Error ${r.status}`);
  return datos;
}

async function cargarPuertos() {
  const sel = $('puertos');
  const antes = sel.value;
  try {
    const lista = await api('/api/puertos');
    sel.innerHTML = lista.length ? '' : '<option value="">No hay puertos. Revisa el cable.</option>';
    for (const p of lista) sel.add(new Option(`${p.id} · ${p.descripcion}`.replace(`${p.id} · ${p.id}`, p.id), p.id));
    if (lista.some((p) => p.id === antes)) sel.value = antes;
  } catch (e) { sel.innerHTML = `<option value="">${e.message}</option>`; }
}
$('refrescar').addEventListener('click', cargarPuertos);

$('conectar').addEventListener('click', async () => {
  const b = $('conectar');
  b.disabled = true;
  try {
    if (estado.conectado) await api('/api/desconectar', {});
    else if ($('puertos').value) await api('/api/conectar', { puerto: $('puertos').value });
  } catch (e) { $('placa-firmware').textContent = e.message; }
  b.disabled = false;
});

function abrirSocket() {
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
  ws.onmessage = (ev) => recibir(JSON.parse(ev.data));
  ws.onclose = () => { recibir({ tipo: 'estado', conectado: false, aviso: 'Se cerró la página del servidor.' }); setTimeout(abrirSocket, 1500); };
}

function recibir(m) {
  if (m.tipo === 'estado') {
    estado = m;
    seg = m.seguimiento ? { ...m.seguimiento, figura: m.figura } : null;
    rastro = m.seguimiento?.rastro?.slice() || [];
    motores = m.motores || [];
    if (!m.conectado) { previa = null; elegida = null; }
    $('consola-texto').textContent = (m.consola || []).join('\n');
    pintarConexion(m.aviso);
    if (m.conectado && !elegida) pedirVistaPrevia();
  } else if (m.tipo === 'linea') {
    if (m.texto.startsWith('GUARDADA')) avisar(`Guardada en el carro: ${m.texto.slice(13)}. Desconecta el cable y enciéndelo: a los 5 s empieza a dibujar.`);
    else if (m.texto.startsWith('ERROR')) avisar(`El carro respondió: ${m.texto}`, 'error');
    const pre = $('consola-texto');
    const abajo = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 8;
    pre.textContent += (pre.textContent ? '\n' : '') + m.texto;
    if (pre.textContent.length > 20000) pre.textContent = pre.textContent.slice(-15000);
    if (abajo) pre.scrollTop = pre.scrollHeight;
  } else if (m.tipo === 'muestra') {
    const [ms, x, y, th, refL, refR, vL, vR] = m.m;
    motores.push([ms, refL, refR, vL, vR]);
    if (motores.length > 300) motores.shift();
    if (seg) seg.pose = [x, y, th];
  } else if (m.tipo === 'progreso' && seg) {
    Object.assign(seg, m);
    const u = rastro.length ? rastro[rastro.length - 1] : null;
    if (m.punta && (!u || Math.hypot(u[0] - m.punta[0], u[1] - m.punta[1]) > 0.05)) rastro.push(m.punta);
    else if (!m.punta && u) rastro.push(null);
    if (seg.tramo !== null) previa = null;
  }
  pintarEstado();
  sucio = true;
}

// ---- Conexión y estado ------------------------------------------------------------------------
function pintarConexion(aviso) {
  const c = estado.conectado;
  $('placa').dataset.conectado = c;
  $('placa-puerto').textContent = c ? (estado.puerto === 'demo' ? 'Demo' : estado.puerto) : 'Sin carro';
  $('placa-firmware').textContent = c
    ? ({ v1: 'carro_trazador v1', original: 'carro.c original' }[estado.firmware] || 'Esperando al carro…')
    : (aviso || 'Conecta el cable USB');
  $('conectar').textContent = c ? 'Desconectar' : 'Conectar';
  $('vacio').hidden = c;
  $('trabajo').hidden = !c;
  $('derecha').hidden = !c;
  if (!c) cargarPuertos();
}

function pintarEstado() {
  if (!estado.conectado) return;
  const fig = seg?.figura || elegida;
  $('figura-nombre').textContent = fig ? (fig.tipo === 'giro' ? fig.nombre : `${fig.nombre} cm`) : 'Elige una figura';
  const texto = $('estado-texto');
  let t = 'El carro está quieto. Elige una figura y pulsa Dibujar.', tono = '';
  if (previa) t = 'Así la dibujaría el carro. Nada se movió todavía.';
  if (seg) {
    if (seg.motivo) { t = `Se detuvo: ${seg.motivo}`; tono = 'error'; }
    else if (seg.terminado) { t = 'Figura terminada.'; tono = 'ok'; }
    else if (seg.tramo !== null && seg.tramo !== undefined) {
      const tr = seg.figura.tramos[seg.tramo];
      t = `Tramo ${seg.tramo + 1} de ${seg.figura.tramos.length}: ${tr.nombre}`;
    } else t = 'Bajando la pluma…';
  }
  texto.textContent = t; texto.dataset.tono = tono;

  const cont = $('contador');
  cont.hidden = !seg;
  if (seg) {
    const [hechos, total] = seg.lados || [0, 0];
    $('contador-num').textContent = hechos;
    const unidad = seg.figura.tipo === 'circulo' ? 'vuelta' : seg.figura.tipo === 'texto' ? 'trazos' : (total === 1 ? 'lado' : 'lados');
    $('contador-de').textContent = `de ${total} ${unidad}`;
    cont.dataset.listo = seg.terminado;
  }
  const dibujando = seg && !seg.terminado && !seg.motivo && seg.tramo !== null;
  const soloCuadrado = estado.firmware === 'original' && elegida && elegida.orden !== 'FIG CUADRADO 30 H';
  $('dibujar').disabled = !elegida || dibujando || soloCuadrado;
  $('guardar').disabled = !elegida || dibujando || estado.firmware !== 'v1';
  $('parar').disabled = !dibujando;
  if (soloCuadrado) avisar('El firmware original solo dibuja el cuadrado de 30 cm horario. Carga carro_trazador para las demás.');
  $('motores-modo').textContent = previa ? 'simulado' : 'en vivo';
}

function avisar(texto, tono = '') { const a = $('aviso'); a.textContent = texto; a.dataset.tono = tono; }

// ---- Panel de figura ----------------------------------------------------------------------------
function armarPanel() {
  const tipos = $('tipos');
  tipos.innerHTML = '';
  for (const [id, t] of Object.entries(TIPOS)) {
    const b = document.createElement('button');
    b.type = 'button'; b.textContent = t.etiqueta; b.setAttribute('aria-pressed', id === pedido.tipo);
    b.addEventListener('click', () => {
      pedido = { ...pedido, tipo: id, medidas: { ...t.medidas }, texto: null };
      $('texto-figura').value = '';
      armarPanel(); pedirVistaPrevia();
    });
    tipos.append(b);
  }
  const med = $('medidas');
  med.innerHTML = '';
  if (pedido.tipo === 'texto') {      // la palabra, en mayúsculas (letras A B C I O R T)
    const l = document.createElement('label');
    l.innerHTML = '<span class="campo-etiqueta">Palabra (A B C I O R T)</span>';
    const i = document.createElement('input');
    Object.assign(i, { className: 'campo', value: pedido.palabra, maxLength: 10, autocomplete: 'off' });
    i.addEventListener('input', () => { i.value = i.value.toUpperCase(); pedido.palabra = i.value; pedido.texto = null; pedirVistaPrevia(); });
    l.append(i); med.append(l);
  }
  for (const [nombre, valor] of Object.entries(pedido.medidas)) {
    const l = document.createElement('label');
    const unidad = UNIDAD[nombre] ?? ' (cm)';
    l.innerHTML = `<span class="campo-etiqueta">${nombre[0].toUpperCase() + nombre.slice(1)}${unidad}</span>`;
    const i = document.createElement('input');
    Object.assign(i, { className: 'campo', type: 'number', min: nombre === 'lados' ? 3 : 1, max: nombre === 'lados' ? 10 : (nombre === 'grados' ? 720 : 200), step: nombre === 'lados' ? 1 : 0.5, value: valor });
    i.addEventListener('input', () => { pedido.medidas[nombre] = Number(i.value); pedido.texto = null; pedirVistaPrevia(); });
    l.append(i); med.append(l);
  }
}
document.querySelectorAll('[data-sentido]').forEach((b) => b.addEventListener('click', () => {
  pedido.horario = b.dataset.sentido === 'h';
  document.querySelectorAll('[data-sentido]').forEach((o) => o.setAttribute('aria-pressed', o === b));
  pedido.texto = null; pedirVistaPrevia();
}));
$('texto-form').addEventListener('submit', (e) => { e.preventDefault(); pedido.texto = $('texto-figura').value.trim() || null; pedirVistaPrevia(); });

function cuerpoPedido() {
  if (pedido.texto) return { texto: pedido.texto };
  if (pedido.tipo === 'texto') return { texto: `texto ${pedido.palabra} ${pedido.medidas.altura}` };
  return { tipo: pedido.tipo, parametros: Object.values(pedido.medidas), horario: pedido.horario };
}

let espera;
function pedirVistaPrevia(animar = false) {
  clearTimeout(espera);
  espera = setTimeout(async () => {
    try {
      const r = await api('/api/vista-previa', cuerpoPedido());
      elegida = r.figura;
      avisar('');
      if (pedido.texto && TIPOS[r.figura.tipo]) {     // el director decidió la figura: reflejarla en el panel
        pedido.tipo = r.figura.tipo;
        pedido.medidas = Object.fromEntries(Object.keys(TIPOS[r.figura.tipo].medidas).map((k, i) => [k, r.figura.parametros[i]]));
        pedido.horario = r.figura.horario;
        if (r.figura.palabra) pedido.palabra = r.figura.palabra;
        document.querySelectorAll('[data-sentido]').forEach((o) => o.setAttribute('aria-pressed', (o.dataset.sentido === 'h') === pedido.horario));
        armarPanel();
      }
      previa = animar ? { figura: r.figura, sim: r.simulacion, inicio: performance.now() } : null;
    } catch (e) { elegida = null; previa = null; avisar(e.message, 'error'); }
    pintarEstado(); sucio = true;
  }, animar ? 0 : 180);
}

$('previa').addEventListener('click', () => { if (seg && !seg.terminado && !seg.motivo) return; seg = null; rastro = []; pedirVistaPrevia(true); });
$('dibujar').addEventListener('click', async () => {
  previa = null;
  try { await api('/api/dibujar', cuerpoPedido()); avisar(''); } catch (e) { avisar(e.message, 'error'); }
});
$('guardar').addEventListener('click', async () => {
  try { await api('/api/guardar', cuerpoPedido()); avisar('Guardando en el carro…'); } catch (e) { avisar(e.message, 'error'); }
});
$('parar').addEventListener('click', () => api('/api/parar', {}).catch((e) => avisar(e.message, 'error')));
$('consola-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const t = $('consola-entrada').value;
  if (!t.trim()) return;
  try { await api('/api/enviar', { texto: t }); $('consola-entrada').value = ''; } catch (err) { avisar(err.message, 'error'); }
});

// ---- Molde -----------------------------------------------------------------------------------
function ponerMolde(url, nombre) {
  const img = new Image();
  img.onload = () => { molde = img; sucio = true; };
  img.src = url;
  $('molde-nombre').textContent = nombre || 'Cambiar imagen';
}
$('molde').addEventListener('change', (e) => {
  const f = e.target.files[0];
  if (!f) return;
  const lector = new FileReader();
  lector.onload = () => {
    ponerMolde(lector.result, f.name);
    try { localStorage.setItem('molde', lector.result); localStorage.setItem('molde-nombre', f.name); } catch {}
  };
  lector.readAsDataURL(f);
});
$('opacidad').addEventListener('input', () => { sucio = true; });
try { const m = localStorage.getItem('molde'); if (m) ponerMolde(m, localStorage.getItem('molde-nombre')); } catch {}

// ---- Hoja ----------------------------------------------------------------------------------------
const lienzo = $('lienzo'), ctx = lienzo.getContext('2d');
new ResizeObserver(() => { sucio = true; }).observe($('hoja'));

function limites(fig, extra) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const ver = ([x, y]) => { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); };
  fig?.tramos.forEach((t) => t.puntos.forEach(ver));
  extra.forEach((p) => p && ver(p));
  if (!isFinite(x0)) return null;
  return { x0, y0, x1, y1 };
}

function largoParcial(puntos, frac) {
  const segs = [];
  let total = 0;
  for (let i = 1; i < puntos.length; i++) { const d = Math.hypot(puntos[i][0] - puntos[i - 1][0], puntos[i][1] - puntos[i - 1][1]); segs.push(d); total += d; }
  let falta = total * frac;
  const salida = [puntos[0]];
  for (let i = 1; i < puntos.length && falta > 0; i++) {
    const d = segs[i - 1];
    if (falta >= d) { salida.push(puntos[i]); falta -= d; continue; }
    const k = falta / d, a = puntos[i - 1], b = puntos[i];
    salida.push([a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]);
    falta = 0;
  }
  return salida;
}

function dibujar(ahora) {
  if (!estado.conectado) { sucio = false; return; }
  const rect = lienzo.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  if (lienzo.width !== Math.round(rect.width * dpr) || lienzo.height !== Math.round(rect.height * dpr)) {
    lienzo.width = Math.round(rect.width * dpr); lienzo.height = Math.round(rect.height * dpr);
  }
  const W = rect.width, H = rect.height;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  const fig = seg?.figura || previa?.figura || elegida;
  let simIdx = -1, simPose = null;
  if (previa) {
    const s = previa.sim, tt = (ahora - previa.inicio) / 1000 * 4;   // vista previa al cuádruple
    simIdx = s.t.findIndex((v) => v > tt);
    if (simIdx === -1) simIdx = s.t.length - 1;
    simPose = [s.x[simIdx], s.y[simIdx], s.theta[simIdx]];
  }
  const caja = limites(fig, seg ? rastro.concat(seg.pose ? [seg.pose] : []) : []);
  if (!caja) return;
  const margen = 56;
  const ancho = Math.max(caja.x1 - caja.x0, 10), alto = Math.max(caja.y1 - caja.y0, 10);
  const esc = Math.min((W - 2 * margen) / ancho, (H - 2 * margen - 24) / alto);
  const cx = (caja.x0 + caja.x1) / 2, cy = (caja.y0 + caja.y1) / 2;
  const P = ([x, y]) => [W / 2 + (x - cx) * esc, (H - 24) / 2 - (y - cy) * esc];   // y hacia arriba

  // cuadrícula cada 10 cm
  ctx.strokeStyle = 'rgba(255,255,255,.045)'; ctx.lineWidth = 1;
  const gx0 = Math.floor((cx - W / 2 / esc) / 10) * 10, gx1 = cx + W / 2 / esc;
  const gy0 = Math.floor((cy - H / 2 / esc) / 10) * 10, gy1 = cy + H / 2 / esc;
  ctx.beginPath();
  for (let x = gx0; x <= gx1; x += 10) { const [px] = P([x, 0]); ctx.moveTo(px, 0); ctx.lineTo(px, H); }
  for (let y = gy0; y <= gy1; y += 10) { const [, py] = P([0, y]); ctx.moveTo(0, py); ctx.lineTo(W, py); }
  ctx.stroke();

  // molde ajustado a la figura
  if (molde && fig) {
    const c = limites(fig, []);
    const [ax, ay] = P([c.x0, c.y1]), [bx, by] = P([c.x1, c.y0]);
    const w = bx - ax, h = by - ay, r = Math.min(w / molde.width, h / molde.height);
    const mw = molde.width * r, mh = molde.height * r;
    ctx.globalAlpha = Number($('opacidad').value) / 100;
    ctx.drawImage(molde, ax + (w - mw) / 2, ay + (h - mh) / 2, mw, mh);
    ctx.globalAlpha = 1;
  }

  // null en la lista corta la línea (plumón arriba)
  const linea = (puntos, estilo, grosor, rayas = []) => {
    if (puntos.length < 2) return;
    ctx.strokeStyle = estilo; ctx.lineWidth = grosor; ctx.setLineDash(rayas); ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    ctx.beginPath();
    let nuevo = true;
    for (const p of puntos) {
      if (!p) { nuevo = true; continue; }
      const [x, y] = P(p);
      if (nuevo) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      nuevo = false;
    }
    ctx.stroke(); ctx.setLineDash([]);
  };

  // figura esperada
  fig?.tramos.forEach((t) => t.dibuja && linea(t.puntos, color('--texto-suave'), 1.5, [6, 6]));
  // inicio
  if (fig) { const [sx, sy] = P([0, 0]); ctx.fillStyle = color('--texto-suave'); ctx.beginPath(); ctx.arc(sx, sy, 3.5, 0, 7); ctx.fill(); }

  // lo pintado
  const tinta = seg?.terminado ? color('--ok') : color('--acento');
  if (seg) {
    seg.figura.tramos.forEach((t, i) => { if (t.dibuja && seg.progreso[i] > 0) linea(largoParcial(t.puntos, seg.progreso[i]), tinta, 5); });
    linea(rastro, color('--primario-2'), 1.5);
  } else if (previa) {
    const s = previa.sim, pts = [];
    for (let i = 0; i <= simIdx; i++) pts.push(s.abajo[i] ? [s.px[i], s.py[i]] : null);
    linea(pts, tinta, 5);
  }

  // el carro
  const pose = seg?.pose || simPose;
  const dPluma = fig?.d_pluma || 0, lPluma = fig?.l_pluma || 0;
  const abajo = seg ? Boolean(seg.punta) : (previa ? Boolean(previa.sim.abajo[simIdx]) : false);
  if (pose) {
    const [px, py] = P(pose), th = -pose[2];
    ctx.save(); ctx.translate(px, py); ctx.rotate(th);
    ctx.fillStyle = color('--primario'); ctx.strokeStyle = '#fff'; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(14, 0); ctx.lineTo(-9, 9); ctx.lineTo(-5, 0); ctx.lineTo(-9, -9); ctx.closePath(); ctx.fill(); ctx.stroke();
    ctx.restore();
    // punta del plumón, d cm por delante del eje
    const c = Math.cos(pose[2]), s = Math.sin(pose[2]);
    const [qx, qy] = P([pose[0] + dPluma * c - lPluma * s, pose[1] + dPluma * s + lPluma * c]);
    if (dPluma || lPluma) { ctx.strokeStyle = color('--texto-suave'); ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(qx, qy); ctx.stroke(); }
    ctx.beginPath(); ctx.arc(qx, qy, 4.5, 0, 7);
    if (abajo) { ctx.fillStyle = tinta; ctx.fill(); } else { ctx.strokeStyle = tinta; ctx.lineWidth = 1.5; ctx.stroke(); }
    $('pose').textContent = `x ${pose[0].toFixed(1)} cm   y ${pose[1].toFixed(1)} cm   θ ${(pose[2] * 180 / Math.PI).toFixed(0)}°   plumón ${abajo ? 'abajo' : 'arriba'}`;
  } else $('pose').textContent = '';

  // escala
  const [ex] = P([cx, 0]), [ex10] = P([cx + 10, 0]);
  ctx.fillStyle = color('--texto-suave'); ctx.font = '12px "Atkinson Hyperlegible", sans-serif';
  ctx.fillText('10 cm', W - 18 - (ex10 - ex) / 2 - 16, 26);
  ctx.fillRect(W - 18 - (ex10 - ex), 32, ex10 - ex, 2);

  if (previa && simIdx === previa.sim.t.length - 1) { previa = null; pintarEstado(); }
}

// ---- Gráfica de motores ----------------------------------------------------------------------------
const grafica = $('grafica'), gctx = grafica.getContext('2d');
function dibujarMotores(ahora) {
  if (!estado.conectado) return;
  const rect = grafica.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
  if (!rect.width) return;
  grafica.width = rect.width * dpr; grafica.height = rect.height * dpr;
  gctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const W = rect.width, H = rect.height, izq = 28, abajo = 18;
  gctx.clearRect(0, 0, W, H);

  let t, refL, refR, vL, vR, cursor = null;
  if (previa) {
    const s = previa.sim;
    t = s.t; refL = s.refL; refR = s.refR; vL = vR = null;
    cursor = (ahora - previa.inicio) / 1000 * 4;
  } else {
    t = motores.map((m) => m[0] / 1000); refL = motores.map((m) => m[1]); refR = motores.map((m) => m[2]);
    vL = motores.map((m) => m[3]); vR = motores.map((m) => m[4]);
  }
  const vmax = 7;
  const t1 = t.length ? t[t.length - 1] : 20, t0 = previa ? 0 : t1 - 20;
  const X = (v) => izq + (v - t0) / Math.max(t1 - t0, 1e-6) * (W - izq - 6);
  const Y = (v) => (H - abajo) / 2 - v / vmax * ((H - abajo) / 2 - 6);

  gctx.strokeStyle = 'rgba(255,255,255,.08)'; gctx.lineWidth = 1;
  gctx.beginPath(); gctx.moveTo(izq, Y(0)); gctx.lineTo(W, Y(0)); gctx.stroke();
  gctx.fillStyle = color('--texto-suave'); gctx.font = '11px "Atkinson Hyperlegible", sans-serif';
  gctx.fillText('+5', 2, Y(5) + 4); gctx.fillText('0', 10, Y(0) + 4); gctx.fillText('−5', 2, Y(-5) + 4);
  gctx.fillText('cm/s', izq + 4, 12);
  gctx.fillText(previa ? 'segundos de la figura' : 'últimos 20 s', W - 110, H - 3);

  const serie = (vals, c, rayas) => {
    if (!vals || vals.length < 2) return;
    gctx.strokeStyle = c; gctx.lineWidth = 1.6; gctx.setLineDash(rayas);
    gctx.beginPath(); vals.forEach((v, i) => { if (t[i] < t0) return; const x = X(t[i]), y = Y(v); i && t[i - 1] >= t0 ? gctx.lineTo(x, y) : gctx.moveTo(x, y); });
    gctx.stroke(); gctx.setLineDash([]);
  };
  serie(refL, color('--acento'), [4, 4]); serie(refR, color('--g1'), [4, 4]);
  serie(vL, color('--acento'), []); serie(vR, color('--g1'), []);
  if (cursor !== null) { gctx.strokeStyle = color('--texto'); gctx.globalAlpha = .5; gctx.beginPath(); gctx.moveTo(X(cursor), 4); gctx.lineTo(X(cursor), H - abajo); gctx.stroke(); gctx.globalAlpha = 1; }
}

function cuadro(ahora) {
  if (sucio || previa) { dibujar(ahora); dibujarMotores(ahora); sucio = false; }
  requestAnimationFrame(cuadro);
}

armarPanel();
cargarPuertos();
abrirSocket();
requestAnimationFrame(cuadro);
