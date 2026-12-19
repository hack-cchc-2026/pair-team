// 6. Cierre del día: lo que reportaron los capataces, el avance declarado, las causas y las diferencias con la foto.
import { html, icono, lista, obj, iniciales, capital, etiquetaEstado } from '../nucleo.js';

const FOTO = { verificada: ['ok', 'Imagen: verificada'], con_diferencia: ['falla', 'Imagen: con diferencia'], no_verificable: ['sin_dato', 'Imagen: no verificable'] };

// Tareas de hoy de un capataz que todavía no tienen dato (ni avance declarado ni cumplida).
// Una tarea bloqueada desde la mañana no partió: no hay avance que pedir (el capataz recibió reserva o bolsa).
const faltantes = (x) => lista(x.tareas).filter((t) => (t.declarada === null || t.declarada === undefined) && t.estado !== 'cumplida' && t.estado !== 'bloqueada').map((t) => t.tarea);
// Capataz cuyas tareas de hoy estaban todas bloqueadas y no reportó: no se le pide cierre.
const nadaQueCerrar = (x) => !x.reporto && lista(x.tareas).length > 0 && lista(x.tareas).every((t) => t.estado === 'bloqueada');

export default {
  id: 'cierre', titulo: 'Cierre del día', icono: 'cierre',
  bajada: 'Pilar 1: al cierre cada capataz cuenta qué hizo hoy. Es el dato de entrada del chequeo «tarea previa» de mañana.',
  cuenta(v) {
    const caps = lista(obj(v?.cierre).capataces).filter((x) => !nadaQueCerrar(x));
    const sin = caps.filter((c) => !c.reporto || faltantes(c).length).length;
    return caps.length ? { n: `${caps.length - sin}/${caps.length}`, tono: sin && v?.hora >= '17:00' ? 'warn' : '' } : null;
  },
  render(v) {
    const c = obj(v.cierre);
    const caps = lista(c.capataces);
    const reps = lista(c.reportes);
    const vers = lista(c.verificaciones);
    const horaImagen = (vers.find((x) => x.hora_imagen) || {}).hora_imagen;
    // El PPC del día sale del mismo cálculo que la pantalla Semana (registro de compromisos); si no está, del propio.
    const delMotor = lista(obj(obj(v.motor && v.motor.semana).ppc).por_dia).find((d) => d.fecha === v.hoy);
    const hoy = delMotor
      ? { ppc: delMotor.ppc, cumplidas: delMotor.cumplidas, planificadas: delMotor.comprometidas - (delMotor.por_cerrar || 0), cerrado: delMotor.ppc !== null && delMotor.ppc !== undefined, por_cerrar: delMotor.por_cerrar }
      : lista(obj(v.semana).dias).find((d) => d.fecha === v.hoy) || {};
    // Tareas declaradas que la foto contradice: se muestran corregidas en todas partes (nunca «100 %» a secas).
    const corregidas = {};
    for (const x of vers) if (x.estado === 'con_diferencia') corregidas[x.tarea] = x.replica || 'la imagen muestra otra cosa';
    // Si el registro del motor todavía cuenta como cumplida una tarea corregida, se dice (la vista no recalcula el PPC).
    const compHoy = lista(obj(v.motor && v.motor.semana).compromisos).filter((k) => k.fecha === v.hoy);
    const descuadre = compHoy.filter((k) => k.estado === 'cumplida' && corregidas[k.tarea_id] && !/ya está/i.test(corregidas[k.tarea_id])).map((k) => k.tarea_id);
    const incompletos = caps.filter((x) => x.reporto && faltantes(x).length);
    const aCerrar = caps.filter((x) => !nadaQueCerrar(x));
    const declaradas = caps.reduce((s, x) => s + lista(x.tareas).filter((t) => t.declarada !== null && t.declarada !== undefined).length, 0);
    const bloqueadasHoy = caps.reduce((s, x) => s + lista(x.tareas).filter((t) => t.estado === 'bloqueada' && (t.declarada === null || t.declarada === undefined)).length, 0);
    const tareasHoy = caps.reduce((s, x) => s + lista(x.tareas).length, 0) - bloqueadasHoy;
    return html`
      <div class="cifras">
        <div class="cifra agente"><span class="marca-color"></span><div class="k">${icono('persona')} Capataces con cierre completo</div><div class="v">${aCerrar.filter((x) => x.reporto && !faltantes(x).length).length}<small>de ${aCerrar.length}</small></div><div class="d">${aCerrar.length < caps.length ? `${caps.length - aCerrar.length} sin tareas que cerrar (bloqueadas desde la mañana) · ` : ''}${incompletos.length ? `${incompletos.length} reportó solo una parte (${incompletos.map((x) => faltantes(x).join(', ')).join('; ')} sin dato) · ` : ''}${v.hora < '17:00' ? 'el cierre se pide a las 17:00' : 'recordatorio a las 17:45'}</div></div>
        <div class="cifra"><span class="marca-color"></span><div class="k">${icono('cierre')} Tareas con avance declarado</div><div class="v">${declaradas}<small>de ${tareasHoy}</small></div><div class="d">leídas de vuelta para confirmar${bloqueadasHoy ? (bloqueadasHoy === 1 ? ' · 1 bloqueada no partió' : ` · ${bloqueadasHoy} bloqueadas no partieron`) : ''}</div></div>
        <div class="cifra ${hoy.ppc >= 80 ? 'ok' : hoy.ppc >= 50 ? 'warn' : hoy.ppc !== null && hoy.ppc !== undefined ? 'bad' : ''}"><span class="marca-color"></span><div class="k">${icono('semana')} PPC de hoy</div><div class="v">${hoy.ppc ?? '—'}${hoy.ppc !== null && hoy.ppc !== undefined ? html`<small>%</small>` : ''}</div><div class="d">${hoy.cerrado ? `${hoy.cumplidas} de ${hoy.planificadas} tareas cerradas${hoy.por_cerrar ? ` · ${hoy.por_cerrar} por confirmar` : ''}` : 'se calcula al cierre (17:00)'}${descuadre.length ? html`<div class="xs" style="color:var(--warn);margin-top:.2rem">El registro todavía cuenta ${descuadre.join(', ')} como cumplida; el capataz la corrigió después del cierre.</div>` : ''}</div></div>
        <div class="cifra ${vers.some((x) => x.estado === 'con_diferencia') ? 'bad' : ''}"><span class="marca-color"></span><div class="k">${icono('ojo')} Contrastes con la imagen</div><div class="v">${vers.length}</div><div class="d">${vers.filter((x) => x.estado === 'con_diferencia').length} con diferencia</div></div>
      </div>
      <div class="aviso">${icono('info')}<div>El capataz reporta en un minuto, con un mensaje o con botones. El agente se lo <b>lee de vuelta</b> para que lo confirme o lo corrija; queda como <b>declarado</b>, con hora. Si una tarea declarada tiene otra que depende de ella mañana, se contrasta con la imagen del recinto${horaImagen ? ` de las ${horaImagen}` : ''} y, ante una diferencia, primero se le pregunta al capataz. Nunca se le acusa.</div></div>
      <section><div class="fila" style="margin-bottom:.6rem"><h3 style="font-size:1.05rem">Capataces con tareas hoy</h3><span class="sub">${capital(v.fecha_larga || '')}</span></div>
        <div class="capataces">${caps.map((x) => html`<div class="card capataz">
          <div class="cab"><span class="avatar">${iniciales(x.rol)}</span><div style="flex:1;min-width:0"><b>${x.rol}</b><div class="xs muted">${lista(x.tareas).length} tarea${lista(x.tareas).length === 1 ? '' : 's'} hoy</div></div>
            ${x.reporto && faltantes(x).length ? html`<span class="pill en_riesgo" title="Falta: ${faltantes(x).join(', ')}"><span class="dot"></span>Reportó ${x.hora} · falta ${faltantes(x).length}</span>` : x.reporto ? html`<span class="pill ok"><span class="dot"></span>${x.por_botones ? `Cerró con botones ${x.hora || ''}` : `Reportó ${x.hora}`}</span>` : x.por_confirmar ? html`<span class="pill espera" title="Se le leyó de vuelta lo que escribió; no cuenta hasta que toque «Sí, correcto»"><span class="dot"></span>Por confirmar ${x.hora_por_confirmar || ''}</span>` : nadaQueCerrar(x) ? html`<span class="pill gris" title="Su tarea de hoy estaba bloqueada desde la mañana: no hay avance que pedir"><span class="dot"></span>Bloqueada: nada que cerrar</span>` : html`<span class="pill ${v.hora >= '17:00' ? 'en_riesgo' : 'gris'}"><span class="dot"></span>${v.hora >= '17:00' ? 'Sin cierre' : 'Pendiente'}</span>`}</div>
          ${x.por_confirmar && !x.reporto ? html`<div class="espera-linea xs">Esperando «Sí, correcto»: se le leyó de vuelta y todavía no cuenta.</div>` : ''}
          ${lista(x.tareas).map((t) => {
            const pct = t.declarada ?? (t.estado === 'cumplida' ? 100 : 0);
            const f = FOTO[t.foto];
            const corregida = t.foto === 'con_diferencia';
            return html`<div class="tarea-dia"><span>${capital(t.descripcion)} <span class="mono xs muted">${t.tarea}</span>${t.por_confirmar ? html` <span class="xs" style="color:var(--warn);white-space:nowrap">· por confirmar</span>` : ''}${f ? html` <span class="ficha ${f[0]}">${icono(f[0])}${f[1]}</span>` : ''}</span>
              <span class="r num strong" style="text-align:right">${t.por_confirmar ? html`<span class="muted" style="font-weight:500" title="Leído de vuelta; no cuenta hasta el «Sí, correcto»">${t.pct_por_confirmar ?? '—'} %</span>` : t.declarada !== null && t.declarada !== undefined ? (corregida ? html`<span class="muted" style="text-decoration:line-through;font-weight:500">${pct} %</span>` : pct + ' %') : t.estado === 'cumplida' ? '100 %' : t.estado === 'bloqueada' ? html`<span class="muted xs" style="font-weight:500">bloqueada</span>` : '—'}</span>
              <div class="barra-h ${corregida ? 'warn' : pct >= 100 ? 'ok' : pct > 0 ? 'warn' : ''}"><span style="width:${Math.min(pct, 100)}%;${corregida ? 'opacity:.45' : ''}"></span></div>
              ${corregida ? html`<div class="xs" style="grid-column:1/-1;color:var(--warn)">Declarado ${pct} % · ${t.replica ? html`corregido por el capataz: «${t.replica}»` : 'la imagen muestra otra cosa: se le preguntó al capataz'}. No cuenta como terminada.</div>` : ''}</div>`;
          })}
        </div>`)}</div></section>
      <div class="dos mitad">
        <section class="card"><div class="card-h"><h3>Reportes de hoy</h3><span class="sub">lo que dijo cada capataz</span></div>
          <div class="card-b" style="display:grid;gap:.8rem">${reps.length ? reps.map((r) => html`<div>
            <div class="fila" style="gap:.5rem"><span class="avatar" style="width:1.8rem;height:1.8rem;font-size:.7rem">${iniciales(r.de)}</span><b class="small">${r.de}</b><span class="num muted small">${r.hora}</span>
              ${r.leido_de_vuelta ? html`<span class="tag agente">Leído de vuelta</span>` : ''}${r.por_confirmar ? html`<span class="tag plazo">Por confirmar (esperando «Sí, correcto»)</span>` : r.confirmacion === 'si' ? html`<span class="tag">Confirmado por el capataz</span>` : r.confirmacion === 'sin_confirmar' ? html`<span class="tag">Declarado sin confirmar</span>` : ''}</div>
            ${r.texto ? html`<div class="cita" style="margin:.35rem 0 .35rem 2.3rem">«${r.texto}»</div>` : html`<div class="xs muted" style="margin:.35rem 0 .35rem 2.3rem">Contestó con botones, sin texto.</div>`}
            ${r.por_confirmar && !lista(r.items).length ? html`<div class="xs muted" style="margin-left:2.3rem">Todavía no se registra: entra al cierre y al PPC cuando el capataz toca «Sí, correcto». Si no contesta, la revisión de las 18:00 lo toma como declarado sin confirmar.</div>` : ''}
            <div style="margin-left:2.3rem" class="fichas">${lista(r.items).map((i) => corregidas[i.tarea]
              ? html`<span class="ficha falla" title="Declarado ${i.pct} %; corregido: «${corregidas[i.tarea]}»">${i.tarea} · declarado ${i.pct} % · corregido: «${corregidas[i.tarea]}»</span>`
              : html`<span class="ficha ${r.por_confirmar ? 'espera' : i.causa ? 'falla' : i.pct >= 100 ? 'ok' : 'espera'}">${i.tarea} · ${i.causa ? 'no partió: ' + i.causa.toLowerCase() : i.pct + ' %'}${r.por_confirmar ? ' · por confirmar' : ''}</span>`)}</div>
          </div>`) : html`<div class="vacio">${caps.some((x) => x.por_botones) ? 'Sin reportes escritos hoy: los capataces cerraron con botones (arriba, por capataz).' : 'Sin reportes todavía hoy.'}</div>`}</div></section>
        <section class="card"><div class="card-h"><h3>Diferencias con la imagen del recinto</h3><span class="sub">solo cuando importa</span></div>
          <div class="card-b" style="display:grid;gap:.6rem">${vers.length ? vers.map((x) => {
            const f = FOTO[x.estado] || ['sin_dato', x.estado];
            return html`<div class="variable ${f[0] === 'falla' ? 'falla' : ''}" style="grid-template-columns:8rem 1fr"><div class="nom"><b>${x.tarea}</b><span class="ficha ${f[0]}">${icono(f[0])}${f[1].replace('Imagen: ', '')}</span></div>
              <div><div class="val">${capital(x.descripcion)}</div><div class="src"><span>${x.hora_imagen ? `Imagen de las ${x.hora_imagen} · revisada a las ${x.hora}` : `Revisada a las ${x.hora}`}</span>${x.fuente ? html`<span>resultado ${x.fuente === 'prueba' || x.fuente === 'guardado' ? 'fijo de imagen ficticia' : x.fuente}</span>` : ''}</div>
              ${x.replica ? html`<div class="resp">Réplica del capataz${x.replica_hora ? ' a las ' + x.replica_hora : ''}: «${x.replica}»</div>` : x.estado === 'con_diferencia' ? html`<div class="resp">Esperando la réplica del capataz (30 minutos).</div>` : ''}</div></div>`;
          }) : html`<div class="vacio">Sin contrastes hoy. Se hacen a las 18:00 sobre lo declarado al 100 % que tiene una sucesora mañana.</div>`}</div></section>
      </div>`;
  },
};
