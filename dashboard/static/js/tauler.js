/* Pantalla de la paret del taller: demana /api/tauler en carregar i cada minut, i el pinta.
   Les hores venen segellades per l'inici: la barra de les 17 h és de 17:00 a 18:00.
   Un null vol dir «no se sap» i es pinta com a «—»; mai com a zero. */
(function () {
  'use strict';

  var REFRESH_MS = 60000;
  var FETCH_TIMEOUT_MS = 30000;
  var data = null;        // l'última resposta bona
  var lastOk = null;      // quan va arribar (ms), o null si encara no n'ha arribat cap
  var failing = false;

  var $ = function (id) { return document.getElementById(id); };
  var css = function (n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); };
  var ca = function (v, d) { return v.toFixed(d).replace('.', ','); };
  var hhmm = function (d) { return ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2); };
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
      // El rètol va a l'extrem de la franja on no hi ha la marca «ARA».
      var nowInLeftHalf = data.now_hour < (t.dear_from + hours[hours.length - 1] + 1) / 2;
      svg.append(svgEl('text', { x: nowInLeftHalf ? R - 12 : x(t.dear_from) + 12, y: T - 10, 'text-anchor': nowInLeftHalf ? 'end' : 'start', 'font-size': 22, style: 'fill:' + css('--dear') + ';font-weight:600' }, 'Car i sense sol'));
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
      svg.append(svgEl('text', { x: W / 2, y: H / 2, 'text-anchor': 'middle', 'font-size': 30 }, "Sense els preus d'avui"));
    }

    // Sol: el mesurat (línia plena) fins ara i la previsió (puntejada) per a la resta.
    var inDay = data.now_hour >= hours[0] && data.now_hour <= hours[hours.length - 1] + 1;
    var real = t.sun_real.slice(), fcst = t.sun_forecast.slice();
    var nowPoint = inDay && data.now.sun_kw != null;
    if (nowPoint) {
      real.push([data.now_hour, data.now.sun_kw]);
      if (fcst.length) fcst.unshift([data.now_hour, data.now.sun_kw]);
    }
    var pts = function (a) { return a.map(function (p) { return x(p[0]).toFixed(1) + ',' + ys(p[1]).toFixed(1); }).join(' '); };
    var all = real.concat(fcst.slice(nowPoint ? 1 : 0));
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
    if (!tm.sun_kw) return;   // sense previsió no es dibuixa cap barra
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
    $('now-sun-k').textContent = n.sun_partial ? 'fa el sol (parcial)' : 'fa el sol';
    figure($('now-use'), n.use_kw, 'kW', 1);
    $('now-use-k').textContent = n.use_estimated ? 'gastem (estimat)' : 'gastem';
    figure($('now-grid'), n.grid_kw == null ? null : Math.abs(n.grid_kw), 'kW', 1);
    var selling = n.grid_kw != null && n.grid_kw < 0;
    $('now-grid-k').textContent = n.grid_kw == null ? 'xarxa' : (selling ? 'sobren' : 'de la xarxa');
    $('now-grid-box').className = 'kpi' + (selling ? ' out' : '');

    figure($('sun-kwh'), t.sun_kwh, 'kWh', 1);
    figure($('sun-share'), t.sun_share_pct, '%', 0);
    figure($('sun-fcst'), t.sun_forecast_kwh, 'kWh', 0);

    $('tom-label').textContent = 'Demà, ' + tm.label;
    $('tom-kwh').textContent = tm.sun_kwh == null ? '' : ca(tm.sun_kwh, 0) + ' kWh de sol';
    $('tom-big').textContent = !tm.sun_kw ? 'Sense previsió de sol'
      : tm.strong_from == null ? 'Poc sol'
      : 'Sol fort de ' + tm.strong_from + ' a ' + tm.strong_to + ' h';
    var note = '';
    if (tm.price_published) note = 'Xarxa de ' + ca(tm.price_min, 2) + ' a ' + ca(tm.price_max, 2) + ' €/kWh.';
    else if (!data.db_ok) note = '';
    else if (data.now_hour < 14) note = 'El preu de demà surt cap a les 13 h.';
    else note = 'Encara no hi ha el preu de demà.';
    $('tom-note').textContent = note;

    var box = $('inv');
    box.textContent = '';
    if (!data.inverters.length) {
      var none = document.createElement('div');
      none.className = 'empty';
      none.textContent = 'Sense dades dels inversors';
      box.append(none);
    }
    data.inverters.forEach(function (iv) {
      var row = document.createElement('div');
      row.className = 'row' + (iv.level === 'ok' ? '' : ' ' + iv.level);
      var dot = document.createElement('i'); dot.className = 'dot';
      var name = document.createElement('div'); name.className = 'name'; name.textContent = iv.name;
      var sub = document.createElement('small');
      sub.textContent = (iv.text || 'Sense dades') + (iv.strings_problem ? ' · ' + iv.strings_problem : '');
      name.append(sub);
      var val = document.createElement('div'); val.className = 'val';
      val.textContent = iv.power_kw == null ? '—' : ca(iv.power_kw, 1) + ' kW';
      row.append(dot, name, val);
      box.append(row);
    });

    $('updated').textContent = 'dades de les ' + data.generated_at.slice(11, 16);
  }

  /* Icones de la capçalera, dibuixades amb traç: 48×48. */
  function icon(build) {
    var svg = svgEl('svg', { viewBox: '0 0 48 48', fill: 'none', 'stroke-width': 3.5, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
    build(svg);
    return svg;
  }
  var CLOUD = 'M14 36h20a8 8 0 0 0 1-15.9A11 11 0 0 0 14 22a7 7 0 0 0 0 14z';
  function sun(svg, cx, cy, r) {
    svg.append(svgEl('circle', { cx: cx, cy: cy, r: r, stroke: css('--sun') }));
    for (var i = 0; i < 8; i++) {
      var a = i * Math.PI / 4, c = Math.cos(a), sn = Math.sin(a);
      svg.append(svgEl('line', { x1: cx + c * (r + 4), y1: cy + sn * (r + 4), x2: cx + c * (r + 8), y2: cy + sn * (r + 8), stroke: css('--sun') }));
    }
  }
  function drops(svg, n, color, dash) {
    for (var i = 0; i < n; i++) {
      var x = 17 + i * 7;
      svg.append(svgEl('line', { x1: x, y1: 40, x2: x - (dash ? 0 : 2), y2: dash ? 40.1 : 45, stroke: color }));
    }
  }
  var SKY = {
    sun: function (g) { sun(g, 24, 24, 8); },
    partly: function (g) { sun(g, 17, 15, 5); g.append(svgEl('path', { d: CLOUD, stroke: css('--ink'), fill: css('--bg') })); },
    cloud: function (g) { g.append(svgEl('path', { d: CLOUD, stroke: css('--ink') })); },
    fog: function (g) {
      [16, 24, 32, 40].forEach(function (y) { g.append(svgEl('line', { x1: 8, y1: y, x2: 40, y2: y, stroke: css('--muted') })); });
    },
    rain: function (g) { g.append(svgEl('path', { d: CLOUD, stroke: css('--ink'), transform: 'translate(0 -6)' })); drops(g, 3, css('--ink'), false); },
    snow: function (g) { g.append(svgEl('path', { d: CLOUD, stroke: css('--ink'), transform: 'translate(0 -6)' })); drops(g, 3, css('--ink'), true); },
    storm: function (g) {
      g.append(svgEl('path', { d: CLOUD, stroke: css('--ink'), transform: 'translate(0 -6)' }));
      g.append(svgEl('path', { d: 'M25 32l-5 7h6l-3 7', stroke: css('--sun') }));
    }
  };

  function wxItem(svg, main, small) {
    var it = document.createElement('span');
    it.className = 'it';
    if (svg) it.append(svg);
    it.append(main);
    if (small) { var s = document.createElement('small'); s.textContent = small; it.append(s); }
    return it;
  }

  /* Temps de demà a la capçalera: cel i temperatura, vent (la lletra diu d'on ve),
     humitat i irradiació. Cada dada surt només si hi és. Hi ha poc lloc: sense rètols. */
  function renderWeather() {
    var box = $('wx'), w = data.weather;
    box.textContent = '';
    if (!w) return;
    var tag = document.createElement('span');
    tag.className = 'tag';
    tag.textContent = 'Demà';
    box.append(tag);
    if (w.temp_min != null && w.temp_max != null) {
      box.append(wxItem(SKY[w.sky] ? icon(SKY[w.sky]) : null, Math.round(w.temp_min) + '° / ' + Math.round(w.temp_max) + '°'));
    }
    if (w.wind_kmh != null) {
      // La fletxa assenyala cap on bufa; el text diu d'on ve.
      var arrow = icon(function (g) {
        var grp = svgEl('g', { stroke: css('--ink'), transform: 'rotate(' + ((w.wind_from_deg || 0) + 180) + ' 24 24)' });
        grp.append(svgEl('path', { d: 'M24 40V9M14 19l10-10 10 10' }));
        g.append(grp);
      });
      box.append(wxItem(w.wind_from_deg == null ? null : arrow, Math.round(w.wind_kmh) + ' km/h', w.wind_from || ''));
    }
    if (w.humidity_pct != null) {
      box.append(wxItem(icon(function (g) { g.append(svgEl('path', { d: 'M24 6c7 9 11 15 11 21a11 11 0 0 1-22 0c0-6 4-12 11-21z', stroke: css('--ink') })); }), Math.round(w.humidity_pct) + ' %'));
    }
    if (w.radiation_kwh_m2 != null) {
      box.append(wxItem(icon(function (g) { sun(g, 24, 24, 6); }), ca(w.radiation_kwh_m2, 1), 'kWh/m²'));
    }
  }

  function renderAlert() {
    var el = $('alert'), msg = '';
    if (failing) {
      msg = lastOk == null ? 'Sense connexió amb el tauler' : 'Sense connexió amb el tauler des de les ' + hhmm(new Date(lastOk));
    } else if (data && !data.db_ok) {
      msg = 'La base de dades del tauler no respon';
    } else if (data && data.stale) {
      msg = data.age_min == null ? 'Sense lectures del comptador' : 'Lectures de fa ' + Math.round(data.age_min) + ' min';
    }
    el.textContent = msg;
    el.className = 'alert' + (msg ? ' on' : '');
  }

  /* Pinta el que hi ha. Un error aquí és del codi de la pantalla, no de la
     connexió: es diu com a tal i no es disfressa de «sense connexió». */
  function render() {
    if (data) {
      try {
        renderText(); renderWeather(); drawDay(); drawTomorrow();
      } catch (e) {
        console.error('tauler: error pintant la pantalla', e);
        $('alert').textContent = 'Error de la pantalla: ' + (e && e.message ? e.message : e);
        $('alert').className = 'alert on';
        return;
      }
    }
    renderAlert();
  }

  function clock() {
    $('clock').textContent = hhmm(new Date());
    // Xarxa de seguretat: si fa tres voltes que no arriba res de bo, s'avisa
    // encara que cap crida hagi acabat fallant (servidor penjat).
    if (!failing && lastOk != null && Date.now() - lastOk > 3 * REFRESH_MS) { failing = true; renderAlert(); }
  }

  function refresh() {
    var ctl = new AbortController();
    var timer = setTimeout(function () { ctl.abort(); }, FETCH_TIMEOUT_MS);
    fetch('/api/tauler', { cache: 'no-store', signal: ctl.signal })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (fresh) {
        clearTimeout(timer);
        // Codi nou al servidor: es recarrega la pàgina sencera.
        if (data && data.build && fresh.build && fresh.build !== data.build) { location.reload(); return null; }
        data = fresh; lastOk = Date.now(); failing = false;
        return true;
      }, function (e) {
        clearTimeout(timer);
        console.error('tauler: /api/tauler no respon', e);
        failing = true;
        return true;
      })
      .then(function (go) { if (go) render(); });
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
  // La primera crida, quan les lletres ja hi són: els gràfics agafen la mida real del requadre.
  (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(refresh, refresh);
})();
