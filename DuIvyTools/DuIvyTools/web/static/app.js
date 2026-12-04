/* DIT Web - dependency free interaction script: three column workbench,
 * explicit rendering and command echo.
 *
 * One interaction has exactly one path:
 *
 *   click Draw  -> local validation --fail--> inline field errors (no render)
 *                        |pass
 *                        v
 *                  POST /api/render --400--> inline errors / top banner
 *                        |200 {job_id, argv}
 *                        v
 *                  GET /api/job/{id}?since= polling
 *                        | done    -> img.src=/chart/{id}?v=..., button reset
 *                        | failed  -> red error block + last 10 log lines
 *                        | cancelled -> button reset
 *
 * Loading the page, changing a path or changing a parameter never starts a
 * render: the figure appears only after the user clicks Draw. Path changes do
 * trigger a debounced /api/inspect call that reads column names and defaults.
 */
(function () {
  'use strict';

  var POLL_MS = 350;
  var LOG_TAIL = 10;
  var MAX_POLL_ERRORS = 6;
  var INSPECT_DEBOUNCE_MS = 400;
  var STYLE_SAVE_DEBOUNCE_MS = 400;
  var INT_RE = /^[+-]?\d+$/;

  var state = {
    busy: false,
    jobId: null,
    cursor: 0,
    lines: [],
    poll: null,
    pollErrors: 0,
    inspectTimer: null,
    inspectSeq: 0,
    columnsMode: 'none',
    columnsFiles: [],
    columnsSupported: false,
    inspectedSignature: '',
    showRows: false,
    styleSaveTimer: null
  };

  function qs(selector, root) { return (root || document).querySelector(selector); }

  function qsa(selector, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(selector));
  }

  function closest(node, selector) {
    return node && node.closest ? node.closest(selector) : null;
  }

  function node(id) { return document.getElementById(id); }

  function command() {
    var region = node('workspace');
    return region ? region.getAttribute('data-command') || '' : '';
  }

  /* ---------- Submitted payload ---------- */

  /* "Hide legend" must reach DIT as one empty label per drawn series: an empty
     list would omit -l and DIT would fall back to the file legends, while a
     space is a label matplotlib still draws. The count only has to be large
     enough; extra empty labels are never read. */
  function hideLegendChecked() {
    var box = node('hideLegend');
    return !!(box && box.checked);
  }

  /* How many empty labels DIT needs before it stops indexing the list. The
     number is per command, because -l means a different thing to each: one
     label per drawn series (compare, distribution, box), per figure column
     (stack), per file group (ave bar), per file (scatter) or per data column
     (xvg_show). Too few labels is an IndexError inside DIT, so every branch
     errs on the generous side. */
  function legendCount() {
    var name = command();
    var files = state.columnsFiles || [];
    var total = 0;
    var widest = 0;
    groupsForLegendCount().forEach(function (group) {
      total += group.labels.length;
      if (group.labels.length > widest) { widest = group.labels.length; }
    });
    if (name === 'xvg_ave_bar' || name === 'xvg_show_scatter') {
      return Math.max(pathRows().length, 1);
    }
    if (name === 'xvg_show') {
      files.forEach(function (file) {
        var columns = (file && file.columns) || [];
        if (columns.length > widest) { widest = columns.length; }
      });
      return Math.max(widest, 1);
    }
    if (name === 'xvg_show_stack') { return Math.max(widest, 1); }
    if (name === 'xpm_show' || name === 'xvg_rama') { return 1; }
    return Math.max(total, 1);
  }

  function groupsForLegendCount() {
    if (state.columnsMode !== 'series') { return []; }
    return selectedLabelsByGroup();
  }

  function syncLegendInputs() {
    var field = qs('#params .field[data-param="legends"]');
    if (!field) { return; }
    var hidden = hideLegendChecked();
    qsa('input[type="text"]', field).forEach(function (input) {
      input.disabled = hidden;
    });
    var add = field.querySelector('.row-add');
    if (add) { add.disabled = hidden; }
  }

  function valuesPayload() {
    var values = {};
    qsa('#params .field [name]').forEach(function (input) {
      if (input.getAttribute('data-multi')) {
        if (!values[input.name]) { values[input.name] = []; }
        var item = String(input.value);
        if (item !== '') { values[input.name].push(item); }
        return;
      }
      if (input.type === 'checkbox') {
        values[input.name] = input.checked;
        return;
      }
      if (input.type === 'radio') {
        if (input.checked) { values[input.name] = input.value; }
        return;
      }
      values[input.name] = input.value;
    });
    var columns = columnsPayload();
    if (columns && columns.length) { values.columns = columns; }
    if (hideLegendChecked()) {
      values.legends = [];
      for (var i = 0; i < legendCount(); i += 1) { values.legends.push(''); }
    }
    return values;
  }

  function payload() {
    return {
      command: command(),
      files: pathRows(),
      values: valuesPayload()
    };
  }

  /* ---------- In place validation (minimum subset of core.validate) ---------- */

  function required(field) {
    return !!field.querySelector('.field-label .req');
  }

  function validate() {
    var errors = [];
    qsa('#params .field').forEach(function (field) {
      var name = field.getAttribute('data-param');
      var inputs = qsa('[name]', field);
      if (!inputs.length) { return; }
      var first = inputs[0];
      if (first.type === 'checkbox') { return; }
      if (first.type === 'radio') {
        var chosen = inputs.some(function (input) { return input.checked; });
        if (!chosen && required(field)) {
          errors.push({ field: name, message: 'Required' });
        }
        return;
      }
      if (first.getAttribute('data-multi')) {
        var filled = inputs.some(function (input) {
          return String(input.value) !== '';
        });
        if (!filled && required(field)) {
          errors.push({ field: name, message: 'Required' });
        }
        return;
      }
      /* A space is a value here: DIT reads a blank legend as "no legend", so
         only a truly empty box means "not set". Numeric fields still trim
         before the format check, where a space is simply not a number. */
      var raw = String(first.value);
      if (raw === '') {
        if (required(field)) { errors.push({ field: name, message: 'Required' }); }
        return;
      }
      var text = raw.trim();
      var kind = first.getAttribute('data-kind');
      if (kind === 'int' && !INT_RE.test(text)) {
        errors.push({ field: name, message: 'Must be an integer' });
      } else if (kind === 'float' && !isFinite(Number(text))) {
        errors.push({ field: name, message: 'Must be a number' });
      }
    });
    var columnError = validateColumns();
    if (columnError) { errors.push(columnError); }
    if (!pathRows().length) {
      errors.push({ field: 'input', message: 'Add at least one input file' });
    }
    return errors;
  }

  /* Columns are a choice now, so an empty choice is a field error instead of a
     server round trip that comes back as a column count mismatch. */
  function validateColumns() {
    var mode = state.columnsMode;
    if (!mode || mode === 'none') { return null; }
    if (mode === 'xy') {
      var x = node('colX');
      var y = node('colY');
      if (!x || !y || x.value === '' || y.value === '') {
        return { field: 'columns', message: 'Choose the X and Y columns' };
      }
      return null;
    }
    var panel = node('columnsPanel');
    if (!panel) { return null; }
    var shared = panel.getAttribute('data-shared') === '1';
    var groups = qsa('.columns-group', panel);
    var titles = qsa('.columns-group-title', panel);
    for (var i = 0; i < groups.length; i++) {
      if (checkedColumnIndices(groups[i]).length) { continue; }
      var where = shared ? 'this command'
        : (titles[i] ? titles[i].textContent : 'each file');
      return {
        field: 'columns',
        message: 'Choose at least one column for ' + where
      };
    }
    return null;
  }

  function slotFor(field) {
    var slot = field
      ? document.querySelector('[data-error-for="' + field + '"]')
      : null;
    if (slot) { return slot; }
    return node('pathError');
  }

  function clearErrors() {
    qsa('[data-error-for]').forEach(function (slot) {
      slot.textContent = '';
      slot.hidden = true;
    });
    clearPathError();
  }

  function showErrors(errors) {
    clearErrors();
    (errors || []).forEach(function (error) {
      var slot = slotFor(error.field);
      if (!slot) { return; }
      slot.textContent = slot.textContent
        ? slot.textContent + '; ' + error.message
        : error.message;
      slot.hidden = false;
    });
  }

  /* ---------- Draw button ---------- */

  function renderButton() { return node('renderBtn'); }

  function setBusy(on) {
    state.busy = on;
    var button = renderButton();
    if (!button) { return; }
    button.disabled = on;
    button.textContent = on ? 'Drawing…' : (button.getAttribute('data-label') || 'Draw');
    var overlay = node('chartOverlay');
    if (overlay) { overlay.hidden = !on; }
  }

  /* ---------- Chart area ---------- */

  function showChartError(message, lines) {
    var box = node('chartError');
    if (!box) { return; }
    clearNode(box);
    var head = document.createElement('div');
    head.textContent = message || 'Render failed';
    box.appendChild(head);
    var tail = (lines || []).slice(-LOG_TAIL);
    if (tail.length) {
      var pre = document.createElement('pre');
      pre.className = 'tail';
      pre.textContent = tail.join('\n');
      box.appendChild(pre);
    }
    box.hidden = false;
  }

  function hideChartError() {
    var box = node('chartError');
    if (!box) { return; }
    box.hidden = true;
    clearNode(box);
  }

  function chartUrl(jobId, name) {
    return '/chart/' + encodeURIComponent(jobId) +
      '?name=' + encodeURIComponent(name);
  }

  function clearChartGallery() {
    var gallery = node('chartGallery');
    if (!gallery) { return; }
    clearNode(gallery);
    gallery.hidden = true;
  }

  function showChartImage(source) {
    var image = node('chartImg');
    var empty = node('chartEmpty');
    if (image) {
      image.src = source;
      image.hidden = false;
    }
    if (empty) { empty.hidden = true; }
  }

  function selectChartArtifact(jobId, name, thumb) {
    showChartImage(chartUrl(jobId, name));
    var gallery = node('chartGallery');
    if (!gallery) { return; }
    qsa('.chart-thumb', gallery).forEach(function (button) {
      button.classList.toggle('active', button === thumb);
    });
  }

  function showChartArtifacts(jobId, artifacts) {
    var images = (artifacts || []).filter(function (artifact) {
      return artifact && artifact.kind === 'image';
    }).sort(function (a, b) {
      var left = String(a.rel_path).toLowerCase();
      var right = String(b.rel_path).toLowerCase();
      if (left !== right) { return left < right ? -1 : 1; }
      left = String(a.rel_path);
      right = String(b.rel_path);
      return left === right ? 0 : (left < right ? -1 : 1);
    });
    var gallery = node('chartGallery');
    if (!images.length) {
      clearChartGallery();
      var image = node('chartImg');
      var empty = node('chartEmpty');
      if (image) { image.hidden = true; }
      if (empty) { empty.hidden = false; }
      return;
    }
    if (images.length === 1) {
      clearChartGallery();
      showChartImage('/chart/' + encodeURIComponent(jobId) + '?v=' + Date.now());
      return;
    }
    if (!gallery) {
      showChartImage(chartUrl(jobId, images[0].rel_path));
      return;
    }
    clearNode(gallery);
    images.forEach(function (artifact, index) {
      var thumb = document.createElement('button');
      thumb.type = 'button';
      thumb.className = 'chart-thumb' + (index === 0 ? ' active' : '');
      thumb.setAttribute('data-name', artifact.rel_path);
      thumb.setAttribute('aria-label', artifact.rel_path);
      var preview = document.createElement('img');
      preview.src = chartUrl(jobId, artifact.rel_path);
      preview.alt = '';
      thumb.appendChild(preview);
      thumb.addEventListener('click', function () {
        selectChartArtifact(jobId, artifact.rel_path, thumb);
      });
      gallery.appendChild(thumb);
    });
    gallery.hidden = false;
    showChartImage(chartUrl(jobId, images[0].rel_path));
  }

  function quoteArg(value) {
    var text = String(value);
    return /\s/.test(text) ? '"' + text.replace(/"/g, '\\"') + '"' : text;
  }

  function showEcho(argv) {
    if (!argv || !argv.length) { return; }
    var line = 'dit ' + argv.map(quoteArg).join(' ');
    var details = node('echo');
    var summary = node('echoSummary');
    var pre = node('echoPre');
    if (summary) {
      summary.textContent = line;
      summary.title = line;
    }
    if (pre) { pre.textContent = line; }
    if (details) { details.hidden = false; }
  }

  /* ---------- Render: start / poll / settle ---------- */

  function needsInspection() {
    if (!state.columnsSupported || !pathRows().length) { return false; }
    return inspectSignature() !== state.inspectedSignature;
  }

  function draw() {
    if (state.busy) { return; }
    /* The columns of a command are read from the files, so a draw on a fresh
       path must read them first; one automatic retry keeps a mid flight path
       edit from looping. */
    if (needsInspection()) {
      if (state.autoDraw) { return; }
      state.autoDraw = true;
      inspect().then(function (read) {
        state.autoDraw = false;
        if (read && !needsInspection()) { draw(); }
      });
      return;
    }
    var errors = validate();
    if (errors.length) {
      showErrors(errors);
      return;
    }
    if (!command() || !pathRows().length) { return; }
    clearErrors();
    hideChartError();
    clearChartGallery();
    state.jobId = null;
    state.cursor = 0;
    state.lines = [];
    state.pollErrors = 0;
    setBusy(true);
    fetch('/api/render', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload())
    }).then(function (response) {
      return response.json().catch(function () {
        return {};
      }).then(function (data) {
        return { status: response.status, data: data };
      });
    }).then(function (result) {
      if (result.status !== 200) {
        setBusy(false);
        if (result.data && result.data.errors && result.data.errors.length) {
          showErrors(result.data.errors);
        } else {
          showChartError((result.data && result.data.error) || 'Render request failed');
        }
        return;
      }
      if (!result.data || !result.data.job_id) {
        setBusy(false);
        showChartError('Render request failed');
        return;
      }
      state.jobId = result.data.job_id;
      showEcho(result.data.argv);
      pollJob();
    }).catch(function () {
      setBusy(false);
      showChartError('Could not reach the server');
    });
  }

  function pollJob() {
    var id = state.jobId;
    if (!id) { return; }
    fetch('/api/job/' + encodeURIComponent(id) + '?since=' + state.cursor)
      .then(function (response) { return response.json(); })
      .then(function (data) {
        if (id !== state.jobId) { return; }
        state.pollErrors = 0;
        if (typeof data.next === 'number') { state.cursor = data.next; }
        if (data.lines && data.lines.length) {
          state.lines = state.lines.concat(data.lines).slice(-LOG_TAIL);
        }
        if (data.status === 'done') { settle(true, id, undefined, data.artifacts); return; }
        if (data.status === 'failed') { settle(false, id, data.error); return; }
        if (data.status === 'cancelled') { setBusy(false); return; }
        state.poll = window.setTimeout(pollJob, POLL_MS);
      })
      .catch(function () {
        if (id !== state.jobId) { return; }
        state.pollErrors += 1;
        if (state.pollErrors >= MAX_POLL_ERRORS) {
          setBusy(false);
          showChartError('Could not read the job status', state.lines);
          return;
        }
        state.poll = window.setTimeout(pollJob, POLL_MS * 2);
      });
  }

  function settle(ok, id, error, artifacts) {
    setBusy(false);
    if (ok) {
      showChartArtifacts(id, artifacts || []);
      hideChartError();
    } else {
      showChartError(error || 'Render failed', state.lines);
    }
    if (state.poll) {
      window.clearTimeout(state.poll);
      state.poll = null;
    }
  }

  /* ---------- Path rows: one absolute path per row ---------- */

  function pathInputs() { return qsa('#pathRows .path-input'); }

  function pathRows() {
    return pathInputs().map(function (input) {
      return String(input.value).trim();
    }).filter(function (value) {
      return value !== '';
    });
  }

  function inputKind() {
    var zone = node('dropzone');
    return zone ? zone.getAttribute('data-kind') || '' : '';
  }

  function syncDropzoneState() {
    var zone = node('dropzone');
    if (!zone) { return; }
    var filled = pathRows().length > 0;
    if (filled) { state.showRows = false; }
    var empty = !filled && !state.showRows;
    if (zone.classList.contains('is-empty') !== empty) {
      zone.classList.toggle('is-empty', empty);
    }
  }

  function showPathRows() {
    var zone = node('dropzone');
    var inputs = pathInputs();
    if (zone && zone.classList.contains('is-empty')) {
      state.showRows = true;
      syncDropzoneState();
      var first = inputs[0];
      if (first) { first.focus(); }
      return;
    }
    addPathRow('', true);
  }

  function addPathRow(value, focus) {
    var rows = node('pathRows');
    if (!rows) { return null; }
    var sample = rows.querySelector('.path-row');
    if (!sample) { return null; }
    var copy = sample.cloneNode(true);
    var input = copy.querySelector('.path-input');
    if (input) {
      input.value = value || '';
      input.removeAttribute('data-user-edited');
      if (focus !== false) { input.focus(); }
    }
    rows.appendChild(copy);
    syncDropzoneState();
    return copy;
  }

  function removePathRow(row) {
    var rows = node('pathRows');
    if (!rows || !row) { return; }
    if (rows.querySelectorAll('.path-row').length <= 1) {
      qsa('.path-input', row).forEach(function (input) { input.value = ''; });
      state.showRows = false;
    } else {
      rows.removeChild(row);
    }
    syncDropzoneState();
    scheduleInspect();
  }

  function setRowValue(index, value) {
    var target = pathInputs()[index];
    if (!target) {
      var row = addPathRow('', false);
      target = row ? row.querySelector('.path-input') : null;
    }
    if (target) { target.value = value; }
    syncDropzoneState();
    scheduleInspect();
  }

  function emptyRowIndex() {
    var inputs = pathInputs();
    for (var i = 0; i < inputs.length; i++) {
      if (String(inputs[i].value).trim() === '') { return i; }
    }
    return inputs.length;
  }

  /* Append entry: the add tile and a drop always land after the last row, so a
     file that is already listed is never replaced. An empty card has one
     placeholder row, so its first file fills that row instead. */
  function appendIndex() {
    return pathRows().length ? pathInputs().length : emptyRowIndex();
  }

  function fillPaths(paths, startIndex) {
    if (!paths || !paths.length) { return; }
    var start = typeof startIndex === 'number' && startIndex >= 0
      ? startIndex
      : emptyRowIndex();
    var index = start;
    var appending = false;
    var last = null;
    for (var i = 0; i < paths.length; i++) {
      var target = appending ? null : pathInputs()[index];
      if (target && (i === 0 || String(target.value).trim() === '')) {
        target.value = paths[i];
        index += 1;
        last = target;
        continue;
      }
      appending = true;
      var row = addPathRow(paths[i], false);
      last = row ? row.querySelector('.path-input') : last;
    }
    if (last) { last.focus(); }
    syncDropzoneState();
    scheduleInspect();
  }

  function showPathError(message) {
    var slot = node('pathError');
    if (!slot) { return; }
    slot.textContent = message || '';
    slot.hidden = false;
  }

  function clearPathError() {
    var slot = node('pathError');
    if (!slot) { return; }
    slot.textContent = '';
    slot.hidden = true;
  }

  function clearColumnsError() {
    var slot = document.querySelector('[data-error-for="columns"]');
    if (!slot) { return; }
    slot.textContent = '';
    slot.hidden = true;
  }

  function postJson(url, body) {
    return fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (response) {
      return response.json().catch(function () {
        return {};
      }).then(function (data) {
        return { ok: response.ok, status: response.status, data: data };
      });
    });
  }

  /* ---------- Inspect: read column names and defaults after a path change ---------- */

  function scheduleInspect() {
    if (state.inspectTimer) { window.clearTimeout(state.inspectTimer); }
    state.inspectTimer = window.setTimeout(function () {
      state.inspectTimer = null;
      inspect();
    }, INSPECT_DEBOUNCE_MS);
  }

  function inspectSignature() {
    return command() + '\n' + pathRows().join('\n');
  }

  function inspect() {
    var files = pathRows();
    var signature = inspectSignature();
    var seq = state.inspectSeq + 1;
    state.inspectSeq = seq;
    if (!files.length) {
      resetColumns();
      state.inspectedSignature = '';
      return Promise.resolve(false);
    }
    setColumnsMessage('Reading columns…');
    return postJson('/api/inspect', { command: command(), files: files })
      .then(function (result) {
        if (seq !== state.inspectSeq) { return false; }
        if (!result.ok) {
          dropColumns();
          showPathError('Could not read file columns');
          return false;
        }
        var data = result.data || {};
        state.columnsMode = data.columns_mode || 'none';
        state.columnsFiles = data.files || [];
        renderColumns(data);
        applyDefaults(data.defaults || {});
        if (state.columnsMode === 'xy') { syncScatterLabels(); }
        else { syncColumnDependentFields(); }
        state.inspectedSignature = signature;
        clearColumnsError();
        if (data.errors && data.errors.length) {
          showPathError(inspectErrorText(data.errors));
        } else {
          clearPathError();
        }
        return true;
      })
      .catch(function () {
        if (seq !== state.inspectSeq) { return false; }
        dropColumns();
        showPathError('Could not read file columns');
        return false;
      });
  }

  function inspectErrorText(errors) {
    var first = errors && errors.length ? errors[0] : null;
    if (!first) { return 'Could not read a file'; }
    var name = first.name || first.path || 'file';
    return name + ': ' + (first.message || 'Could not read this file');
  }

  function resetColumns() {
    state.columnsMode = 'none';
    state.columnsFiles = [];
    var body = node('columnsBody');
    if (body) { clearNode(body); }
    clearColumnsError();
    setColumnsMessage('Choose files to pick columns');
    var panel = node('columnsPanel');
    if (panel) { panel.hidden = !state.columnsSupported; }
  }

  function dropColumns() {
    state.columnsMode = 'none';
    state.columnsFiles = [];
    var body = node('columnsBody');
    if (body) { clearNode(body); }
    clearColumnsError();
    setColumnsMessage('Could not read file columns');
    var panel = node('columnsPanel');
    if (panel) { panel.hidden = !state.columnsSupported; }
  }

  function setColumnsMessage(text) {
    var hint = node('columnsHint');
    if (!hint) { return; }
    hint.textContent = text || '';
    hint.hidden = !text;
  }

  function renderColumns(data) {
    var panel = node('columnsPanel');
    var body = node('columnsBody');
    if (!panel || !body) { return; }
    var mode = data.columns_mode || 'none';
    clearNode(body);
    if (mode === 'none') {
      state.columnsMode = 'none';
      panel.hidden = true;
      setColumnsMessage('Choose files to pick columns');
      return;
    }
    panel.hidden = false;
    var files = data.files || [];
    if (!files.length) {
      setColumnsMessage('Choose files to pick columns');
      return;
    }
    setColumnsMessage('');
    if (mode === 'series') {
      renderSeriesColumns(body, data, files);
    } else if (mode === 'xy') {
      renderXyColumns(body, data, files);
    } else {
      panel.hidden = true;
    }
  }

  function renderSeriesColumns(body, data, files) {
    var panel = node('columnsPanel');
    var shared = panel && panel.getAttribute('data-shared') === '1';
    var groups = shared ? [files[0]] : files;
    groups.forEach(function (file, groupIndex) {
      if (!file) { return; }
      var token = defaultColumnToken(data, groupIndex);
      var selected = token ? indexSet(token) : null;
      var group = document.createElement('div');
      group.className = 'columns-group';
      var title = document.createElement('p');
      title.className = 'columns-group-title';
      title.textContent = fileDisplayName(file);
      title.title = file.path || title.textContent;
      group.appendChild(title);
      var columns = file.columns || [];
      if (!columns.length) {
        group.appendChild(textLine('column-empty', 'No columns available'));
      } else {
        var list = document.createElement('div');
        list.className = 'columns-list';
        columns.forEach(function (column) {
          list.appendChild(columnCheck(
            column,
            selected ? !!selected[column.index] : !!column.selected
          ));
        });
        group.appendChild(list);
      }
      body.appendChild(group);
    });
  }

  function renderXyColumns(body, data, files) {
    var columns = files[0] && files[0].columns ? files[0].columns : [];
    if (!columns.length) {
      body.appendChild(textLine('column-empty', 'No columns available'));
      return;
    }
    var tokens = indexList(defaultColumnToken(data, 0));
    var wraps = document.createElement('div');
    wraps.className = 'columns-selects';
    wraps.appendChild(selectRow('colX', 'X column', columns, false, tokens[0], false));
    wraps.appendChild(selectRow('colY', 'Y column', columns, false, tokens[1], false));
    wraps.appendChild(selectRow('colColor', 'Color column (optional)', columns, false, tokens[2], true));
    body.appendChild(wraps);
  }

  /* Picking an x/y/color column changes which quantity the axis shows, so the
     axis labels follow the selection until the user types their own. */
  function syncScatterLabels() {
    var files = state.columnsFiles || [];
    var columns = (files[0] && files[0].columns) || [];
    var byIndex = {};
    columns.forEach(function (column) { byIndex[String(column.index)] = columnName(column); });
    [['colX', 'xlabel'], ['colY', 'ylabel'], ['colColor', 'zlabel']].forEach(function (pair) {
      var select = node(pair[0]);
      if (!select) { return; }
      var field = qs('#params .field[data-param="' + pair[1] + '"]');
      if (!field || fieldHasUserEdit(field)) { return; }
      var input = field.querySelector('input[name]');
      if (!input) { return; }
      input.value = select.value === '' ? '' : (byIndex[select.value] || '');
    });
  }

  function selectRow(id, labelText, columns, withTime, token, optional) {
    var row = document.createElement('div');
    row.className = 'columns-select-row';
    var label = document.createElement('label');
    label.className = 'columns-select-label';
    label.setAttribute('for', id);
    label.textContent = labelText;
    row.appendChild(label);
    var select = document.createElement('select');
    select.id = id;
    select.setAttribute('data-column-select', id);
    if (optional) {
      var none = document.createElement('option');
      none.value = '';
      none.textContent = 'None';
      select.appendChild(none);
    }
    if (withTime) {
      var time = document.createElement('option');
      time.value = '0';
      time.textContent = 'Time (0)';
      select.appendChild(time);
    }
    columns.forEach(function (column) {
      var option = document.createElement('option');
      option.value = String(column.index);
      option.textContent = columnName(column) + ' (' + column.index + ')';
      select.appendChild(option);
    });
    if (token !== undefined && token !== null && token !== '') {
      var found = qsa('option', select).some(function (option) {
        return option.value === String(token);
      });
      if (found) { select.value = String(token); }
    }
    if (optional && !select.value) { select.value = ''; }
    row.appendChild(select);
    return row;
  }

  function columnCheck(column, checked) {
    var label = document.createElement('label');
    label.className = 'column-check';
    label.title = columnName(column);
    var input = document.createElement('input');
    input.type = 'checkbox';
    input.checked = !!checked;
    input.setAttribute('data-column-index', String(column.index));
    label.appendChild(input);
    var text = document.createElement('span');
    text.className = 'column-label';
    text.textContent = columnName(column);
    label.appendChild(text);
    var index = document.createElement('span');
    index.className = 'column-index mono';
    index.textContent = '#' + column.index;
    label.appendChild(index);
    return label;
  }

  function columnName(column) {
    return column.label ? String(column.label) : 'Column ' + column.index;
  }

  function textLine(className, text) {
    var line = document.createElement('p');
    line.className = className;
    line.textContent = text;
    return line;
  }

  function defaultColumnToken(data, index) {
    var value = data && data.defaults ? data.defaults.columns : null;
    if (!value) { return ''; }
    if (!Array.isArray(value)) { return String(value); }
    var item = value[index];
    if (Array.isArray(item)) { return item.join(','); }
    if (item === undefined || item === null) { return ''; }
    if (Array.isArray(value[0]) === false && value.length === 1) {
      return String(value[0]);
    }
    return String(item);
  }

  function indexList(text) {
    var out = [];
    String(text || '').split(',').forEach(function (part) {
      var value = part.trim();
      if (/^\d+$/.test(value)) {
        out.push(parseInt(value, 10));
        return;
      }
      var range = /^(\d+)\s*-\s*(\d+)$/.exec(value);
      if (!range) { return; }
      var start = parseInt(range[1], 10);
      var end = parseInt(range[2], 10);
      if (start > end) {
        var swap = start;
        start = end;
        end = swap;
      }
      if (end - start > 4096) { end = start + 4096; }
      for (var i = start; i <= end; i += 1) { out.push(i); }
    });
    return out;
  }

  function indexSet(text) {
    var set = {};
    indexList(text).forEach(function (index) { set[index] = true; });
    return set;
  }

  function checkedColumnIndices(group) {
    var out = [];
    qsa('input[type="checkbox"][data-column-index]', group).forEach(function (input) {
      if (!input.checked) { return; }
      var index = parseInt(input.getAttribute('data-column-index'), 10);
      if (!isFinite(index)) { return; }
      if (out.indexOf(index) < 0) { out.push(index); }
    });
    out.sort(function (a, b) { return a - b; });
    return out;
  }

  function columnsPayload() {
    var mode = state.columnsMode;
    if (!mode || mode === 'none') { return null; }
    if (mode === 'xy') {
      var x = node('colX');
      var y = node('colY');
      var z = node('colColor');
      if (!x || !y) { return null; }
      if (x.value === '' || y.value === '') { return null; }
      var parts = [x.value, y.value];
      if (z && z.value !== '') { parts.push(z.value); }
      return [parts.join(',')];
    }
    if (mode === 'series') {
      var panel = node('columnsPanel');
      if (!panel) { return null; }
      var groups = qsa('.columns-group', panel);
      if (!groups.length) { return null; }
      if (panel.getAttribute('data-shared') === '1') {
        var shared = checkedColumnIndices(groups[0]);
        return shared.length ? [shared.join(',')] : null;
      }
      var rows = [];
      groups.forEach(function (group) {
        var indices = checkedColumnIndices(group);
        if (indices.length) { rows.push(indices.join(',')); }
      });
      return rows.length ? rows : null;
    }
    return null;
  }

  function fileDisplayName(file) {
    if (file.name) { return String(file.name); }
    var path = String(file.path || '');
    var parts = path.split(/[\\\/]/);
    return parts[parts.length - 1] || path;
  }

  /* ---------- Defaults: fill only fields the user has not touched ---------- */

  function applyDefaults(defaults) {
    if (!defaults) { return; }
    Object.keys(defaults).forEach(function (name) {
      if (name === 'columns') { return; }
      if (name === 'legends' && hideLegendChecked()) { return; }
      var field = qs('#params .field[data-param="' + name + '"]');
      if (!field || fieldHasUserEdit(field)) { return; }
      var value = defaults[name];
      if (value === null || value === undefined) { return; }
      if (field.querySelector('[data-multi]')) {
        setMultiDefault(field, value);
        return;
      }
      var first = field.querySelector('[name]');
      if (!first) { return; }
      if (first.type === 'checkbox') {
        first.checked = !!value;
        return;
      }
      if (first.type === 'radio') {
        qsa('input[type="radio"]', field).forEach(function (radio) {
          radio.checked = String(radio.value) === String(value);
        });
        return;
      }
      if (first.tagName === 'SELECT') {
        var text = String(value);
        var found = qsa('option', first).some(function (option) {
          return option.value === text;
        });
        if (found) { first.value = text; }
        return;
      }
      first.value = String(value);
    });
  }

  function fieldHasUserEdit(field) {
    return field.getAttribute('data-user-edited') === '1' ||
      !!field.querySelector('[data-user-edited="1"]');
  }

  function setMultiDefault(field, value) {
    var items = Array.isArray(value) ? value : [value];
    items = items.filter(function (item) {
      return item !== null && item !== undefined;
    }).map(function (item) {
      return String(item);
    });
    if (!items.length) { return; }
    var host = field.querySelector('.rows');
    if (!host) { return; }
    var sample = host.querySelector('.row');
    if (!sample) { return; }
    var rows = qsa('.row', host);
    while (rows.length < items.length) {
      host.appendChild(cloneMultiRow(sample));
      rows = qsa('.row', host);
    }
    rows.forEach(function (row, index) {
      var input = row.querySelector('input');
      if (input) { input.value = index < items.length ? items[index] : ''; }
    });
    for (var i = rows.length - 1; i >= items.length; i -= 1) {
      host.removeChild(rows[i]);
    }
  }

  function cloneMultiRow(sample) {
    var copy = sample.cloneNode(true);
    qsa('input', copy).forEach(function (input) {
      input.value = '';
      input.removeAttribute('data-user-edited');
    });
    return copy;
  }

  function markUserEdit(target) {
    if (!target || !target.getAttribute) { return; }
    var field = closest(target, '#params .field');
    if (!field) { return; }
    target.setAttribute('data-user-edited', '1');
    field.setAttribute('data-user-edited', '1');
  }

  function markFieldEdited(field) {
    if (field) { field.setAttribute('data-user-edited', '1'); }
  }

  /* ---------- Browse: picker mode uses the system dialog, server mode uses the modal ---------- */

  function browseMode() {
    var modal = node('filepickModal');
    var mode = modal ? modal.getAttribute('data-mode') : '';
    return mode === 'server' ? 'server' : 'picker';
  }

  function browse(rowIndex) {
    if (browseMode() === 'server') {
      openFilepick(rowIndex);
      return;
    }
    pickNative(rowIndex);
  }

  function browseAll() {
    browse(emptyRowIndex());
  }

  function addFiles() {
    browse(appendIndex());
  }

  function pickNative(rowIndex) {
    clearPathError();
    postJson('/api/pick', { kind: inputKind() }).then(function (result) {
      if (!result.ok) { throw new Error('pick failed'); }
      var path = result.data && result.data.path
        ? String(result.data.path)
        : '';
      if (!path) { return; }
      setRowValue(rowIndex, path);
    }).catch(function () {
      showPathError('Could not open the system file dialog. Enter the path manually');
    });
  }

  /* ---------- Server file browser: directory navigation + multi select ---------- */

  var filepick = {
    rowIndex: 0,
    paths: [],
    current: '',
    parent: '',
    loading: false
  };

  function openFilepick(rowIndex) {
    var modal = node('filepickModal');
    if (!modal) { return; }
    filepick.rowIndex = rowIndex;
    filepick.paths = [];
    clearFilepickError();
    modal.hidden = false;
    var close = node('filepickClose');
    if (close) { close.focus(); }
    syncFilepick();
    loadDir(filepick.current || modal.getAttribute('data-start') || '');
  }

  function closeFilepick() {
    var modal = node('filepickModal');
    if (!modal) { return; }
    modal.hidden = true;
    clearFilepickError();
    showFilepickNote('');
  }

  function loadDir(path) {
    if (filepick.loading) { return; }
    filepick.loading = true;
    clearFilepickError();
    showFilepickNote('');
    setFilepickListMessage('Loading…');
    syncFilepick();
    var url = '/api/list?path=' + encodeURIComponent(path || '') +
      '&kind=' + encodeURIComponent(inputKind());
    fetch(url).then(function (response) {
      return response.json().catch(function () {
        return {};
      }).then(function (data) {
        return { ok: response.ok, status: response.status, data: data };
      });
    }).then(function (result) {
      filepick.loading = false;
      if (!result.ok || !result.data) {
        setFilepickListMessage('Could not read this directory');
        showFilepickError('Could not read this directory');
        syncFilepick();
        return;
      }
      applyListing(result.data);
    }).catch(function () {
      filepick.loading = false;
      setFilepickListMessage('Could not read this directory');
      showFilepickError('Could not connect to the server');
      syncFilepick();
    });
  }

  function applyListing(data) {
    filepick.current = String(data.path || '');
    filepick.parent = data.parent ? String(data.parent) : '';
    node('filepickPath').value = filepick.current;
    node('filepickCurrent').textContent = data.rel || filepick.current;
    renderListing(data);
    showFilepickNote(data.truncated ? 'Too many files; the list was truncated' : '');
    syncFilepick();
  }

  function renderListing(data) {
    var list = node('filepickList');
    if (!list) { return; }
    clearNode(list);
    if (filepick.parent) {
      list.appendChild(listRow('↑', '..', '', function () {
        loadDir(filepick.parent);
      }));
    }
    (data.dirs || []).forEach(function (name) {
      list.appendChild(listRow('▸', name, '', function () {
        loadDir(joinPath(filepick.current, name));
      }));
    });
    (data.files || []).forEach(function (file) {
      if (!isKindFile(file.name)) { return; }
      var path = joinPath(filepick.current, file.name);
      var row = listRow('·', file.name, sizeText(file.size_kb), null);
      row.setAttribute('data-path', path);
      row.addEventListener('click', function () { toggleChoice(row, path); });
      list.appendChild(row);
    });
    if (!list.children.length) {
      list.appendChild(filepickMessage('No .' + inputKind() + ' files in this folder'));
    }
  }

  function listRow(icon, label, size, onClick) {
    var row = document.createElement('button');
    row.type = 'button';
    row.className = 'filepick-row';
    row.appendChild(inlineSpan('filepick-icon', icon));
    row.appendChild(inlineSpan('filepick-name', label));
    if (size) { row.appendChild(inlineSpan('filepick-size', size)); }
    if (onClick) { row.addEventListener('click', onClick); }
    return row;
  }

  function inlineSpan(className, text) {
    var span = document.createElement('span');
    span.className = className;
    span.textContent = text;
    return span;
  }

  function filepickMessage(text) {
    var message = document.createElement('p');
    message.className = 'filepick-message';
    message.textContent = text;
    return message;
  }

  function setFilepickListMessage(text) {
    var list = node('filepickList');
    if (!list) { return; }
    clearNode(list);
    list.appendChild(filepickMessage(text));
  }

  function clearNode(target) {
    while (target.firstChild) { target.removeChild(target.firstChild); }
  }

  function joinPath(base, name) {
    if (!base) { return name; }
    var last = base.charAt(base.length - 1);
    if (last === '/' || last === '\\') { return base + name; }
    return base + (base.indexOf('/') >= 0 ? '/' : '\\') + name;
  }

  function isKindFile(name) {
    var kind = inputKind().toLowerCase();
    if (!kind) { return true; }
    var text = String(name || '').toLowerCase();
    return text.slice(-(kind.length + 1)) === '.' + kind;
  }

  function sizeText(sizeKb) {
    return typeof sizeKb === 'number' && isFinite(sizeKb)
      ? sizeKb.toFixed(1) + ' KB'
      : '';
  }

  function toggleChoice(row, path) {
    var at = filepick.paths.indexOf(path);
    if (at >= 0) {
      filepick.paths.splice(at, 1);
      row.classList.remove('selected');
    } else {
      filepick.paths.push(path);
      row.classList.add('selected');
    }
    syncFilepick();
  }

  function syncFilepick() {
    var up = node('filepickUp');
    var go = node('filepickGo');
    var use = node('filepickUse');
    if (up) { up.disabled = filepick.loading || !filepick.parent; }
    if (go) { go.disabled = filepick.loading; }
    if (use) { use.disabled = filepick.loading || !filepick.paths.length; }
  }

  function showFilepickNote(text) {
    var note = node('filepickNote');
    if (!note) { return; }
    note.textContent = text || '';
    note.hidden = !text;
  }

  function showFilepickError(message) {
    var slot = node('filepickError');
    if (!slot) { return; }
    slot.textContent = message || '';
    slot.hidden = false;
  }

  function clearFilepickError() {
    var slot = node('filepickError');
    if (!slot) { return; }
    slot.textContent = '';
    slot.hidden = true;
  }

  function useChoice() {
    var paths = filepick.paths.slice();
    if (!paths.length) { return; }
    var start = filepick.rowIndex;
    closeFilepick();
    fillPaths(paths, start);
  }

  function initFilepick() {
    var modal = node('filepickModal');
    if (!modal) { return; }
    var close = node('filepickClose');
    var cancel = node('filepickCancel');
    var up = node('filepickUp');
    var go = node('filepickGo');
    var use = node('filepickUse');
    var pathInput = node('filepickPath');
    if (close) { close.addEventListener('click', closeFilepick); }
    if (cancel) { cancel.addEventListener('click', closeFilepick); }
    if (use) { use.addEventListener('click', useChoice); }
    if (up) {
      up.addEventListener('click', function () {
        if (filepick.parent) { loadDir(filepick.parent); }
      });
    }
    if (go) {
      go.addEventListener('click', function () {
        loadDir(pathInput ? pathInput.value : '');
      });
    }
    if (pathInput) {
      pathInput.addEventListener('keydown', function (event) {
        if (event.key !== 'Enter' && event.keyCode !== 13) { return; }
        event.preventDefault();
        loadDir(pathInput.value);
      });
    }
    modal.addEventListener('click', function (event) {
      if (event.target === modal) { closeFilepick(); }
    });
    document.addEventListener('keydown', function (event) {
      if (event.key !== 'Escape' && event.keyCode !== 27) { return; }
      if (modal.hidden) { return; }
      event.preventDefault();
      closeFilepick();
    });
  }

  /* ---------- Drop zone: local file:// paths fill rows, anything else uploads ---------- */

  function initDropzone() {
    var zone = node('dropzone');
    if (!zone) { return; }
    var depth = 0;
    zone.addEventListener('dragenter', function (event) {
      event.preventDefault();
      depth += 1;
      zone.classList.add('active');
    });
    zone.addEventListener('dragover', function (event) {
      event.preventDefault();
      if (event.dataTransfer) { event.dataTransfer.dropEffect = 'copy'; }
      zone.classList.add('active');
    });
    zone.addEventListener('dragleave', function () {
      depth -= 1;
      if (depth <= 0) {
        depth = 0;
        zone.classList.remove('active');
      }
    });
    zone.addEventListener('drop', function (event) {
      event.preventDefault();
      depth = 0;
      zone.classList.remove('active');
      handleDrop(event);
    });
    zone.addEventListener('click', function (event) {
      if (closest(event.target, 'input, button, label, a')) { return; }
      browseAll();
    });
    window.addEventListener('dragend', function () {
      depth = 0;
      zone.classList.remove('active');
    });
  }

  function handleDrop(event) {
    var transfer = event.dataTransfer;
    if (!transfer) { return; }
    var paths = filePathsFromUriText(
      transfer.getData('text/uri-list') || transfer.getData('text/plain')
    );
    if (paths.length) {
      clearPathError();
      fillPaths(paths, appendIndex());
      return;
    }
    var dropped = transfer.files;
    if (!dropped || !dropped.length) {
      showPathError('No files were read. Try clicking the file card');
      return;
    }
    uploadDroppedFiles(dropped);
  }

  function filePathsFromUriText(text) {
    var paths = [];
    String(text || '').split(/\r?\n/).forEach(function (line) {
      var value = line.trim();
      if (value.indexOf('file://') !== 0) { return; }
      var path = uriToPath(value);
      if (path) { paths.push(path); }
    });
    return paths;
  }

  function uriToPath(uri) {
    var rest = uri.slice('file://'.length);
    if (rest.indexOf('//') === 0) { rest = rest.slice(1); }
    var decoded;
    try {
      decoded = decodeURIComponent(rest);
    } catch (error) {
      decoded = rest;
    }
    return /^\/[A-Za-z]:[\/\\]/.test(decoded) ? decoded.slice(1) : decoded;
  }

  function uploadDroppedFiles(files) {
    var form = new FormData();
    for (var i = 0; i < files.length; i++) { form.append('file', files[i]); }
    clearPathError();
    var zone = node('dropzone');
    if (zone) { zone.classList.add('active'); }
    fetch('/api/upload', { method: 'POST', body: form }).then(function (response) {
      return response.json().catch(function () {
        return {};
      }).then(function (data) {
        return { ok: response.ok, status: response.status, data: data };
      });
    }).then(function (result) {
      if (zone) { zone.classList.remove('active'); }
      if (!result.ok) { throw new Error('upload failed'); }
      var paths = (result.data && result.data.paths) || [];
      if (!paths.length) { throw new Error('no path'); }
      fillPaths(paths.map(String), appendIndex());
    }).catch(function () {
      if (zone) { zone.classList.remove('active'); }
      showPathError('Upload failed. Try clicking the file card');
    });
  }

  /* ---------- Command tooltip: summary, example and CLI hint on hover ---------- */

  var commandGuideCache = null;

  /* The page injects every guide as one JSON block, so hovering through the nine
     commands never asks the server for the text of another one. */
  function readCommandGuides() {
    if (commandGuideCache !== null) { return commandGuideCache; }
    var block = node('commandGuides');
    if (!block) {
      commandGuideCache = {};
      return commandGuideCache;
    }
    try {
      var parsed = JSON.parse(block.textContent || '{}');
      commandGuideCache = (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) ? parsed : {};
    } catch (error) {
      commandGuideCache = {};
    }
    return commandGuideCache;
  }

  function appendGuideRow(box, labelEn, labelZh, text) {
    if (!text || typeof text !== 'object') { return; }
    var en = typeof text.en === 'string' ? text.en.trim() : '';
    var zh = typeof text.zh === 'string' ? text.zh.trim() : '';
    if (!en && !zh) { return; }
    var row = document.createElement('div');
    row.className = 'cmd-tip-row';
    var labelLine = document.createElement('span');
    labelLine.className = 'cmd-tip-label';
    labelLine.textContent = labelEn + ' / ';
    var labelZhLine = document.createElement('span');
    labelZhLine.className = 'doc-zh';
    labelZhLine.textContent = labelZh;
    labelLine.appendChild(labelZhLine);
    row.appendChild(labelLine);
    if (en) {
      var enLine = document.createElement('span');
      enLine.className = 'cmd-tip-en';
      enLine.textContent = en;
      row.appendChild(enLine);
    }
    if (zh) {
      var zhLine = document.createElement('span');
      zhLine.className = 'doc-zh';
      zhLine.textContent = zh;
      row.appendChild(zhLine);
    }
    box.appendChild(row);
  }

  function renderCommandGuide(command) {
    var box = node('cmdTipGuide');
    if (!box) { return; }
    while (box.firstChild) { box.removeChild(box.firstChild); }
    var guides = readCommandGuides();
    var guide = (command && guides[command] && typeof guides[command] === 'object') ? guides[command] : null;
    if (!guide) {
      box.hidden = true;
      return;
    }
    appendGuideRow(box, 'What', '是什么', guide.what);
    appendGuideRow(box, 'When', '什么时候用', guide.when);
    appendGuideRow(box, 'Needs', '需要准备什么', guide.needs);
    box.hidden = !box.firstChild;
  }

  function initCommandTips() {
    qsa('.cmd-item').forEach(function (item) {
      item.addEventListener('mouseenter', function () { showCommandTip(item); });
      item.addEventListener('mouseleave', hideCommandTip);
      item.addEventListener('focus', function () { showCommandTip(item); });
      item.addEventListener('blur', hideCommandTip);
    });
    window.addEventListener('scroll', hideCommandTip, true);
    window.addEventListener('resize', hideCommandTip);
  }

  function showCommandTip(item) {
    var tip = node('cmdTip');
    if (!tip) { return; }
    var summary = item.getAttribute('data-summary') || '';
    var example = item.getAttribute('data-example') || '';
    var name = item.getAttribute('data-command') || '';
    var summaryLine = node('cmdTipSummary');
    var exampleLine = node('cmdTipExample');
    var hintLine = node('cmdTipHint');
    if (summaryLine) {
      summaryLine.textContent = summary;
      summaryLine.hidden = !summary;
    }
    renderCommandGuide(name);
    if (exampleLine) {
      exampleLine.textContent = example ? 'e.g. ' + example : '';
      exampleLine.hidden = !example;
    }
    if (hintLine) {
      hintLine.textContent = name ? 'dit ' + name + ' -h for details' : '';
      hintLine.hidden = !name;
    }
    tip.hidden = false;
    positionCommandTip(item, tip);
  }

  function positionCommandTip(item, tip) {
    var rect = item.getBoundingClientRect();
    var tipRect = tip.getBoundingClientRect();
    var gap = 12;
    var left = rect.right + gap;
    var flip = false;
    if (left + tipRect.width > window.innerWidth - 8) {
      left = rect.left - gap - tipRect.width;
      flip = true;
    }
    if (left < 8) { left = 8; }
    var top = rect.top + rect.height / 2 - tipRect.height / 2;
    top = Math.max(8, Math.min(top, window.innerHeight - tipRect.height - 8));
    tip.style.left = left + 'px';
    tip.style.top = top + 'px';
    if (tip.classList.contains('flip') !== flip) {
      tip.classList.toggle('flip', flip);
    }
  }

  function hideCommandTip() {
    var tip = node('cmdTip');
    if (tip) { tip.hidden = true; }
  }

  /* ---------- Parameter name tooltip: flags, help and default source ---------- */

  var activeParamTip = null;
  var hideParamTipTimer = null;

  function initParamTips() {
    qsa('#params .field-label .param-tip').forEach(function (tip) {
      var label = closest(tip, '.field-label');
      if (!label) { return; }
      label.addEventListener('mouseenter', function () { showParamTip(label); });
      label.addEventListener('mouseleave', scheduleHideParamTip);
      tip.addEventListener('mouseenter', cancelHideParamTip);
    });
    window.addEventListener('scroll', hideParamTipOnScroll, true);
    window.addEventListener('resize', hideParamTip);
  }

  /* The card floats a few pixels away from its label and may be taller than the
     label. A short grace period lets the pointer cross that gap and enter the
     card, where a long bilingual text can then be scrolled. */
  function scheduleHideParamTip() {
    cancelHideParamTip();
    hideParamTipTimer = window.setTimeout(hideParamTip, 150);
  }

  function cancelHideParamTip() {
    if (hideParamTipTimer === null) { return; }
    window.clearTimeout(hideParamTipTimer);
    hideParamTipTimer = null;
  }

  /* The card itself scrolls once its text outgrows 60vh; a scroll event from
     inside it must not close the card the user is trying to read. */
  function hideParamTipOnScroll(event) {
    if (activeParamTip && event.target && activeParamTip.contains(event.target)) {
      return;
    }
    hideParamTip();
  }

  function showParamTip(label) {
    var tip = label.querySelector('.param-tip');
    if (!tip) { return; }
    cancelHideParamTip();
    hideParamTip();
    tip.hidden = false;
    positionParamTip(label, tip);
    activeParamTip = tip;
  }

  function positionParamTip(label, tip) {
    var rect = label.getBoundingClientRect();
    var tipRect = tip.getBoundingClientRect();
    var gap = 6;
    var top = rect.bottom + gap;
    if (top + tipRect.height > window.innerHeight - 8) {
      top = Math.max(8, rect.top - gap - tipRect.height);
    }
    var left = Math.min(rect.left, window.innerWidth - tipRect.width - 8);
    left = Math.max(8, left);
    tip.style.left = left + 'px';
    tip.style.top = top + 'px';
  }

  function hideParamTip() {
    cancelHideParamTip();
    if (!activeParamTip) { return; }
    activeParamTip.hidden = true;
    activeParamTip = null;
  }

  /* ---------- Plot style tab: a session sheet saved without a render ---------- */

  /* The style tab edits the matplotlib rc parameters of the session. Nothing
     here starts a figure: a change is debounced into POST /api/style, and the
     sheet reaches a run directory only when the next run is started. */

  function styleFields() { return qsa('[data-style-key]'); }

  function stylePreset() {
    var select = node('stylePreset');
    return select ? String(select.value) : 'custom';
  }

  function readStylePresets() {
    var block = node('stylePresets');
    if (!block) { return {}; }
    try {
      var parsed = JSON.parse(block.textContent || '{}');
      return parsed && typeof parsed === 'object' ? parsed : {};
    } catch (error) {
      return {};
    }
  }

  function readStyleValues() {
    var values = {};
    styleFields().forEach(function (field) {
      values[field.getAttribute('data-style-key')] = readStyleValue(field);
    });
    return values;
  }

  function readStyleValue(field) {
    var kind = field.getAttribute('data-style-kind');
    if (kind === 'bool') {
      var box = field.querySelector('input[type="checkbox"]');
      return box ? (box.checked ? 'True' : 'False') : '';
    }
    if (kind === 'colors') {
      var hidden = field.querySelector('[data-style-colors-value]');
      return hidden ? String(hidden.value) : '';
    }
    if (kind === 'pair') {
      var parts = qsa('[data-style-pair]', field).map(function (input) {
        return String(input.value).trim();
      });
      return parts[0] || parts[1] ? parts.join(', ') : '';
    }
    if (kind === 'choice') {
      var radios = qsa('input[type="radio"]', field);
      if (radios.length) {
        for (var i = 0; i < radios.length; i += 1) {
          if (radios[i].checked) { return String(radios[i].value); }
        }
        return '';
      }
    }
    var control = field.querySelector(
      'select, input[type="text"], input[type="number"]'
    );
    return control ? String(control.value) : '';
  }

  function writeStyleValue(field, value) {
    var kind = field.getAttribute('data-style-kind');
    var text = value === null || value === undefined ? '' : String(value);
    if (kind === 'bool') {
      var box = field.querySelector('input[type="checkbox"]');
      if (box) { box.checked = text === 'True'; }
      return;
    }
    if (kind === 'colors') {
      writeStyleColors(field, parseStyleColors(text));
      return;
    }
    if (kind === 'pair') {
      var parts = text.split(',');
      qsa('[data-style-pair]', field).forEach(function (input, index) {
        input.value = index < parts.length ? String(parts[index]).trim() : '';
      });
      return;
    }
    if (kind === 'choice') {
      var radios = qsa('input[type="radio"]', field);
      if (radios.length) {
        radios.forEach(function (radio) {
          radio.checked = String(radio.value) === text;
        });
        return;
      }
    }
    var control = field.querySelector(
      'select, input[type="text"], input[type="number"]'
    );
    if (!control) { return; }
    if (control.tagName === 'SELECT') {
      var known = qsa('option', control).some(function (option) {
        return option.value === text;
      });
      control.value = known ? text : '';
    } else {
      control.value = text;
    }
    if (kind === 'cmap') { syncStyleCmapPreview(); }
  }

  /* The colour list is a hidden input holding the serialised cycler value; the
     colour swatches only ever edit that string, so the server receives exactly
     one value per field, as every other widget sends. */

  function parseStyleColors(value) {
    var match = /cycler\(\s*['"]color['"]\s*,\s*\[(.*?)\]\s*\)/.exec(
      String(value || '')
    );
    if (!match) { return []; }
    var colors = [];
    match[1].split(',').forEach(function (item) {
      var token = item.replace(/['"]/g, '').trim().replace(/^#/, '');
      if (/^[0-9a-fA-F]{6}$/.test(token)) { colors.push(token); }
    });
    return colors;
  }

  function joinStyleColors(colors) {
    return "cycler('color', [" + colors.map(function (color) {
      return "'" + String(color).replace(/^#/, '') + "'";
    }).join(', ') + '])';
  }

  function colorRow(color) {
    var row = document.createElement('div');
    row.className = 'row style-color-row';
    var input = document.createElement('input');
    input.type = 'color';
    input.className = 'style-color';
    input.setAttribute('data-style-color', '1');
    input.value = '#' + color;
    row.appendChild(input);
    var remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'btn btn-ghost btn-sm row-del';
    remove.setAttribute('aria-label', 'Remove colour');
    remove.textContent = '✕';
    row.appendChild(remove);
    return row;
  }

  function writeStyleColors(field, colors) {
    var host = field.querySelector('.style-color-rows');
    var hidden = field.querySelector('[data-style-colors-value]');
    if (!host) { return; }
    clearNode(host);
    colors.forEach(function (color) { host.appendChild(colorRow(color)); });
    if (hidden) { hidden.value = colors.length ? joinStyleColors(colors) : ''; }
  }

  function syncStyleColors(field) {
    if (!field) { return; }
    var hidden = field.querySelector('[data-style-colors-value]');
    if (!hidden) { return; }
    var colors = qsa('[data-style-color]', field).map(function (input) {
      return String(input.value).replace(/^#/, '');
    });
    hidden.value = colors.length ? joinStyleColors(colors) : '';
  }

  function styleColorField(target) {
    return closest(target, '[data-style-kind="colors"]');
  }

  function addStyleColor(target) {
    var field = styleColorField(target);
    if (!field) { return; }
    var host = field.querySelector('.style-color-rows');
    if (!host) { return; }
    host.appendChild(colorRow('000000'));
    syncStyleColors(field);
    scheduleStyleSave();
  }

  function removeStyleColor(target) {
    var field = styleColorField(target);
    var row = closest(target, '.style-color-row');
    if (!field || !row) { return; }
    var rows = qsa('.style-color-row', field);
    if (rows.length <= 1) {
      qsa('[data-style-color]', row).forEach(function (input) {
        input.value = '#000000';
      });
    } else {
      row.parentNode.removeChild(row);
    }
    syncStyleColors(field);
    scheduleStyleSave();
  }

  function clearStyleErrors() {
    qsa('[data-style-error-for]').forEach(function (slot) {
      slot.textContent = '';
      slot.hidden = true;
    });
    var banner = node('styleError');
    if (banner) {
      banner.textContent = '';
      banner.hidden = true;
    }
  }

  function showStyleError(key, message) {
    var slot = key
      ? document.querySelector('[data-style-error-for="' + key + '"]')
      : null;
    if (slot) {
      slot.textContent = slot.textContent
        ? slot.textContent + '; ' + message
        : message;
      slot.hidden = false;
      return;
    }
    var banner = node('styleError');
    if (!banner) { return; }
    banner.textContent = banner.textContent
      ? banner.textContent + '; ' + message
      : message;
    banner.hidden = false;
  }

  /* Any edit means the session sheet is no longer one of the three presets, so
     the selector switches to "custom" before the value is sent. */
  function scheduleStyleSave() {
    var select = node('stylePreset');
    if (select && select.value !== 'custom') { select.value = 'custom'; }
    if (state.styleSaveTimer) { window.clearTimeout(state.styleSaveTimer); }
    state.styleSaveTimer = window.setTimeout(function () {
      state.styleSaveTimer = null;
      saveStyle();
    }, STYLE_SAVE_DEBOUNCE_MS);
  }

  function saveStyle() {
    clearStyleErrors();
    postJson('/api/style', {
      preset: stylePreset(),
      values: readStyleValues()
    }).then(function (result) {
      if (result.ok) { return; }
      var errors = (result.data && result.data.errors) || [];
      if (!errors.length) {
        showStyleError('', (result.data && result.data.error) ||
          'Could not save the style');
        return;
      }
      errors.forEach(function (error) {
        showStyleError(
          String(error.field || ''),
          String(error.message || 'Invalid value')
        );
      });
    }).catch(function () {
      showStyleError('', 'Could not reach the server');
    });
  }

  /* Switching preset fills the whole panel from the server rendered JSON; the
     page does not keep a second copy of the three sheets. */
  function applyStylePreset() {
    var presets = readStylePresets();
    var values = presets[stylePreset()];
    if (values) {
      styleFields().forEach(function (field) {
        writeStyleValue(field, values[field.getAttribute('data-style-key')]);
      });
    }
    if (state.styleSaveTimer) {
      window.clearTimeout(state.styleSaveTimer);
      state.styleSaveTimer = null;
    }
    saveStyle();
  }

  /* The palette is filled the first time it is opened: matplotlib registers
     about 180 names, and putting that many image requests on page load would
     be worse than a short pause when the grid is actually wanted. */
  function fillCmapGrid(select, grid) {
    if (!select || !grid || grid.getAttribute('data-built') === '1') { return; }
    clearNode(grid);
    qsa('option', select).forEach(function (option) {
      var name = option.value;
      if (!name) { return; }
      var swatch = document.createElement('button');
      swatch.type = 'button';
      swatch.className = 'cmap-swatch';
      swatch.title = name;
      swatch.setAttribute('aria-label', name);
      swatch.setAttribute('data-cmap', name);
      swatch.style.backgroundImage = 'url("/api/colormap/' + encodeURIComponent(name) + '.png")';
      grid.appendChild(swatch);
    });
    grid.setAttribute('data-built', '1');
  }

  function styleCmapSelect() { return node('styleCmapSelect'); }

  function styleCmapUrl(name) {
    return '/api/colormap/' + encodeURIComponent(name) + '.png';
  }

  function syncStyleCmapPreview() {
    var select = styleCmapSelect();
    var current = node('styleCmapCurrent');
    if (!select || !current) { return; }
    var name = select.value || current.getAttribute('data-default') || '';
    if (!name) {
      current.style.backgroundImage = '';
      current.title = '';
      return;
    }
    current.style.backgroundImage = 'url("' + styleCmapUrl(name) + '")';
    current.title = name;
  }

  function chooseStyleCmap(name) {
    var select = styleCmapSelect();
    var grid = node('styleCmapGrid');
    if (!select) { return; }
    select.value = name;
    syncStyleCmapPreview();
    if (grid) { grid.hidden = true; }
    scheduleStyleSave();
  }

  function toggleStyleCmapGrid() {
    var grid = node('styleCmapGrid');
    if (!grid) { return; }
    fillCmapGrid(styleCmapSelect(), grid);
    grid.hidden = !grid.hidden;
  }

  function initStyleCmap() {
    var current = node('styleCmapCurrent');
    var grid = node('styleCmapGrid');
    if (!current) { return; }
    syncStyleCmapPreview();
    current.addEventListener('click', toggleStyleCmapGrid);
    if (grid) {
      grid.addEventListener('click', function (event) {
        var swatch = closest(event.target, '.cmap-swatch');
        if (swatch) { chooseStyleCmap(swatch.getAttribute('data-cmap') || ''); }
      });
    }
    var select = styleCmapSelect();
    if (select) { select.addEventListener('change', syncStyleCmapPreview); }
  }

  /* ---------- Tabs: the right column has a command view and a style view ---------- */

  function setTab(name) {
    var commandActive = name !== 'style';
    [['command', commandActive], ['style', !commandActive]].forEach(
      function (pair) {
        var button = qs('[data-tab="' + pair[0] + '"]');
        if (!button) { return; }
        button.classList.toggle('is-active', pair[1]);
        button.setAttribute('aria-selected', pair[1] ? 'true' : 'false');
      }
    );
    var commandPanel = node('commandPanel');
    var stylePanelNode = node('stylePanel');
    if (commandPanel) { commandPanel.hidden = !commandActive; }
    if (stylePanelNode) { stylePanelNode.hidden = commandActive; }
  }

  function initTabs() {
    qsa('[data-tab]').forEach(function (button) {
      button.addEventListener('click', function () {
        setTab(button.getAttribute('data-tab') || 'command');
      });
    });
  }

  function initStyle() {
    var select = node('stylePreset');
    if (select) { select.addEventListener('change', applyStylePreset); }
    initStyleCmap();
  }

  /* ---------- Event wiring ---------- */

  function addRow(rows) {
    var sample = rows.querySelector('.row');
    if (!sample) { return null; }
    var copy = sample.cloneNode(true);
    qsa('input', copy).forEach(function (input) {
      input.value = '';
      input.removeAttribute('data-user-edited');
    });
    rows.appendChild(copy);
    return copy;
  }

  function handleClick(event) {
    var styleAdd = closest(event.target, '[data-style-add-color]');
    if (styleAdd) { addStyleColor(styleAdd); return; }
    var styleRemove = closest(event.target, '.style-color-row .row-del');
    if (styleRemove) { removeStyleColor(styleRemove); return; }
    var addPath = closest(event.target, '.path-add');
    if (addPath) { showPathRows(); return; }
    var removePath = closest(event.target, '.path-del');
    if (removePath) {
      removePathRow(closest(removePath, '.path-row'));
      return;
    }
    var add = closest(event.target, '.row-add');
    if (add) {
      var rows = document.getElementById(add.getAttribute('data-rows'));
      markFieldEdited(closest(add, '.field'));
      var row = rows ? addRow(rows) : null;
      if (row) {
        var first = row.querySelector('input');
        if (first) { first.focus(); }
      }
      return;
    }
    var remove = closest(event.target, '.row-del');
    if (!remove) { return; }
    var host = closest(remove, '.row');
    if (!host) { return; }
    markFieldEdited(closest(host, '.field'));
    var list = host.parentNode;
    if (list.querySelectorAll('.row').length <= 1) {
      qsa('input', host).forEach(function (input) { input.value = ''; });
    } else {
      list.removeChild(host);
    }
  }

  /* Which fields follow the column choice differs per command, because DIT
     reads -l differently: a legend per drawn series (compare, distribution,
     box), a legend per file (ave_bar, scatter) or a legend per selected column
     inside one figure (stack). -al on xvg_ave_bar is the x tick title, one per
     column. Everything below rebuilds those fields from the current ticks so a
     form never carries a list counted for the previous selection. */
  function fieldByParam(name) {
    return qs('#params .field[data-param="' + name + '"]');
  }

  function setMultiValues(field, values) {
    if (!field || fieldHasUserEdit(field)) { return; }
    var host = field.querySelector('.rows');
    var sample = host ? host.querySelector('.row') : null;
    if (!sample) { return; }
    var rows = qsa('.row', host);
    while (rows.length < values.length) {
      host.appendChild(cloneMultiRow(sample));
      rows = qsa('.row', host);
    }
    while (rows.length > values.length) { host.removeChild(rows[rows.length - 1]); rows = qsa('.row', host); }
    if (!rows.length) { host.appendChild(cloneMultiRow(sample)); rows = qsa('.row', host); }
    rows.forEach(function (row, index) {
      var input = row.querySelector('input');
      if (input) { input.value = values[index] === undefined ? '' : values[index]; }
    });
  }

  function selectedLabelsByGroup() {
    var panel = node('columnsPanel');
    if (!panel) { return []; }
    var shared = panel.getAttribute('data-shared') === '1';
    var files = state.columnsFiles || [];
    var groups = [];
    qsa('.columns-group', panel).forEach(function (group, index) {
      if (shared && index > 0) { return; }
      var file = files[index] || files[0] || null;
      var byIndex = {};
      ((file && file.columns) || []).forEach(function (column) {
        byIndex[String(column.index)] = columnName(column);
      });
      var labels = [];
      qsa('input[type="checkbox"]', group).forEach(function (box) {
        if (!box.checked) { return; }
        var key = String(box.getAttribute('data-column-index'));
        labels.push(byIndex[key] || ('Column ' + key));
      });
      groups.push({ file: file, labels: labels });
    });
    return groups;
  }

  function columnLinkage(command, mode, groups) {
    var flat = [];
    groups.forEach(function (group) { flat = flat.concat(group.labels); });
    var out = { legends: null, additionalList: null, ylabel: null };
    if (mode === 'xy') {
      // A scatter legend belongs to a file, not to a column.
      out.legends = [];
      return out;
    }
    if (mode !== 'series' || !groups.length) { return out; }
    if (command === 'xvg_ave_bar') {
      // -l is one label per file group here, -al is one title per column.
      out.additionalList = groups[0] ? groups[0].labels.slice() : [];
      out.legends = [];
      return out;
    }
    if (command === 'xvg_box_compare') {
      out.legends = [];
      groups.forEach(function (group) {
        var name = group.file && group.file.name ? String(group.file.name) : '';
        group.labels.forEach(function (label) {
          out.legends.push(name ? label + ' - ' + name : label);
        });
      });
    } else if (command === 'xvg_show_stack') {
      // One list cannot describe figures whose column counts differ.
      var counts = groups.map(function (group) { return group.labels.length; });
      var same = counts.every(function (count) { return count === counts[0]; });
      out.legends = same ? groups[0].labels.slice() : [];
    } else {
      out.legends = flat.slice();
    }
    out.ylabel = flat.length === 1 ? flat[0] : null;
    return out;
  }

  function syncColumnDependentFields() {
    if (!state.columnsMode || state.columnsMode === 'none') { return; }
    var groups = selectedLabelsByGroup();
    var plan = columnLinkage(command(), state.columnsMode, groups);
    if (plan.legends !== null && !hideLegendChecked()) {
      setMultiValues(fieldByParam('legends'), plan.legends);
    }
    if (plan.additionalList !== null && !hideLegendChecked()) {
      setMultiValues(fieldByParam('additional_list'), plan.additionalList);
    }
    if (plan.ylabel !== null) {
      var field = fieldByParam('ylabel');
      if (field && !fieldHasUserEdit(field)) {
        var input = field.querySelector('input[name]');
        if (input) { input.value = plan.ylabel; }
      }
    } else if (plan.legends !== null) {
      var fallback = fieldByParam('ylabel');
      var file = groups.length ? groups[0].file : null;
      if (fallback && !fieldHasUserEdit(fallback) && file && file.ylabel) {
        var box = fallback.querySelector('input[name]');
        if (box) { box.value = file.ylabel; }
      }
    }
  }

  /* ---------- Colormap strip: the real gradient, drawn by matplotlib ---------- */

  function cmapSelect() {
    return qs('#params select[name="colormap"]');
  }

  function cmapUrl(name) {
    return '/api/colormap/' + encodeURIComponent(name) + '.png';
  }

  function syncCmapPreview() {
    var select = cmapSelect();
    var current = node('cmapCurrent');
    if (!select || !current) { return; }
    var name = select.value || 'coolwarm';
    current.style.backgroundImage = 'url("' + cmapUrl(name) + '")';
    current.title = name;
  }

  function chooseCmap(name) {
    var select = cmapSelect();
    var grid = node('cmapGrid');
    if (!select) { return; }
    select.value = name;
    /* A pick made with the swatches must survive the defaults of a later file. */
    var field = closest(select, '.field') || select.parentNode;
    if (field && field.setAttribute) { field.setAttribute('data-user-edited', '1'); }
    syncCmapPreview();
    if (grid) { grid.hidden = true; }
  }

  function toggleCmapGrid() {
    var grid = node('cmapGrid');
    if (!grid) { return; }
    fillCmapGrid(cmapSelect(), grid);
    grid.hidden = !grid.hidden;
  }

  function initCmap() {
    var current = node('cmapCurrent');
    var grid = node('cmapGrid');
    if (!current || !grid) { return; }
    syncCmapPreview();
    current.addEventListener('click', toggleCmapGrid);
    grid.addEventListener('click', function (event) {
      var swatch = closest(event.target, '.cmap-swatch');
      if (swatch) { chooseCmap(swatch.getAttribute('data-cmap')); }
    });
  }

  function handleInputEvent(event) {
    var target = event.target;
    if (!target || !target.tagName) { return; }
    if (target.id === 'stylePreset') { return; }
    var styleField = closest(target, '[data-style-key]');
    if (styleField) {
      if (target.type === 'color') { syncStyleColors(styleField); }
      scheduleStyleSave();
      return;
    }
    if (closest(target, '#pathRows')) {
      state.showRows = true;
      syncDropzoneState();
      scheduleInspect();
      return;
    }
    if (closest(target, '#columnsBody')) {
      clearColumnsError();
      syncColumnDependentFields();
    }
    if (target.id === 'hideLegend') {
      syncLegendInputs();
      return;
    }
    if (target.getAttribute('data-column-select')) {
      syncScatterLabels();
      return;
    }
    if (target.id === 'colormap' || target.name === 'colormap') {
      syncCmapPreview();
    }
    markUserEdit(target);
  }

  function initEvents() {
    var button = renderButton();
    if (button) { button.addEventListener('click', draw); }

    document.addEventListener('click', handleClick);
    document.addEventListener('input', handleInputEvent);
    document.addEventListener('change', handleInputEvent);

    var addFileButton = node('addFile');
    if (addFileButton) { addFileButton.addEventListener('click', addFiles); }
    var emptyButton = node('dropzoneEmpty');
    if (emptyButton) { emptyButton.addEventListener('click', browseAll); }

    var image = node('chartImg');
    if (image) {
      image.addEventListener('click', function () {
        var source = image.getAttribute('src');
        if (source) { window.open(source, '_blank', 'noopener'); }
      });
    }

    initCommandTips();
    initParamTips();
    initFilepick();
    initDropzone();
  }

  function boot() {
    var panel = node('columnsPanel');
    state.columnsSupported = panel
      ? panel.getAttribute('data-supported') === '1'
      : false;
    initEvents();
    initCmap();
    initTabs();
    initStyle();
    syncDropzoneState();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
