'use strict';
// Home dashboard: server load chart built from /api/load samples.
(() => {
  const chart = document.getElementById('loadChart');
  if (!chart) return;
  const CPU = '#09634e', RAM = '#d28a1f';
  const view = { samples: [], interval: 5, layout: null };
  let inFlight = false;

  const pad = value => String(value).padStart(2, '0');
  const moscowTime = seconds => {
    const date = new Date((seconds + 3 * 3600) * 1000);
    return pad(date.getUTCHours()) + ':' + pad(date.getUTCMinutes());
  };
  const percent = value => value == null ? '—' : Math.round(value) + '%';
  const exact = value => value == null ? '—' : value.toFixed(1).replace('.', ',') + '%';

  function updateSummary() {
    const last = view.samples[view.samples.length - 1];
    document.getElementById('loadCpu').textContent = last ? percent(last.cpu) : '—';
    document.getElementById('loadRam').textContent = last ? percent(last.ram) : '—';
  }

  function tickLabels(first, last, left, plotW, top, plotH) {
    const y = top + plotH + 18;
    if (first.t === last.t) {
      return `<text class="load-axis-label" x="${left + plotW / 2}" y="${y}" text-anchor="middle">${moscowTime(first.t)}</text>`;
    }
    const middle = Math.round((first.t + last.t) / 2);
    return `<text class="load-axis-label" x="${left}" y="${y}" text-anchor="start">${moscowTime(first.t)}</text>
      <text class="load-axis-label" x="${left + plotW / 2}" y="${y}" text-anchor="middle">${moscowTime(middle)}</text>
      <text class="load-axis-label" x="${left + plotW}" y="${y}" text-anchor="end">${moscowTime(last.t)}</text>`;
  }

  function drawLoad() {
    const samples = view.samples;
    updateSummary();
    if (!samples.length) {
      view.layout = null;
      chart.innerHTML = `<div class="load-empty">${icon('chart')}<span>Собираем данные… Первые показатели появятся через несколько секунд после запуска панели.</span></div>`;
      document.getElementById('loadNote').textContent = 'Данные о нагрузке ещё не собраны.';
      return;
    }
    const width = Math.round(chart.clientWidth);
    if (!width) return;
    const compact = width < 520;
    const height = compact ? 200 : 250;
    const left = compact ? 34 : 42, right = compact ? 10 : 16, top = 14, bottom = 28;
    const plotW = Math.max(1, width - left - right), plotH = height - top - bottom;
    const first = samples[0], last = samples[samples.length - 1];
    const span = Math.max(1, last.t - first.t);
    const x = index => samples.length === 1
      ? left + plotW / 2
      : left + plotW * (samples[index].t - first.t) / span;
    const y = value => top + plotH * (1 - Math.max(0, Math.min(100, value)) / 100);
    const base = top + plotH;

    const grid = [0, 25, 50, 75, 100].map(value =>
      `<line x1="${left}" x2="${left + plotW}" y1="${y(value)}" y2="${y(value)}" stroke="#dfe6e2" stroke-width="1"/>
       <text class="load-axis-label" x="${left - 6}" y="${y(value) + 4}" text-anchor="end">${value}%</text>`
    ).join('');
    const cpuPath = samples.map((sample, index) =>
      `${index ? 'L' : 'M'}${x(index).toFixed(1)} ${y(sample.cpu).toFixed(1)}`).join(' ');
    const areaPath = samples.length > 1
      ? `${cpuPath} L${x(samples.length - 1).toFixed(1)} ${base} L${x(0).toFixed(1)} ${base} Z`
      : '';
    let ramPath = '', ramOpen = false;
    samples.forEach((sample, index) => {
      if (sample.ram == null) { ramOpen = false; return; }
      ramPath += `${ramOpen ? 'L' : 'M'}${x(index).toFixed(1)} ${y(sample.ram).toFixed(1)} `;
      ramOpen = true;
    });
    const soloDot = samples.length === 1
      ? `<circle cx="${x(0).toFixed(1)}" cy="${y(samples[0].cpu).toFixed(1)}" r="4" fill="${CPU}"/>`
      : '';
    const ramLine = ramPath
      ? `<path d="${ramPath.trim()}" fill="none" stroke="${RAM}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>`
      : '';

    chart.innerHTML = `<svg class="load-svg" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-label="График нагрузки на сервер: процессор и память">
      <defs>
        <linearGradient id="loadFill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${CPU}" stop-opacity=".24"/>
          <stop offset="100%" stop-color="${CPU}" stop-opacity=".02"/>
        </linearGradient>
      </defs>
      ${grid}
      ${areaPath ? `<path d="${areaPath}" fill="url(#loadFill)"/>` : ''}
      <path d="${cpuPath}" fill="none" stroke="${CPU}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>
      ${ramLine}
      ${soloDot}
      ${tickLabels(first, last, left, plotW, top, plotH)}
      <line class="load-hover-line" y1="${top}" y2="${base}" hidden/>
      <circle class="load-dot cpu" r="4.5" hidden/>
      <circle class="load-dot ram" r="4.5" hidden/>
    </svg>
    <div class="load-tip" hidden></div>`;

    view.layout = {
      samples, width, left, plotW, span, x, y, first,
      svg: chart.querySelector('svg')
    };
    const minutes = Math.max(0, Math.round((last.t - first.t) / 60));
    const period = minutes >= 60 ? 'За последний час' : minutes <= 1 ? 'За последнюю минуту' : `За последние ${minutes} мин`;
    const peak = Math.max(...samples.map(sample => sample.cpu));
    const average = samples.reduce((sum, sample) => sum + sample.cpu, 0) / samples.length;
    document.getElementById('loadNote').textContent = samples.length === 1
      ? `Первая точка получена в ${moscowTime(last.t)} МСК. Следующая появится через ${view.interval} с.`
      : `${period} · пик процессора ${percent(peak)} · в среднем ${percent(average)} · точек: ${number(samples.length)}`;
  }

  function nearestIndex(clientX) {
    const layout = view.layout;
    const rect = layout.svg.getBoundingClientRect();
    const px = (clientX - rect.left) * (layout.width / (rect.width || layout.width));
    const ratio = Math.min(1, Math.max(0, (px - layout.left) / layout.plotW));
    const target = layout.first.t + ratio * layout.span;
    let best = 0, distance = Infinity;
    layout.samples.forEach((sample, index) => {
      const diff = Math.abs(sample.t - target);
      if (diff < distance) { distance = diff; best = index; }
    });
    return best;
  }

  function clearHover() {
    const svg = view.layout?.svg;
    if (svg) svg.querySelectorAll('.load-hover-line, .load-dot').forEach(node => node.setAttribute('hidden', ''));
    const tip = chart.querySelector('.load-tip');
    if (tip) tip.hidden = true;
  }

  chart.addEventListener('pointermove', event => {
    const layout = view.layout;
    if (!layout) return;
    const sample = layout.samples[nearestIndex(event.clientX)];
    if (!sample) return;
    const svg = layout.svg;
    const sx = layout.x(layout.samples.indexOf(sample));
    const line = svg.querySelector('.load-hover-line');
    line.setAttribute('x1', sx); line.setAttribute('x2', sx); line.removeAttribute('hidden');
    const cpuDot = svg.querySelector('.load-dot.cpu');
    cpuDot.setAttribute('cx', sx); cpuDot.setAttribute('cy', layout.y(sample.cpu)); cpuDot.removeAttribute('hidden');
    const ramDot = svg.querySelector('.load-dot.ram');
    if (sample.ram == null) ramDot.setAttribute('hidden', '');
    else {
      ramDot.setAttribute('cx', sx); ramDot.setAttribute('cy', layout.y(sample.ram)); ramDot.removeAttribute('hidden');
    }
    const tip = chart.querySelector('.load-tip');
    tip.innerHTML = `<b>${moscowTime(sample.t)} МСК</b>
      <span><i style="background:${CPU}"></i>Процессор: ${exact(sample.cpu)}</span>
      ${sample.ram == null ? '' : `<span><i style="background:${RAM}"></i>Память: ${exact(sample.ram)}</span>`}`;
    tip.hidden = false;
    const box = chart.getBoundingClientRect();
    const tipWidth = tip.offsetWidth || 150;
    const pointer = event.clientX - box.left;
    const position = pointer + 14 + tipWidth > box.width ? pointer - tipWidth - 14 : pointer + 14;
    tip.style.left = Math.max(4, Math.min(box.width - tipWidth - 4, position)) + 'px';
  });
  chart.addEventListener('pointerleave', clearHover);

  async function fetchLoad(silent) {
    if (inFlight) return;
    inFlight = true;
    try {
      const response = await fetch('/api/load', {cache: 'no-store'});
      if (response.status === 401) { location.replace('/'); return; }
      if (!response.ok) throw Error('Не удалось получить данные о нагрузке');
      const data = await response.json();
      view.samples = Array.isArray(data.samples) ? data.samples : [];
      view.interval = data.interval || 5;
      drawLoad();
    } catch (error) {
      if (!silent) notify(error.message || 'Не удалось получить данные о нагрузке');
    } finally {
      inFlight = false;
    }
  }

  window.refreshHomeLoad = () => fetchLoad(false);

  window.setInterval(() => {
    const home = document.getElementById('home');
    if (document.hidden || !home || home.hidden) return;
    fetchLoad(true);
  }, 5000);

  if (typeof ResizeObserver === 'function') {
    new ResizeObserver(() => {
      const home = document.getElementById('home');
      if (home && !home.hidden) drawLoad();
    }).observe(chart);
  }

  document.addEventListener('DOMContentLoaded', () => {
    drawLoad();
    const home = document.getElementById('home');
    if (home && !home.hidden) fetchLoad(false);
  });
})();
