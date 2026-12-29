/* Pantalla de la paret del taller: pinta /api/tauler i el torna a demanar cada minut.
   Les hores venen segellades per l'inici: la barra de les 17 h és de 17:00 a 18:00. */
(function () {
  'use strict';

  var REFRESH_MS = 60000;
  var data = window.TAULER;
  var lastOk = Date.now();
  var failing = false;

  var $ = function (id) { return document.getElementById(id); };
  var css = function (n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); };
  var ca = function (v, d) { return v.toFixed(d).replace('.', ','); };
  var LEVEL = { cheap: '--cheap', mid: '--mid', dear: '--dear' };

  function svgEl(tag, attrs, text) {
    var n = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (text != null) n.textContent = text;
    return n;
  }

  /* «17,6 kW»: la xifra i la unitat en petit; «—» si no se sap. */
  function figure(el, value, unit, decimals) {
    el.textContent = '';
    if (value == null) { el.textContent = '—'; el.classList.add('none'); return; }
    el.classList.remove('none');
    el.append(ca(value, decimals));
    var s = document.createElement('small');
    s.textContent = unit;
    el.append(s);
  }

  function drawDay() {
    var svg = $('day');
    svg.textContent = '';
    var W = svg.clientWidth || 1140, H = svg.clientHeight || 400;
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    var hours = data.hours, t = data.today;
    var L = 4, R = W - 4, T = 44, B = H - 44, bw = (R - L) / hours.length;
    var x = function (h) { return L + (h - hours[0]) * bw; };

    var prices = t.price.filter(function (p) { return p != null; });
    var pMax = Math.max(0.45, Math.max.apply(null, prices.concat([0])) * 1.08);
    var suns = t.sun_real.concat(t.sun_forecast).map(function (p) { return p[1]; });
    if (data.now.sun_kw != null) suns.push(data.now.sun_kw);
    var sMax = Math.max(25, Math.max.apply(null, suns.concat([0])) * 1.1);
    var yp = function (p) { return B - (p / pMax) * (B - T); };
    var ys = function (k) { return B - (k / sMax) * (B - T); };

    if (t.dear_from != null) {
      svg.append(svgEl('rect', { x: x(t.dear_from), y: T - 34, width: R - x(t.dear_from), height: B - T + 34, fill: css('--dear'), opacity: 0.10 }));
      svg.append(svgEl('text', { x: x(t.dear_from) + 12, y: T - 10, 'font-size': 22, style: 'fill:' + css('--dear') + ';font-weight:600' }, 'Car i sense sol'));
    }

    hours.forEach(function (h, i) {
      var p = t.price[i], past = h + 1 <= data.now_hour;
      if (p != null) {
        svg.append(svgEl('rect', { x: x(h) + 5, y: yp(p), width: bw - 10, height: B - yp(p), rx: 5, fill: css(LEVEL[t.level[i]]), opacity: past ? 0.45 : 1 }));
        svg.append(svgEl('text', { x: x(h) + bw / 2, y: B - 12, 'text-anchor': 'middle', 'font-size': 27, 'class': 'num in' }, ca(p, 2)));
      }
      svg.append(svgEl('text', { x: x(h) + bw / 2, y: B + 32, 'text-anchor': 'middle', 'font-size': 25 }, h + ' h'));
    });
    svg.append(svgEl('line', { x1: L, x2: R, y1: B, y2: B, stroke: css('--line'), 'stroke-width': 2 }));
    if (!prices.length) {
      svg.append(svgEl('text', { x: W / 2, y: H / 2, 'text-anchor': 'middle', 'font-size': 30 }, "Encara no hi ha els preus d'avui"));
    }

    // Sol: el mesurat (línia plena) fins ara i la previsió (puntejada) per a la resta.
    var inDay = data.now_hour >= hours[0] && data.now_hour <= hours[hours.length - 1] + 1;
    var real = t.sun_real.slice(), fcst = t.sun_forecast.slice();
    if (inDay && data.now.sun_kw != null) {
      real.push([data.now_hour, data.now.sun_kw]);
      fcst.unshift([data.now_hour, data.now.sun_kw]);
    }
    var pts = function (a) { return a.map(function (p) { return x(p[0]).toFixed(1) + ',' + ys(p[1]).toFixed(1); }).join(' '); };
    var all = real.concat(fcst.slice(inDay ? 1 : 0));
    if (all.length > 1) {
      svg.append(svgEl('polygon', { points: x(all[0][0]) + ',' + B + ' ' + pts(all) + ' ' + x(all[all.length - 1][0]) + ',' + B, fill: css('--sun'), opacity: 0.13 }));
    }
    if (real.length > 1) svg.append(svgEl('polyline', { points: pts(real), fill: 'none', stroke: css('--sun'), 'stroke-width': 6, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
    if (fcst.length > 1) svg.append(svgEl('polyline', { points: pts(fcst), fill: 'none', stroke: css('--sun'), 'stroke-width': 5, 'stroke-dasharray': '4 12', 'stroke-linecap': 'round' }));

    if (inDay) {
      var nx = x(data.now_hour);
      svg.append(svgEl('line', { x1: nx, x2: nx, y1: T - 34, y2: B, stroke: css('--ink'), 'stroke-width': 3 }));
      // «ARA» a l'esquerra de la línia, o a la dreta si no hi cap.
      var left = nx - L > 70;
      svg.append(svgEl('text', { x: left ? nx - 12 : nx + 12, y: T - 10, 'text-anchor': left ? 'end' : 'start', 'font-size': 22, style: 'fill:' + css('--ink') + ';font-weight:600' }, 'ARA'));
      if (data.now.sun_kw != null && data.now.sun_kw >= 0.5) {
        var ny = ys(data.now.sun_kw);
        svg.append(svgEl('circle', { cx: nx, cy: ny, r: 10, fill: css('--sun'), stroke: css('--bg'), 'stroke-width': 4 }));
        svg.append(svgEl('text', { x: nx + 18, y: ny - 12, 'font-size': 24, style: 'fill:' + css('--sun') + ';font-weight:600' }, ca(data.now.sun_kw, 1) + ' kW'));
      }
    }
  }

  function drawTomorrow() {
    var svg = $('tom'), tm = data.tomorrow;
    svg.textContent = '';
    var W = svg.clientWidth || 540, H = svg.clientHeight || 112;
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    var T = 26, B = H - 30, bw = W / tm.sun_hours.length;
    var top = Math.max(22, Math.max.apply(null, tm.sun_kw) * 1.05);
    tm.sun_hours.forEach(function (h, i) {
      var k = tm.sun_kw[i];
      var strong = tm.strong_from != null && h >= tm.strong_from && h < tm.strong_to;
      var y = B - (k / top) * (B - T);
      svg.append(svgEl('rect', { x: i * bw + 4, y: Math.min(y, B - 3), width: bw - 8, height: Math.max(B - y, 3), rx: 4, fill: css('--sun'), opacity: strong ? 1 : 0.35 }));
      if (strong) svg.append(svgEl('text', { x: i * bw + bw / 2, y: y - 7, 'text-anchor': 'middle', 'font-size': 21, 'class': 'num' }, Math.round(k)));
      svg.append(svgEl('text', { x: i * bw + bw / 2, y: B + 25, 'text-anchor': 'middle', 'font-size': 21 }, h));
    });
  }

  function renderText() {
    var n = data.now, t = data.today, tm = data.tomorrow;
    $('date').textContent = data.date_label;

    figure($('now-sun'), n.sun_kw, 'kW', 1);
    figure($('now-use'), n.use_kw, 'kW', 1);
    figure($('now-grid'), n.grid_kw == null ? null : Math.abs(n.grid_kw), 'kW', 1);
    var selling = n.grid_kw != null && n.grid_kw < 0;
    $('now-grid-k').textContent = n.grid_kw == null ? 'xarxa' : (selling ? 'sobren' : 'de la xarxa');
    $('now-grid-box').className = 'kpi' + (selling ? ' out' : '');

    figure($('sun-kwh'), t.sun_kwh, 'kWh', 1);
    figure($('sun-share'), t.sun_share_pct, '%', 0);
    figure($('sun-fcst'), t.sun_forecast_kwh, 'kWh', 0);

    $('tom-label').textContent = 'Demà, ' + tm.label;
    $('tom-kwh').textContent = tm.sun_kwh == null ? '' : ca(tm.sun_kwh, 0) + ' kWh de sol';
    $('tom-big').textContent = tm.strong_from == null ? 'Poc sol' : 'Sol fort de ' + tm.strong_from + ' a ' + tm.strong_to + ' h';
    var note = $('tom-note');
    note.textContent = '';
    if (tm.price_published) {
      note.append('Xarxa de ' + ca(tm.price_min, 2) + ' a ' + ca(tm.price_max, 2) + ' €/kWh.');
    } else {
      note.append('El preu de demà surt cap a les 13 h.');
    }

    var box = $('inv');
    box.textContent = '';
    data.inverters.forEach(function (iv) {
      // Apagat de nit és normal; només s'avisa d'un inversor sense connexió o d'una string amb problemes.
      var warn = iv.offline || iv.strings_bad > 0;
      var row = document.createElement('div');
      row.className = 'row' + (warn ? ' warn' : iv.ok ? '' : ' off');
      var dot = document.createElement('i'); dot.className = 'dot';
      var name = document.createElement('div'); name.className = 'name'; name.textContent = iv.name;
      var sub = document.createElement('small');
      var note = (iv.strings_note || 'amb problemes').toLowerCase();
      // «desconnectada» → «desconnectades» quan n'hi ha més d'una
      if (iv.strings_bad > 1 && /a$/.test(note)) note = note.slice(0, -1) + 'es';
      var strings = iv.strings_bad > 0
        ? iv.strings_bad + (iv.strings_bad === 1 ? ' string ' : ' strings ') + note
        : iv.strings_ok + ' strings bé';
      sub.textContent = (iv.text || 'Sense dades') + (iv.strings_total ? ' · ' + strings : '');
      name.append(sub);
      var val = document.createElement('div'); val.className = 'val';
      val.textContent = iv.power_kw == null ? '—' : ca(iv.power_kw, 1) + ' kW';
      row.append(dot, name, val);
      box.append(row);
    });

    $('updated').textContent = 'dades de les ' + data.generated_at.slice(11, 16);
  }

  function renderAlert() {
    var el = $('alert'), msg = '';
    if (failing) {
      var d = new Date(lastOk);
      msg = 'Sense connexió amb el tauler des de les ' + ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2);
    } else if (data.stale) {
      msg = data.age_min == null ? 'Sense lectures del comptador' : 'Lectures de fa ' + Math.round(data.age_min) + ' min';
    }
    el.textContent = msg;
    el.className = 'alert' + (msg ? ' on' : '');
  }

  function render() { renderText(); drawDay(); drawTomorrow(); renderAlert(); }

  function clock() {
    var d = new Date();
    $('clock').textContent = ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2);
  }

  function refresh() {
    fetch('/api/tauler', { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (fresh) {
        // Codi nou al servidor: es recarrega la pàgina sencera.
        if (data.build && fresh.build && fresh.build !== data.build) { location.reload(); return; }
        data = fresh; lastOk = Date.now(); failing = false; render();
      })
      .catch(function () { failing = true; renderAlert(); });
  }

  // Escala l'escenari de 1920×1080 a la finestra.
  function fit() {
    var s = Math.min(innerWidth / 1920, innerHeight / 1080);
    var st = $('stage');
    st.style.transform = 'scale(' + s + ')';
    st.style.marginBottom = (1080 * s - 1080) + 'px';
  }

  addEventListener('resize', fit);
  fit(); clock();
  setInterval(clock, 5000);
  setInterval(refresh, REFRESH_MS);
  // Es dibuixa quan les lletres ja hi són, perquè els gràfics agafin la mida real del requadre.
  (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(render);
})();
