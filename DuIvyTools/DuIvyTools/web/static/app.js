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
 *
 * Keyboard: Ctrl+Enter (Cmd+Enter on macOS) inside the parameter column draws,
 * ArrowLeft/ArrowRight and Home/End move between the two parameter tabs, and
 * Escape closes the file browser and every open tooltip.
 */
(function () {
  'use strict';

  var POLL_MS = 350;
  var LOG_TAIL = 10;
  var TEXT_TAIL = 200;
  var OVERLAY_TAIL = 3;
  var MAX_POLL_ERRORS = 6;
  var INSPECT_DEBOUNCE_MS = 400;
  var STYLE_SAVE_DEBOUNCE_MS = 400;
  var STATE_SAVE_DEBOUNCE_MS = 250;
  /* A parameter card opens only after the pointer rests on the name itself, so
     sweeping across the column cannot flash every hint on the way. */
  var PARAM_TIP_DELAY_MS = 350;
  var INT_RE = /^[+-]?\d+$/;
  /* Fallback only: the real list is probed from matplotlib and sent with the
     page (web/formats.py). Kept in the same order so a page without the payload
     still offers what a current build writes. */
  var FORMATS = [
    'png', 'svg', 'webp', 'jpg', 'jpeg', 'gif', 'avif',
    'pdf', 'eps', 'ps', 'svgz', 'tif', 'tiff', 'pgf'
  ];

  /* The formats the chart area cannot show itself, so the run offers the file
     instead of an image. The list mirrors the document suffixes of core.py. */
  var DOCUMENT_FORMATS = ['pdf', 'eps', 'ps', 'svgz', 'tif', 'tiff', 'pgf'];
  var FORM_STORAGE_PREFIX = 'dit.web.form.v1.';
  var FORMAT_STORAGE_KEY = 'dit.web.format.v1.';
  var STALE_TEXT = 'Settings changed — Draw again';
  var UNAVAILABLE_TEXT = 'This run is no longer available — press Draw again';
  var SINGLE_FILE_TEXT = 'This command takes one file';
  var RECENT_LIMIT = 8;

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
    styleSaveTimer: null,
    styleSaveInFlight: null,
    stateSaveTimer: null,
    formCleared: false,
    autoDraw: false,
    drawPending: false,
    startedAt: 0,
    elapsedTimer: null,
    cancelling: false,
    renderFormat: 'png',
    columnSelection: {},
    renderStartScroll: null,
    inspectErrors: [],
    inspectWarnings: [],
    ndxGroups: [],
    columnsUserEdited: false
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

  /* A plain command prints text or writes a file: its result area is
     #textOutput, and no chart element exists on the page. */
  function textMode() {
    return !!node('textCard');
  }

  /* ``mdp_gen`` reads no input file, so the file area is absent and an empty
     path list is valid. Every other command shows the file area, but only a
     required one refuses an empty list: ``ndx_add`` may start from no file. */
  function needsFiles() {
    var region = node('workspace');
    return !region || region.getAttribute('data-needs-files') !== '0';
  }

  function filesRequired() {
    var region = node('workspace');
    if (!region || !needsFiles()) { return false; }
    return region.getAttribute('data-input-required') !== '0';
  }

  /* ---------- Per-command form policy ---------- */

  /* The page ships the label / legend / mode policy of the selected command as
     one JSON block next to the command guides. Reading it once keeps the rules
     of the form in one place instead of a hard coded branch per command name. */

  var formPolicyCache = null;

  function emptyFormPolicy() {
    return {
      command: '',
      legend_scope: 'per_column',
      legend_suffix: false,
      label_mode: 'file',
      auto_title: true,
      auto_xlabel: true,
      auto_ylabel: true,
      input_roles: [],
      formats: FORMATS.slice(),
      engines: ['matplotlib'],
      engine_formats: { matplotlib: FORMATS.slice() },
      default_engine: 'matplotlib',
      mode_options: {},
      param_modes: {},
      mode_dependencies: {},
      columns_shared: false,
      multi_input: false,
      grouped_input: false
    };
  }

  function readFormPolicy() {
    if (formPolicyCache) { return formPolicyCache; }
    var block = node('formPolicy');
    var parsed = null;
    if (block) {
      try {
        parsed = JSON.parse(block.textContent || '{}');
      } catch (error) {
        parsed = null;
      }
    }
    formPolicyCache = normalizeFormPolicy(parsed);
    return formPolicyCache;
  }

  function normalizeFormPolicy(raw) {
    var policy = emptyFormPolicy();
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) { return policy; }
    Object.keys(policy).forEach(function (key) {
      if (Object.prototype.hasOwnProperty.call(raw, key)) {
        policy[key] = raw[key];
      }
    });
    policy.input_roles = Array.isArray(policy.input_roles)
      ? policy.input_roles.map(String)
      : [];
    policy.formats = Array.isArray(policy.formats)
      ? policy.formats.map(String)
      : FORMATS.slice();
    if (!policy.formats.length) { policy.formats = FORMATS.slice(); }
    policy.engines = Array.isArray(policy.engines)
      ? policy.engines.map(String)
      : ['matplotlib'];
    if (!policy.engines.length) { policy.engines = ['matplotlib']; }
    policy.default_engine = String(policy.default_engine || policy.engines[0]);
    if (policy.engines.indexOf(policy.default_engine) < 0) {
      policy.default_engine = policy.engines[0];
    }
    policy.engine_formats = normalizeEngineFormats(
      policy.engine_formats, policy.engines, policy.formats
    );
    policy.mode_options = normalizeModeOptions(policy.mode_options);
    policy.param_modes = normalizeModeMap(policy.param_modes);
    policy.mode_dependencies = normalizeModeMap(policy.mode_dependencies);
    return policy;
  }

  function normalizeEngineFormats(raw, engines, fallback) {
    var out = {};
    if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
      Object.keys(raw).forEach(function (engine) {
        var formats = raw[engine];
        if (Array.isArray(formats) && formats.length) {
          out[String(engine)] = formats.map(String);
        }
      });
    }
    if (!Object.keys(out).length) {
      engines.forEach(function (engine) {
        out[engine] = engine === 'plotly' ? ['html'] : fallback.slice();
      });
    }
    return out;
  }

  function normalizeModeOptions(raw) {
    var out = {};
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) { return out; }
    Object.keys(raw).forEach(function (name) {
      var value = raw[name];
      if (Array.isArray(value)) {
        out[String(name)] = value.map(String);
        return;
      }
      if (!value || typeof value !== 'object') { return; }
      var nested = {};
      Object.keys(value).forEach(function (engine) {
        if (Array.isArray(value[engine])) {
          nested[String(engine)] = value[engine].map(String);
        }
      });
      out[String(name)] = nested;
    });
    return out;
  }

  function normalizeModeMap(raw) {
    var out = {};
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) { return out; }
    Object.keys(raw).forEach(function (name) {
      var modes = raw[name];
      if (!Array.isArray(modes)) { return; }
      out[String(name)] = modes.map(String);
    });
    return out;
  }

  function inputRoles() { return readFormPolicy().input_roles; }

  /* The selected plotting engine. The server publishes the closed list and the
     default; an old page without the control keeps working as matplotlib. */
  function currentEngine() {
    var policy = readFormPolicy();
    var engines = policy.engines || [];
    var select = node('engineSelect');
    var value = select ? String(select.value || '') : '';
    if (engines.indexOf(value) < 0) {
      value = String(policy.default_engine || '');
    }
    if (engines.length && engines.indexOf(value) < 0) {
      value = String(engines[0]);
    }
    return value || 'matplotlib';
  }

  /* The engine decides the output catalogue: plotly only writes HTML. */
  function allowedFormats() {
    var policy = readFormPolicy();
    var formats = (policy.engine_formats || {})[currentEngine()];
    if (Array.isArray(formats) && formats.length) { return formats; }
    return policy.formats;
  }

  function basenameOf(path) {
    var text = String(path || '');
    var parts = text.split(/[\\\/]/);
    return parts[parts.length - 1] || text;
  }

  function fileStem(path) {
    var name = basenameOf(path);
    var dot = name.lastIndexOf('.');
    return dot > 0 ? name.slice(0, dot) : name;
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
     number follows ``legend_scope``: one per drawn column, per stack layer, per
     file, per input group, or one when the command takes no legend at all.
     Too few labels is an IndexError inside DIT, so every branch errs on the
     generous side. */
  function legendCount() {
    var name = command();
    var scope = String(readFormPolicy().legend_scope || 'none');
    if (scope === 'per_file' || scope === 'per_group') {
      return Math.max(pathRows().length, 1);
    }
    if (scope === 'none') { return 1; }
    var groups = groupsForLegendCount();
    var total = 0;
    var widest = 0;
    groups.forEach(function (group) {
      total += group.labels.length;
      if (group.labels.length > widest) { widest = group.labels.length; }
    });
    if (!groups.length) {
      /* No column picker: every data column of the inspected files is drawn. */
      (state.columnsFiles || []).forEach(function (file) {
        var columns = (file && file.columns) || [];
        if (columns.length > widest) { widest = columns.length; }
      });
      return Math.max(widest, 1);
    }
    if (name === 'xvg_combine') {
      /* The first ticked column becomes the output x axis, so DIT pairs one
         legend with every *other* ticked column: the count must be exact. */
      return Math.max(total - 1, 0);
    }
    if (scope === 'per_layer') { return Math.max(widest, 1); }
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
      /* A field the current mode switched off is not sent at all: DIT would
         otherwise receive an option the mode silently ignores. */
      if (input.disabled) { return; }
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
      engine: currentEngine(),
      format: formatValue(),
      values: valuesPayload()
    };
  }

  function formatValue() {
    if (currentEngine() === 'plotly') { return 'html'; }
    var select = node('formatSelect');
    var formats = allowedFormats();
    var value = select ? String(select.value || '').toLowerCase() : '';
    if (formats.indexOf(value) >= 0) { return value; }
    return formats.length ? formats[0] : 'png';
  }

  /* Rebuild the format selector from the closed list of the command. A command
     that can only write one format (xvg_rama) gets no visible selector at all. */
  function syncFormatOptions() {
    var select = node('formatSelect');
    if (!select) { return; }
    var formats = allowedFormats();
    var previous = String(select.value || '');
    clearNode(select);
    formats.forEach(function (name) {
      var option = document.createElement('option');
      option.value = name;
      option.textContent = name.toUpperCase();
      select.appendChild(option);
    });
    var next = formats.indexOf(previous) >= 0 ? previous : formats[0];
    if (next) { select.value = next; }
    var field = closest(select, '.format-field');
    if (field) { field.hidden = formats.length <= 1; }
  }

  /* ---------- Plot engine: static matplotlib or interactive plotly ---------- */

  /* The engine switch rebuilds the format list, the default label of the xpm
     mode and the style tab lock; it never changes the command or the inputs. */
  function normalizedEngine(value) {
    var policy = readFormPolicy();
    var engines = policy.engines || [];
    var text = String(value || '');
    if (engines.indexOf(text) >= 0) { return text; }
    if (engines.indexOf(policy.default_engine) >= 0) {
      return String(policy.default_engine);
    }
    return engines.length ? String(engines[0]) : 'matplotlib';
  }

  function applyEngineSelection(value) {
    var engine = normalizedEngine(value);
    var select = node('engineSelect');
    if (select) { select.value = engine; }
    syncModeOptions();
    syncStyleEngine();
    return engine;
  }

  function onEngineChange() {
    var select = node('engineSelect');
    applyEngineSelection(select ? select.value : '');
    syncFormatOptions();
    saveFormat();
    markFormDirty();
    saveFormState();
    markSettingsChanged();
  }

  /* ``mode_options`` is the per-engine mode catalogue of the selected command:
     the transport publishes it flat (engine -> modes); the nested spelling is
     accepted too, so an older payload keeps working. Only ``xpm_show`` has one. */
  function modeOptionsByEngine() {
    var raw = readFormPolicy().mode_options || {};
    var perCommand = raw[command()];
    if (perCommand && typeof perCommand === 'object' && !Array.isArray(perCommand)) {
      return perCommand;
    }
    return raw;
  }

  function modeOptionsFor(engine) {
    var modes = modeOptionsByEngine()[engine];
    return Array.isArray(modes) ? modes.map(String) : [];
  }

  function modeDefaultLabel(engine) {
    return engine === 'plotly' ? 'pcolormesh (default)' : 'imshow (default)';
  }

  /* The generic widget renders the three xpm modes as a radio group; the engine
     switch needs one control whose default label follows the engine, so it is
     rebuilt as a select the first time the server publishes mode_options. */
  function buildModeSelect(field) {
    var group = field.querySelector('.choice-group');
    if (!group) { return null; }
    var select = document.createElement('select');
    select.id = 'f_mode';
    select.name = 'mode';
    select.setAttribute('data-kind', 'choice');
    select.setAttribute('aria-labelledby', 'label_mode');
    field.replaceChild(select, group);
    return select;
  }

  function syncModeOptions() {
    var engine = currentEngine();
    var values = modeOptionsFor(engine);
    if (!values.length) { return; }
    var field = fieldByParam('mode');
    if (!field) { return; }
    var select = field.querySelector('select[name="mode"]');
    var previous = select ? String(select.value || '') : fieldValue(field);
    if (!select) { select = buildModeSelect(field); }
    if (!select) { return; }
    clearNode(select);
    values.forEach(function (value) {
      var option = document.createElement('option');
      option.value = value;
      option.textContent = value || modeDefaultLabel(engine);
      select.appendChild(option);
    });
    select.value = values.indexOf(previous) >= 0 ? previous : values[0];
  }

  /* ---------- In place validation (minimum subset of core.validate) ---------- */

  function required(field) {
    return !!field.querySelector('.field-label .req');
  }

  function validate() {
    var errors = [];
    qsa('#params .field').forEach(function (field) {
      var name = field.getAttribute('data-param');
      var inputs = qsa('[name]', field).filter(function (input) {
        return !input.disabled;
      });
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
    var splitError = ndxSplitError();
    if (splitError) { errors.push(splitError); }
    if (filesRequired() && !pathRows().length) {
      errors.push({ field: 'input', message: 'Add at least one input file' });
    }
    return errors;
  }

  /* Columns are a choice now, so an empty choice is a field error instead of a
     server round trip that comes back as a column count mismatch. A scatter
     renders one X / Y / Color group per file, and every group must be filled. */
  function validateColumns() {
    var mode = state.columnsMode;
    if (!mode || mode === 'none') { return null; }
    if (mode === 'xy') {
      var groups = qsa('#columnsBody .columns-group');
      if (!groups.length) {
        return { field: 'columns', message: 'Choose the X and Y columns' };
      }
      for (var i = 0; i < groups.length; i += 1) {
        var x = qs('.col-x', groups[i]);
        var y = qs('.col-y', groups[i]);
        if (!x || !y || x.value === '' || y.value === '') {
          return { field: 'columns', message: 'Choose the X and Y columns' };
        }
      }
      return null;
    }
    var panel = node('columnsPanel');
    if (!panel) { return null; }
    var shared = panel.getAttribute('data-shared') === '1';
    var seriesGroups = qsa('.columns-group', panel);
    if (shared && !seriesGroups.length) {
      return {
        field: 'columns',
        message: 'Choose at least one column for this command'
      };
    }
    var titles = qsa('.columns-group-title', panel);
    for (var j = 0; j < seriesGroups.length; j++) {
      if (checkedColumnIndices(seriesGroups[j]).length) { continue; }
      var where = shared ? 'this command'
        : (titles[j] ? titles[j].textContent : 'each file');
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

  function setInvalid(controls, invalid) {
    (controls || []).forEach(function (control) {
      if (invalid) {
        control.setAttribute('aria-invalid', 'true');
      } else {
        control.removeAttribute('aria-invalid');
      }
    });
  }

  function clearInvalid() {
    setInvalid(qsa('[aria-invalid="true"]'), false);
  }

  /* The message slot and the control it describes are linked by name: a
     parameter field, the shared file rows (``input``) or the columns panel. */
  function markInvalid(fieldName) {
    var controls = [];
    if (fieldName === 'input') {
      controls = pathInputs();
    } else if (fieldName === 'columns') {
      var body = node('columnsBody');
      controls = body ? qsa('input, select', body) : [];
      if (!controls.length) {
        var columnField = qs('#params .field[data-param="columns"]');
        controls = columnField
          ? qsa('input, select, textarea', columnField)
          : [];
      }
    } else if (fieldName) {
      var field = qs('#params .field[data-param="' + fieldName + '"]');
      controls = field ? qsa('input, select, textarea', field) : [];
    }
    setInvalid(controls, true);
  }

  function clearErrors() {
    clearInvalid();
    qsa('[data-error-for]').forEach(function (slot) {
      slot.textContent = '';
      slot.hidden = true;
    });
    clearPathError();
    hideDrawSummary();
  }

  function showErrors(errors) {
    clearErrors();
    var fields = [];
    (errors || []).forEach(function (error) {
      var slot = slotFor(error.field);
      if (!slot) { return; }
      slot.textContent = slot.textContent
        ? slot.textContent + '; ' + error.message
        : error.message;
      slot.hidden = false;
      markInvalid(error.field);
      if (fields.indexOf(error.field) < 0) { fields.push(error.field); }
    });
    if (!fields.length) { return; }
    showDrawSummary(fields.length);
    setTab('command');
    focusFirstError();
  }

  function showDrawSummary(count) {
    var summary = node('drawErrorSummary');
    if (!summary) { return; }
    summary.textContent = count === 1
      ? '1 field needs attention'
      : count + ' fields need attention';
    summary.hidden = false;
  }

  function hideDrawSummary() {
    var summary = node('drawErrorSummary');
    if (!summary) { return; }
    summary.textContent = '';
    summary.hidden = true;
  }

  /* A rejected form jumps to the first message it can point at: the advanced
     <details> opens first, then the panel scrolls the field into view and the
     caret lands in the widget the message belongs to. */
  function focusFirstError() {
    var slot = firstFilledErrorSlot();
    if (!slot) {
      var input = pathInputs()[0];
      if (input) {
        scrollIntoViewCentered(input);
        input.focus();
      }
      return;
    }
    var details = closest(slot, 'details');
    if (details) { details.open = true; }
    var name = slot.getAttribute('data-error-for') || '';
    var field = closest(slot, '.field') || fieldByParam(name);
    var target = field ? firstFocusableInput(field) : null;
    if (!target && name === 'columns') {
      var body = node('columnsBody');
      target = body
        ? body.querySelector('input:not([disabled]), select:not([disabled])')
        : null;
    }
    scrollIntoViewCentered(field || slot);
    if (target) { target.focus(); }
  }

  function firstFilledErrorSlot() {
    var slots = qsa('[data-error-for]');
    for (var i = 0; i < slots.length; i += 1) {
      if (slots[i].hidden) { continue; }
      if (String(slots[i].textContent || '').trim() !== '') { return slots[i]; }
    }
    return null;
  }

  function firstFocusableInput(host) {
    var inputs = qsa('input, select, textarea', host);
    for (var i = 0; i < inputs.length; i += 1) {
      if (!inputs[i].disabled && inputs[i].type !== 'hidden') { return inputs[i]; }
    }
    return null;
  }

  function scrollIntoViewCentered(target) {
    if (!target || !target.scrollIntoView) { return; }
    try {
      target.scrollIntoView({ block: 'center', behavior: 'smooth' });
    } catch (error) {
      target.scrollIntoView();
    }
  }

  /* ---------- Draw button / cancel / running feedback ---------- */

  function renderButton() { return node('renderBtn'); }

  function cancelButton() { return node('cancelBtn'); }

  /* An inspect that reported a file level error owns the Draw button: the
     server would refuse the same files, so the page must not offer the click.
     Editing a path clears the old verdict until the next inspect answers. */
  function drawBlocked() {
    return !!(state.inspectErrors && state.inspectErrors.length);
  }

  function updateDrawAvailability() {
    var blocked = drawBlocked();
    [renderButton(), node('renderBtnBottom')].forEach(function (button) {
      if (!button) { return; }
      button.disabled = state.busy || blocked;
      if (blocked) {
        button.title = 'Fix the file errors first';
      } else {
        button.removeAttribute('title');
      }
    });
  }

  function setBusy(on) {
    state.busy = on;
    var button = renderButton();
    if (button) {
      button.disabled = on;
      button.textContent = on
        ? (textMode() ? 'Running…' : 'Drawing…')
        : (button.getAttribute('data-label') || 'Draw');
    }
    /* The narrow-screen bar mirrors the main button: same state, same label,
       only one of them is visible at a time. */
    var bottom = node('renderBtnBottom');
    if (bottom) {
      bottom.disabled = on;
      bottom.textContent = on
        ? (textMode() ? 'Running…' : 'Drawing…')
        : (bottom.getAttribute('data-label') || 'Draw');
    }
    var cancel = cancelButton();
    if (cancel) {
      state.cancelling = false;
      cancel.hidden = !on;
      cancel.disabled = on && !state.jobId;
      cancel.textContent = 'Cancel';
    }
    var overlay = node('chartOverlay');
    if (overlay) { overlay.hidden = !on; }
    var textOverlay = node('textOverlay');
    if (textOverlay) { textOverlay.hidden = !on; }
    if (on) {
      startElapsed();
      updateOverlayFeedback();
    } else {
      stopElapsed();
    }
    updateDrawAvailability();
  }

  function startElapsed() {
    stopElapsed();
    state.startedAt = Date.now();
    updateElapsed();
    state.elapsedTimer = window.setInterval(updateElapsed, 1000);
  }

  function stopElapsed() {
    if (state.elapsedTimer) {
      window.clearInterval(state.elapsedTimer);
      state.elapsedTimer = null;
    }
    state.startedAt = 0;
  }

  function updateElapsed() {
    var seconds = state.startedAt
      ? Math.max(0, Math.floor((Date.now() - state.startedAt) / 1000))
      : 0;
    ['chartElapsed', 'textElapsed'].forEach(function (id) {
      var slot = node(id);
      if (slot) { slot.textContent = seconds + 's'; }
    });
  }

  function fillOverlayTail(id, lines) {
    var tail = node(id);
    if (!tail) { return; }
    tail.textContent = lines.join('\n');
    tail.hidden = !lines.length;
  }

  function updateOverlayFeedback() {
    updateElapsed();
    var lines = (state.lines || []).slice(-OVERLAY_TAIL);
    fillOverlayTail('chartLogTail', lines);
    fillOverlayTail('textLogTail', lines);
  }

  function cancelJob() {
    var id = state.jobId;
    if (!id || !state.busy || state.cancelling) { return; }
    state.cancelling = true;
    var cancel = cancelButton();
    if (cancel) {
      cancel.disabled = true;
      cancel.textContent = 'Cancelling…';
    }
    postJson('/api/job/' + encodeURIComponent(id) + '/cancel', {}).then(
      function (result) {
        if (id !== state.jobId) { return; }
        if (result.ok) { return; }
        resetCancelButton();
        showChartNotice('Could not cancel this run', [], id);
      }
    ).catch(function () {
      if (id !== state.jobId) { return; }
      resetCancelButton();
      showChartNotice('Could not cancel this run', [], id);
    });
  }

  function resetCancelButton() {
    state.cancelling = false;
    var cancel = cancelButton();
    if (!cancel) { return; }
    cancel.disabled = false;
    cancel.textContent = 'Cancel';
  }

  /* ---------- Chart area ---------- */

  function showChartError(message, lines, jobId, returncode) {
    var box = node('chartError');
    if (!box) { return; }
    clearNode(box);
    var head = document.createElement('div');
    head.className = 'chart-error-head';
    head.textContent = message || 'Render failed';
    box.appendChild(head);
    if (returncode !== undefined && returncode !== null && returncode !== '') {
      var code = document.createElement('p');
      code.className = 'chart-error-code';
      code.textContent = 'Exit code: ' + returncode;
      box.appendChild(code);
    }
    var tail = (lines || []).slice(-LOG_TAIL);
    if (tail.length) {
      var pre = document.createElement('pre');
      pre.className = 'tail';
      pre.textContent = tail.join('\n');
      box.appendChild(pre);
    }
    if (jobId) {
      var link = document.createElement('a');
      link.className = 'chart-error-log';
      link.href = jobLogUrl(jobId);
      link.setAttribute('download', '');
      link.textContent = 'Download full log';
      box.appendChild(link);
    }
    hideChartNotice();
    hideChartEmpty();
    box.hidden = false;
  }

  function hideChartError() {
    var box = node('chartError');
    if (!box) { return; }
    box.hidden = true;
    clearNode(box);
  }

  function showChartNotice(message, lines, jobId) {
    var box = node('chartNotice');
    if (!box) { return; }
    clearNode(box);
    hideChartError();
    var head = document.createElement('div');
    head.textContent = message || '';
    box.appendChild(head);
    var tail = (lines || []).slice(-LOG_TAIL);
    if (tail.length) {
      var pre = document.createElement('pre');
      pre.className = 'tail';
      pre.textContent = tail.join('\n');
      box.appendChild(pre);
    }
    if (jobId) {
      var link = document.createElement('a');
      link.className = 'chart-notice-log';
      link.href = jobLogUrl(jobId);
      link.setAttribute('download', '');
      link.textContent = 'Download full log';
      box.appendChild(link);
    }
    hideChartEmpty();
    box.hidden = false;
  }

  function hideChartNotice() {
    var box = node('chartNotice');
    if (!box) { return; }
    box.hidden = true;
    clearNode(box);
  }

  function hideChartEmpty() {
    var empty = node('chartEmpty');
    if (empty) { empty.hidden = true; }
  }

  function setResultStatus(text) {
    var status = node('resultStatus');
    if (!status) { return; }
    status.textContent = text || '';
    status.hidden = !text;
  }

  function jobLogUrl(jobId) {
    return '/api/job/' + encodeURIComponent(jobId) + '/log';
  }

  function downloadUrl(jobId, relPath) {
    return '/download/' + encodeURIComponent(jobId) + '/' +
      String(relPath || '').split('/').map(encodeURIComponent).join('/');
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

  function hideChartImage() {
    var image = node('chartImg');
    if (!image) { return; }
    image.hidden = true;
    image.removeAttribute('src');
  }

  /* A figure the browser cannot put into an <img> (pdf, eps, ps, svgz, tif):
     the chart area offers the file instead of showing it. */
  function showChartDocument(jobId, artifact) {
    var card = node('chartDocument');
    var link = node('documentDownload');
    if (!card || !link) { return; }
    var name = String(artifact.name || artifact.rel_path || 'figure');
    var suffix = name.split('.').pop();
    var title = node('documentTitle');
    if (title) {
      title.textContent = suffix.toUpperCase() + ' ready — download it';
    }
    link.href = downloadUrl(jobId, artifact.rel_path);
    link.setAttribute('download', name);
    link.textContent = 'Download ' + name;
    card.hidden = false;
  }

  function hideChartDocument() {
    var card = node('chartDocument');
    if (card) { card.hidden = true; }
    /* A hidden card must not keep the run before it: the title and the link
       would describe a figure that is no longer on screen. */
    var link = node('documentDownload');
    if (link) {
      link.removeAttribute('href');
      link.setAttribute('download', '');
    }
    var title = node('documentTitle');
    if (title) { title.textContent = 'Figure ready — download it'; }
  }

  /* Plotly writes one self contained HTML document per figure. The sandbox
     keeps its inline scripts alive without granting it same-origin access. */
  function hideChartFrame() {
    var frame = node('chartFrame');
    if (!frame) { return; }
    frame.hidden = true;
    frame.removeAttribute('src');
    syncChartResizer();
  }

  function showChartFrame(jobId, artifact) {
    var frame = node('chartFrame');
    if (!frame) { return; }
    /* A hidden iframe completes its first load while invisible, so merely
       dropping ``hidden`` afterwards leaves it blank. Show the frame first,
       then set the source, and force one reflow so the visible frame paints. */
    frame.hidden = false;
    hideChartEmpty();
    frame.src = chartUrl(jobId, artifact.rel_path);
    void frame.offsetWidth;
    syncChartResizer();
  }

  /* ---------- Height of an interactive figure ---------- */

  /* Plotly re-lays its graph out inside the frame, so the card may be as tall as
     the plot needs. The grip only exists while a frame is on screen: an image
     keeps the fixed card of the stylesheet. */

  var CHART_HEIGHT_KEY = 'dit.web.chartHeight';
  var CHART_HEIGHT_MIN = 320;

  function chartHeightMax() {
    return Math.max(CHART_HEIGHT_MIN, Math.round(window.innerHeight * 0.9));
  }

  function storedChartHeight() {
    var value = parseInt(readStorage(CHART_HEIGHT_KEY), 10);
    return isFinite(value) && value > 0 ? value : 0;
  }

  function applyChartHeight(height) {
    var card = node('chartCard');
    if (!card) { return 0; }
    var bounded = Math.min(
      Math.max(Math.round(height), CHART_HEIGHT_MIN), chartHeightMax()
    );
    card.style.height = bounded + 'px';
    return bounded;
  }

  function saveChartHeight() {
    var card = node('chartCard');
    if (!card || !card.style.height) {
      removeStorage(CHART_HEIGHT_KEY);
      return;
    }
    var height = parseInt(card.style.height, 10);
    if (isFinite(height) && height > 0) {
      writeStorage(CHART_HEIGHT_KEY, String(height));
    }
  }

  function resetChartHeight() {
    var card = node('chartCard');
    if (card) { card.style.height = ''; }
    removeStorage(CHART_HEIGHT_KEY);
    reportChartHeight();
  }

  function reportChartHeight() {
    var resizer = node('chartResizer');
    var card = node('chartCard');
    if (!resizer || !card) { return; }
    var height = Math.round(card.getBoundingClientRect().height);
    resizer.setAttribute('aria-valuenow', String(height));
    resizer.setAttribute('aria-valuemin', String(CHART_HEIGHT_MIN));
    resizer.setAttribute('aria-valuemax', String(chartHeightMax()));
    resizer.setAttribute('aria-valuetext', height + ' pixels');
    resizer.title = 'Drag to change the figure height, double click to reset';
  }

  function syncChartResizer() {
    var frame = node('chartFrame');
    var resizer = node('chartResizer');
    var card = node('chartCard');
    if (!resizer || !card) { return; }
    var interactive = !!(frame && !frame.hidden);
    resizer.hidden = !interactive;
    if (!interactive) {
      /* The image view owns the stylesheet height again. */
      card.style.height = '';
      return;
    }
    var saved = storedChartHeight();
    if (saved) { applyChartHeight(saved); }
    reportChartHeight();
  }

  function initChartResizer() {
    var resizer = node('chartResizer');
    if (!resizer) { return; }
    var drag = null;

    resizer.addEventListener('pointerdown', function (event) {
      var card = node('chartCard');
      if (!card || resizer.hidden) { return; }
      drag = {
        startY: event.clientY,
        startHeight: card.getBoundingClientRect().height
      };
      resizer.setPointerCapture(event.pointerId);
      document.body.classList.add('is-resizing-chart');
      event.preventDefault();
    });

    resizer.addEventListener('pointermove', function (event) {
      if (!drag) { return; }
      applyChartHeight(drag.startHeight + (event.clientY - drag.startY));
    });

    var finish = function () {
      if (!drag) { return; }
      drag = null;
      document.body.classList.remove('is-resizing-chart');
      saveChartHeight();
      reportChartHeight();
    };
    resizer.addEventListener('pointerup', finish);
    resizer.addEventListener('pointercancel', finish);
    resizer.addEventListener('dblclick', resetChartHeight);

    resizer.addEventListener('keydown', function (event) {
      var card = node('chartCard');
      if (!card) { return; }
      var step = event.shiftKey ? 64 : 24;
      var height = card.getBoundingClientRect().height;
      if (event.key === 'ArrowUp') {
        applyChartHeight(height - step);
      } else if (event.key === 'ArrowDown') {
        applyChartHeight(height + step);
      } else if (event.key === 'Home') {
        resetChartHeight();
        event.preventDefault();
        return;
      } else {
        return;
      }
      event.preventDefault();
      saveChartHeight();
      reportChartHeight();
    });

    /* The cap is relative to the viewport, so a shrunken window re-bounds it. */
    window.addEventListener('resize', function () {
      if (resizer.hidden) { return; }
      var card = node('chartCard');
      if (!card || !card.style.height) { return; }
      applyChartHeight(parseInt(card.style.height, 10));
      reportChartHeight();
    });
  }

  function hideChartOpen() {
    var link = node('chartOpen');
    if (!link) { return; }
    link.hidden = true;
    link.removeAttribute('href');
  }

  function setChartOpen(jobId, artifact) {
    var link = node('chartOpen');
    if (!link) { return; }
    if (!artifact) { hideChartOpen(); return; }
    link.href = chartUrl(jobId, artifact.rel_path);
    link.hidden = false;
  }

  function setChartDownload(jobId, artifact) {
    var link = node('chartDownload');
    if (!link) { return; }
    if (!artifact) {
      link.hidden = true;
      link.removeAttribute('href');
      return;
    }
    link.href = downloadUrl(jobId, artifact.rel_path);
    link.setAttribute('download', artifact.name || '');
    link.textContent = 'Download ' + (artifact.name || 'figure');
    link.hidden = false;
  }

  function isImageArtifact(artifact) {
    return !!artifact && artifact.kind === 'image';
  }

  function isDocumentArtifact(artifact) {
    if (!artifact) { return false; }
    return artifact.kind === 'document';
  }

  function documentFormat(name) {
    return DOCUMENT_FORMATS.indexOf(String(name || '').toLowerCase()) >= 0;
  }

  function isHtmlArtifact(artifact) {
    return !!artifact && artifact.kind === 'html';
  }

  function artifactRank(artifact) {
    if (isImageArtifact(artifact)) { return 0; }
    if (isDocumentArtifact(artifact)) { return 1; }
    if (artifact.kind === 'text') { return 2; }
    return 3;
  }

  function sortArtifacts(artifacts) {
    return (artifacts || []).filter(function (artifact) {
      return artifact && (artifact.rel_path || artifact.name);
    }).sort(function (a, b) {
      var rank = artifactRank(a) - artifactRank(b);
      if (rank !== 0) { return rank; }
      var left = String(a.rel_path || a.name).toLowerCase();
      var right = String(b.rel_path || b.name).toLowerCase();
      if (left !== right) { return left < right ? -1 : 1; }
      left = String(a.rel_path || a.name);
      right = String(b.rel_path || b.name);
      return left === right ? 0 : (left < right ? -1 : 1);
    });
  }

  function imageArtifacts(artifacts) {
    return sortArtifacts(artifacts).filter(isImageArtifact);
  }

  function htmlArtifacts(artifacts) {
    return sortArtifacts(artifacts).filter(isHtmlArtifact);
  }

  function hasChartArtifacts(artifacts) {
    return imageArtifacts(artifacts).length > 0 ||
      htmlArtifacts(artifacts).length > 0;
  }

  /* The document the run just wrote, preferring the suffix the user asked for:
     a stale sheet in the run directory must not win over the new figure. */
  function documentArtifact(artifacts) {
    var documents = sortArtifacts(artifacts).filter(isDocumentArtifact);
    var suffix = '.' + String(state.renderFormat || '').toLowerCase();
    var exact = documents.filter(function (artifact) {
      var name = String(artifact.name || artifact.rel_path || '').toLowerCase();
      return name.slice(-suffix.length) === suffix;
    });
    return (exact.length ? exact : documents)[0] || null;
  }

  function artifactSizeText(size) {
    var bytes = Number(size);
    if (!isFinite(bytes) || bytes < 0) { return ''; }
    return (bytes / 1024).toFixed(1) + ' KB';
  }

  /* Every finished run has a log, warnings and all, so the Files list ends with
     one row that opens /api/job/{id}/log in a new tab. The failure and cancel
     blocks keep their own "Download full log" link; this row is added only for
     a successful run, so a run never shows the same log entry twice. */
  function runLogRow(jobId) {
    var row = document.createElement('li');
    row.className = 'file-row run-log-row';
    var link = document.createElement('a');
    link.className = 'file-link';
    link.href = jobLogUrl(jobId);
    link.setAttribute('target', '_blank');
    link.setAttribute('rel', 'noopener');
    link.textContent = 'Run log';
    row.appendChild(link);
    var kind = document.createElement('span');
    kind.className = 'file-kind';
    kind.textContent = 'text/plain';
    row.appendChild(kind);
    return row;
  }

  function appendRunLogRow(jobId) {
    var pane = node('filesPane');
    var list = node('filesList');
    if (!pane || !list || !jobId) { return; }
    if (qsa('.run-log-row', list).length) { return; }
    list.appendChild(runLogRow(jobId));
    pane.hidden = false;
  }

  function showArtifactFiles(jobId, artifacts) {
    var pane = node('filesPane');
    var list = node('filesList');
    if (!pane || !list) { return; }
    var items = sortArtifacts(artifacts);
    clearNode(list);
    if (!items.length) {
      pane.hidden = true;
      return;
    }
    items.forEach(function (artifact) {
      var row = document.createElement('li');
      row.className = 'file-row';
      var link = document.createElement('a');
      link.className = 'file-link';
      link.href = downloadUrl(jobId, artifact.rel_path);
      link.setAttribute('download', artifact.name || '');
      link.textContent = artifact.name || artifact.rel_path;
      link.title = artifact.rel_path || artifact.name || '';
      row.appendChild(link);
      var size = document.createElement('span');
      size.className = 'file-size';
      size.textContent = artifactSizeText(artifact.size);
      row.appendChild(size);
      var kind = document.createElement('span');
      kind.className = 'file-kind';
      kind.textContent = artifact.kind || 'file';
      row.appendChild(kind);
      list.appendChild(row);
    });
    pane.hidden = false;
  }

  function hideArtifactFiles() {
    var pane = node('filesPane');
    var list = node('filesList');
    if (list) { clearNode(list); }
    if (pane) { pane.hidden = true; }
  }

  function selectChartArtifact(jobId, artifact, thumb) {
    hideChartFrame();
    hideChartOpen();
    showChartImage(
      chartUrl(jobId, artifact.rel_path) + '&v=' + Date.now()
    );
    setChartDownload(jobId, artifact);
    var gallery = node('chartGallery');
    if (!gallery) { return; }
    qsa('.chart-thumb', gallery).forEach(function (button) {
      button.classList.toggle('active', button === thumb);
    });
  }

  /* The thumbnail label drops the command prefix and the .html suffix, so an
     xvg_rama run reads ``General`` instead of ``xvg_rama_General.html``. */
  function htmlThumbLabel(artifact, jobCommand) {
    var name = String(artifact.name || basenameOf(artifact.rel_path || '') || '');
    var base = name.replace(/\.html$/i, '');
    var prefix = String(jobCommand || command() || '');
    if (prefix && base.indexOf(prefix + '_') === 0) {
      base = base.slice(prefix.length + 1);
    }
    return base || name.replace(/\.html$/i, '') || 'Interactive';
  }

  function selectChartInteractive(jobId, artifact, thumb) {
    showChartFrame(jobId, artifact);
    setChartOpen(jobId, artifact);
    setChartDownload(jobId, artifact);
    var gallery = node('chartGallery');
    if (!gallery) { return; }
    qsa('.chart-thumb', gallery).forEach(function (button) {
      button.classList.toggle('active', button === thumb);
    });
  }

  function showChartHtmlArtifacts(jobId, htmls, jobCommand) {
    hideChartImage();
    hideChartDocument();
    var gallery = node('chartGallery');
    if (htmls.length === 1 || !gallery) {
      clearChartGallery();
      selectChartInteractive(jobId, htmls[0], null);
      return;
    }
    clearNode(gallery);
    htmls.forEach(function (artifact, index) {
      var thumb = document.createElement('button');
      thumb.type = 'button';
      thumb.className = 'chart-thumb chart-html-thumb' +
        (index === 0 ? ' active' : '');
      thumb.setAttribute('data-name', artifact.rel_path);
      thumb.setAttribute('aria-label', artifact.rel_path);
      thumb.textContent = htmlThumbLabel(artifact, jobCommand);
      thumb.addEventListener('click', function () {
        selectChartInteractive(jobId, artifact, thumb);
      });
      gallery.appendChild(thumb);
    });
    gallery.hidden = false;
    selectChartInteractive(jobId, htmls[0], qsa('.chart-thumb', gallery)[0]);
  }

  /* The settled run passes the artifact list; a history entry passes the whole
     job object. HTML wins over images because an interactive run writes no
     image at all. */
  function showChartArtifacts(jobId, artifacts) {
    var job = artifacts && !Array.isArray(artifacts) ? artifacts : null;
    var list = job
      ? (Array.isArray(job.artifacts) ? job.artifacts : [])
      : (artifacts || []);
    var htmls = job && Array.isArray(job.interactives)
      ? sortArtifacts(job.interactives)
      : htmlArtifacts(list);
    if (htmls.length) {
      showChartHtmlArtifacts(
        jobId, htmls, job ? String(job.command || '') : ''
      );
      return;
    }
    hideChartFrame();
    hideChartOpen();
    var images = imageArtifacts(list);
    var gallery = node('chartGallery');
    if (!images.length) {
      clearChartGallery();
      hideChartImage();
      setChartDownload(null);
      return;
    }
    if (images.length === 1) {
      clearChartGallery();
      showChartImage(
        chartUrl(jobId, images[0].rel_path) + '&v=' + Date.now()
      );
      setChartDownload(jobId, images[0]);
      return;
    }
    if (!gallery) {
      showChartImage(
        chartUrl(jobId, images[0].rel_path) + '&v=' + Date.now()
      );
      setChartDownload(jobId, images[0]);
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
        selectChartArtifact(jobId, artifact, thumb);
      });
      gallery.appendChild(thumb);
    });
    gallery.hidden = false;
    selectChartArtifact(
      jobId, images[0], qsa('.chart-thumb', gallery)[0]
    );
  }

  function clearTextOutput() {
    var output = node('textOutput');
    if (output) { output.textContent = ''; }
    var empty = node('textEmpty');
    if (empty) { empty.hidden = false; }
  }

  function showTextOutput(lines) {
    var output = node('textOutput');
    if (!output) { return; }
    output.textContent = (lines || []).join('\n');
    var empty = node('textEmpty');
    if (empty) { empty.hidden = true; }
  }

  function clearResultDisplay() {
    hideChartImage();
    hideChartDocument();
    hideChartFrame();
    hideChartOpen();
    clearChartGallery();
    setChartDownload(null);
    hideArtifactFiles();
    hideChartNotice();
    hideChartError();
    hideChartEmpty();
    clearTextOutput();
    clearSettingsChanged();
  }

  /* A plain command has no image: its result is the log tail the job printed
     (`state.lines` holds stdout and stderr merged) plus whatever files it wrote,
     which the Files pane already offers. */
  function presentTextResult(jobId, artifacts) {
    showArtifactFiles(jobId, artifacts || []);
    appendRunLogRow(jobId);
    clearSettingsChanged();
    showTextOutput(state.lines || []);
    hideChartError();
    hideChartNotice();
    setResultStatus('Run finished');
  }

  function presentResult(jobId, artifacts) {
    var list = artifacts || [];
    showArtifactFiles(jobId, list);
    clearSettingsChanged();
    if (documentFormat(state.renderFormat)) {
      clearChartGallery();
      hideChartImage();
      hideChartFrame();
      hideChartOpen();
      setChartDownload(null);
      var document = documentArtifact(list);
      if (document) {
        hideChartError();
        hideChartNotice();
        hideChartEmpty();
        showChartDocument(jobId, document);
        appendRunLogRow(jobId);
        setResultStatus('Render finished');
      } else {
        hideChartDocument();
        showChartError(
          'The render finished without a ' +
          String(state.renderFormat || '').toUpperCase() + ' file',
          state.lines, jobId
        );
        setResultStatus('Render failed');
      }
      return;
    }
    hideChartDocument();
    showChartArtifacts(jobId, list);
    if (hasChartArtifacts(list)) {
      hideChartError();
      hideChartNotice();
      appendRunLogRow(jobId);
      setResultStatus('Render finished');
    } else {
      showChartError(
        state.renderFormat === 'html'
          ? 'The render finished without an HTML figure'
          : 'The render finished without an image',
        state.lines, jobId
      );
      setResultStatus('Render failed');
    }
  }

  /* ---------- Recent runs: the history of this browser tab ---------- */

  /* GET /api/jobs is a read of the session's finished and running runs, newest
     first and at most twenty. The strip shows the last eight thumbnails, a
     failed request is silent: history must never disturb a render. */

  function recentThumbUrl(jobId) {
    return '/chart/' + encodeURIComponent(jobId);
  }

  function recentIcon() {
    var icon = document.createElement('span');
    icon.className = 'recent-icon';
    icon.textContent = '▤';
    icon.setAttribute('aria-hidden', 'true');
    return icon;
  }

  function recentItem(job) {
    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'recent-item';
    button.setAttribute('data-job-id', String(job.job_id || ''));
    var label = String(job.command || 'run') + ' — ' +
      String(job.status || 'unknown');
    button.setAttribute('aria-label', label);
    button.title = label;
    if ((job.images || []).length) {
      var thumb = document.createElement('img');
      thumb.className = 'recent-thumb';
      thumb.src = recentThumbUrl(job.job_id);
      thumb.alt = '';
      thumb.addEventListener('error', function () {
        if (thumb.parentNode) { thumb.parentNode.replaceChild(recentIcon(), thumb); }
      });
      button.appendChild(thumb);
    } else {
      button.appendChild(recentIcon());
    }
    var command = document.createElement('span');
    command.className = 'recent-command';
    command.textContent = String(job.command || 'run');
    button.appendChild(command);
    var status = document.createElement('span');
    status.className = 'recent-status';
    status.textContent = String(job.status || '');
    button.appendChild(status);
    button.addEventListener('click', function () { restoreRecent(job); });
    return button;
  }

  function renderRecent(jobs) {
    var pane = node('recentPane');
    var strip = node('recentStrip');
    if (!pane || !strip) { return; }
    clearNode(strip);
    var items = (jobs || []).slice(0, RECENT_LIMIT);
    if (!items.length) {
      pane.hidden = true;
      return;
    }
    items.forEach(function (job) { strip.appendChild(recentItem(job)); });
    pane.hidden = false;
  }

  function refreshRecent() {
    var pane = node('recentPane');
    if (!pane) { return; }
    fetch('/api/jobs').then(function (response) {
      if (!response.ok) { return null; }
      return response.json();
    }).then(function (data) {
      if (!data) { return; }
      renderRecent(Array.isArray(data.jobs) ? data.jobs : []);
    }).catch(function () {});
  }

  /* A history click restores a snapshot of that run through GET /api/job/{id}:
     a figure with its gallery, or the log plus the download list. */
  function restoreRecent(job) {
    var jobId = String((job && job.job_id) || '');
    if (!jobId) { return; }
    setResultStatus('Loading run…');
    fetch('/api/job/' + encodeURIComponent(jobId)).then(function (response) {
      if (!response.ok) { throw new Error('job request failed'); }
      return response.json();
    }).then(function (data) {
      applyRecentResult(jobId, data || {});
    }).catch(function () {
      setResultStatus('Could not restore this run');
    });
  }

  function applyRecentResult(jobId, data) {
    var artifacts = data.artifacts || [];
    var lines = data.lines || [];
    var succeeded = data.status === 'done';
    clearResultDisplay();
    showArtifactFiles(jobId, artifacts);
    if (textMode() || !hasChartArtifacts(artifacts)) {
      if (textMode()) {
        if (succeeded) { appendRunLogRow(jobId); }
        showTextOutput(lines);
      } else {
        showChartNotice(
          'This run produced no image', lines, jobId
        );
      }
      setResultStatus('Restored run');
      return;
    }
    hideChartDocument();
    hideChartEmpty();
    showChartArtifacts(jobId, artifacts);
    if (succeeded) { appendRunLogRow(jobId); }
    setResultStatus('Restored run');
  }

  /* A finished render scrolls its own result into view only when the user has
     not moved the page since Draw was pressed; the heading takes the focus so
     a screen reader starts at the figure (or the log) that just appeared. */
  function scrollSnapshot() {
    var column = node('workspace');
    return {
      window: window.scrollY || window.pageYOffset || 0,
      column: column ? column.scrollTop : 0
    };
  }

  function revealResult() {
    var start = state.renderStartScroll;
    state.renderStartScroll = null;
    var now = scrollSnapshot();
    if (start && Math.abs(now.window - start.window) > 4) { return; }
    if (start && Math.abs(now.column - start.column) > 4) { return; }
    var title = node('resultTitle');
    if (title && title.scrollIntoView) {
      try {
        title.scrollIntoView({ block: 'start', behavior: 'smooth' });
      } catch (error) {
        title.scrollIntoView();
      }
    }
    if (!title) { return; }
    try {
      title.focus({ preventScroll: true });
    } catch (error) {
      title.focus();
    }
  }

  function hasVisibleFigure() {
    var image = node('chartImg');
    var document = node('chartDocument');
    var frame = node('chartFrame');
    return !!((image && !image.hidden) || (document && !document.hidden) ||
      (frame && !frame.hidden));
  }

  function markSettingsChanged() {
    if (!hasVisibleFigure()) { return; }
    var badge = node('settingsBadge');
    if (!badge) { return; }
    badge.textContent = STALE_TEXT;
    badge.hidden = false;
  }

  function clearSettingsChanged() {
    var badge = node('settingsBadge');
    if (!badge) { return; }
    badge.hidden = true;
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
    if (state.busy || state.drawPending) { return; }
    /* A style edit is debounced, so a click can land before the sheet reaches
       the session. Flush it first: a render must never use the old style. */
    state.drawPending = true;
    flushStyleSave().then(function (saved) {
      state.drawPending = false;
      if (!saved) {
        setTab('style');
        return;
      }
      drawNow();
    }, function () {
      state.drawPending = false;
    });
  }

  function drawNow() {
    if (state.busy) { return; }
    /* The inspect route already refused these files, so the same request would
       come straight back as an error: keep the message and stop here. */
    if (drawBlocked()) {
      showPathError(inspectErrorTexts(state.inspectErrors).join('\n'));
      return;
    }
    /* The columns of a command are read from the files, so a draw on a fresh
       path must read them first; one automatic retry keeps a mid flight path
       edit from looping. */
    if (needsInspection()) {
      if (state.autoDraw) { return; }
      state.autoDraw = true;
      inspect().then(function (read) {
        state.autoDraw = false;
        if (read && !needsInspection()) { drawNow(); }
      });
      return;
    }
    var errors = validate();
    if (errors.length) {
      showErrors(errors);
      return;
    }
    if (!command() || (filesRequired() && !pathRows().length)) { return; }
    clearErrors();
    state.renderStartScroll = scrollSnapshot();
    clearResultDisplay();
    state.jobId = null;
    state.cursor = 0;
    state.lines = [];
    state.pollErrors = 0;
    var body = payload();
    state.renderFormat = body.format;
    setBusy(true);
    fetch('/api/render', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (response) {
      return response.json().catch(function () {
        return {};
      }).then(function (data) {
        return { status: response.status, data: data };
      });
    }).then(function (result) {
      if (result.status !== 200) {
        setBusy(false);
        setResultStatus('Render failed');
        if (result.data && result.data.errors && result.data.errors.length) {
          showErrors(result.data.errors);
        } else {
          showChartError(
            (result.data && result.data.error) || 'Render request failed'
          );
        }
        return;
      }
      if (!result.data || !result.data.job_id) {
        setBusy(false);
        setResultStatus('Render failed');
        showChartError('Render request failed');
        return;
      }
      state.jobId = result.data.job_id;
      var cancel = cancelButton();
      if (cancel) { cancel.disabled = false; }
      showEcho(result.data.argv);
      pollJob();
    }).catch(function () {
      setBusy(false);
      setResultStatus('Render failed');
      showChartError('Could not reach the server');
    });
  }

  function stopPolling() {
    if (!state.poll) { return; }
    window.clearTimeout(state.poll);
    state.poll = null;
  }

  function pollJob() {
    var id = state.jobId;
    if (!id) { return; }
    fetch('/api/job/' + encodeURIComponent(id) + '?since=' + state.cursor)
      .then(function (response) {
        if (!response.ok) {
          var error = new Error('Job status request failed');
          error.fatal = true;
          error.status = response.status;
          throw error;
        }
        return response.json();
      })
      .then(function (data) {
        if (id !== state.jobId) { return; }
        state.pollErrors = 0;
        if (typeof data.next === 'number') { state.cursor = data.next; }
        if (data.lines && data.lines.length) {
          var cap = textMode() ? TEXT_TAIL : LOG_TAIL;
          state.lines = state.lines.concat(data.lines).slice(-cap);
          updateOverlayFeedback();
        }
        if (data.status === 'done') {
          settle(true, id, undefined, data.artifacts, data.returncode);
          return;
        }
        if (data.status === 'failed') {
          settle(false, id, data.error, data.artifacts, data.returncode);
          return;
        }
        if (data.status === 'cancelled') {
          settleCancelled(id, data.artifacts);
          return;
        }
        state.poll = window.setTimeout(pollJob, POLL_MS);
      })
      .catch(function (error) {
        if (id !== state.jobId) { return; }
        /* A 404 or a 5xx is terminal: the run is gone or the server cannot
           answer for it any more, and retrying forever would keep Draw locked. */
        if (error && error.fatal) {
          stopPolling();
          setBusy(false);
          setResultStatus('Run unavailable');
          showChartError(UNAVAILABLE_TEXT);
          return;
        }
        state.pollErrors += 1;
        if (state.pollErrors >= MAX_POLL_ERRORS) {
          stopPolling();
          setBusy(false);
          setResultStatus('Render failed');
          showChartError('Could not read the job status', state.lines);
          return;
        }
        state.poll = window.setTimeout(pollJob, POLL_MS * 2);
      });
  }

  function settle(ok, id, error, artifacts, returncode) {
    stopPolling();
    setBusy(false);
    if (ok) {
      if (textMode()) {
        presentTextResult(id, artifacts || []);
      } else {
        presentResult(id, artifacts || []);
      }
      revealResult();
    } else {
      setResultStatus('Render failed');
      if (textMode()) { showTextOutput(state.lines || []); }
      showChartError(error || 'Render failed', state.lines, id, returncode);
      if (artifacts && artifacts.length) {
        showArtifactFiles(id, artifacts);
      } else {
        hideArtifactFiles();
      }
    }
    refreshRecent();
  }

  function settleCancelled(id, artifacts) {
    stopPolling();
    setBusy(false);
    clearChartGallery();
    hideChartImage();
    hideChartDocument();
    hideChartFrame();
    hideChartOpen();
    setChartDownload(null);
    if (artifacts && artifacts.length) {
      showArtifactFiles(id, artifacts);
    } else {
      hideArtifactFiles();
    }
    showChartNotice('Cancelled', state.lines, id);
    setResultStatus('Cancelled');
    refreshRecent();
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

  /* ``dropzone`` lists every family the command reads as a comma joined
     ``data-kind`` (``gro,ndx``); a single family keeps the old spelling. */
  function inputKinds() {
    var zone = node('dropzone');
    var raw = zone ? zone.getAttribute('data-kind') || '' : '';
    return raw.split(',').map(function (part) {
      return String(part).trim();
    }).filter(function (part) {
      return part !== '';
    });
  }

  function inputKind() {
    var kinds = inputKinds();
    return kinds.length ? kinds[0] : '';
  }

  /* A command with ``multi_file=False`` owns exactly one path row: the server
     refuses a longer list, so the page never offers a way to build one. */
  function allowsMultipleFiles() {
    var zone = node('dropzone');
    return !zone || zone.getAttribute('data-multi-file') !== '0';
  }

  /* A command with ``input_roles`` has one fixed row per role: the order is the
     contract, so the rows are labelled and neither added nor removed. */
  function roleRows() { return inputRoles(); }

  function pathRowLimit() {
    var roles = roleRows();
    if (roles.length) { return roles.length; }
    return allowsMultipleFiles() ? 0 : 1;
  }

  function applyPathRoles() {
    var roles = roleRows();
    if (!roles.length) { return; }
    var add = node('addFile');
    if (add) { add.hidden = true; }
    var rows = qsa('#pathRows .path-row');
    while (rows.length > roles.length) {
      var extra = rows[rows.length - 1];
      if (extra.parentNode) { extra.parentNode.removeChild(extra); }
      rows = qsa('#pathRows .path-row');
    }
    rows.forEach(function (row, index) {
      var role = roles[index] || '';
      var label = row.querySelector('.path-role');
      if (!label) {
        label = document.createElement('span');
        label.className = 'path-role';
        row.insertBefore(label, row.firstChild);
      }
      label.textContent = role;
      var input = row.querySelector('.path-input');
      if (input) {
        input.placeholder = role
          ? role + '.xvg'
          : 'Absolute path, or click to choose';
      }
      var remove = row.querySelector('.path-del');
      if (remove) { remove.hidden = true; }
    });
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
    /* The path rows are the source of truth of a grouped command; the group
       cards are only their visual form, so every row mutation re-renders them. */
    renderGroups();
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
    var limit = pathRowLimit();
    if (limit && qsa('.path-row', rows).length >= limit) { return null; }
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
    applyPathRoles();
    syncDropzoneState();
    return copy;
  }

  /* Rebuild the path rows from a list of values: restore and Clear both need a
     known row count, not the "fill the first empty row" logic of a drop. A
     single-file command never keeps more than one row, whatever the saved form
     of an earlier session held. */
  function resetPathRows(paths) {
    var rows = node('pathRows');
    if (!rows) { return; }
    var sample = rows.querySelector('.path-row');
    if (!sample) { return; }
    var roles = roleRows();
    var values;
    if (roles.length) {
      var given = Array.isArray(paths) ? paths : [];
      values = roles.map(function (role, index) {
        var value = given[index];
        return value === undefined || value === null ? '' : String(value);
      });
    } else {
      values = Array.isArray(paths) && paths.length ? paths : [''];
      if (!allowsMultipleFiles() && values.length > 1) {
        values = values.slice(0, 1);
      }
    }
    clearNode(rows);
    values.forEach(function (value) {
      var copy = sample.cloneNode(true);
      var input = copy.querySelector('.path-input');
      if (input) {
        input.value = value === null || value === undefined ? '' : String(value);
        input.removeAttribute('data-user-edited');
      }
      rows.appendChild(copy);
    });
    applyPathRoles();
    state.showRows = false;
    syncDropzoneState();
  }

  function removePathRow(row) {
    var rows = node('pathRows');
    if (!rows || !row) { return; }
    if (roleRows().length) { return; }
    if (rows.querySelectorAll('.path-row').length <= 1) {
      qsa('.path-input', row).forEach(function (input) { input.value = ''; });
      state.showRows = false;
    } else {
      rows.removeChild(row);
    }
    invalidateInspectVerdict();
    markFormDirty();
    syncDropzoneState();
    scheduleFormStateSave();
    scheduleInspect();
  }

  function setRowValue(index, value) {
    // A single-file command owns row 0 only: browsing from a filled form must
    // replace that file instead of quietly growing a second row.
    if (!allowsMultipleFiles()) { index = 0; }
    var roles = roleRows();
    if (roles.length) {
      index = Math.min(Math.max(index, 0), roles.length - 1);
    }
    var target = pathInputs()[index];
    if (!target) {
      var row = addPathRow('', false);
      target = row ? row.querySelector('.path-input') : null;
    }
    if (target) { target.value = value; }
    invalidateInspectVerdict();
    markFormDirty();
    syncDropzoneState();
    scheduleFormStateSave();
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
    invalidateInspectVerdict();
    var roles = roleRows();
    if (roles.length) {
      if (paths.length > roles.length) {
        showPathError('This command takes ' + roles.length + ' files');
      }
      resetPathRows(paths.slice(0, roles.length));
      markFormDirty();
      scheduleFormStateSave();
      scheduleInspect();
      return;
    }
    if (!allowsMultipleFiles()) {
      // One file means one row: keep the first path and say why the others are
      // ignored instead of letting the server refuse the extra rows later.
      if (paths.length > 1) { showPathError(SINGLE_FILE_TEXT); }
      resetPathRows([paths[0]]);
      markFormDirty();
      scheduleFormStateSave();
      scheduleInspect();
      return;
    }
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
    markFormDirty();
    syncDropzoneState();
    scheduleFormStateSave();
    scheduleInspect();
  }

  /* ---------- Group editor: one path row = one group ---------- */

  /* ``xvg_ave_bar`` reads ``-f group1 group2``, one comma joined token per row.
     The rows stay the source of truth; this editor only renders their chips and
     rewrites the row value when a group gains or loses a file. */

  function groupedInput() { return !!readFormPolicy().grouped_input; }

  function groupPaths(value) {
    return String(value === undefined || value === null ? '' : value)
      .split(',')
      .map(function (part) { return part.trim(); })
      .filter(function (part) { return part !== ''; });
  }

  /* Appending is a set union inside one group: a file already in the group keeps
     its place instead of being listed twice. Other groups are untouched. */
  function appendGroupPaths(value, paths) {
    var current = groupPaths(value);
    (paths || []).forEach(function (path) {
      var text = String(path === undefined || path === null ? '' : path).trim();
      if (!text || current.indexOf(text) >= 0) { return; }
      current.push(text);
    });
    return current.join(',');
  }

  function removeGroupPath(value, path) {
    var target = String(path === undefined || path === null ? '' : path).trim();
    return groupPaths(value).filter(function (item) {
      return item !== target;
    }).join(',');
  }

  /* Empty rows are groups the user has not filled yet: they are rendered, but
     ``pathRows()`` drops them before inspect and submit. */
  function groupRowValues() {
    return pathInputs().map(function (input) {
      return String(input.value || '').trim();
    });
  }

  function fileCountText(count) {
    return count + (count === 1 ? ' file' : ' files');
  }

  function groupChip(index, path) {
    var chip = document.createElement('span');
    chip.className = 'group-chip';
    chip.title = path;
    var name = document.createElement('span');
    name.className = 'group-chip-name';
    name.textContent = basenameOf(path);
    var remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'group-chip-remove';
    remove.setAttribute('data-group-index', String(index));
    remove.setAttribute('data-file-path', path);
    remove.setAttribute('aria-label', 'Remove ' + basenameOf(path));
    remove.textContent = '✕';
    chip.appendChild(name);
    chip.appendChild(remove);
    return chip;
  }

  function groupCard(index, value) {
    var paths = groupPaths(value);
    var card = document.createElement('div');
    card.className = 'group-card';
    card.setAttribute('data-group-index', String(index));
    /* The whole card is a second `Add files` target: padding, header and the
       blank chip area all open this group's picker. List semantics would not
       announce that affordance, so the card exposes button semantics and the
       keyboard handler in `initGroupEditor` mirrors the click. */
    card.setAttribute('role', 'button');
    card.setAttribute('tabindex', '0');
    card.setAttribute('aria-label', 'Group ' + (index + 1) + ': add files');

    var head = document.createElement('div');
    head.className = 'group-head';
    var title = document.createElement('span');
    title.className = 'group-title';
    title.textContent = 'Group ' + (index + 1);
    var count = document.createElement('span');
    count.className = 'group-count';
    count.textContent = fileCountText(paths.length);
    var removeGroup = document.createElement('button');
    removeGroup.type = 'button';
    removeGroup.className = 'btn btn-ghost btn-sm group-remove';
    removeGroup.setAttribute('data-group-index', String(index));
    removeGroup.textContent = 'Remove group';
    head.appendChild(title);
    head.appendChild(count);
    head.appendChild(removeGroup);
    card.appendChild(head);

    var chips = document.createElement('div');
    chips.className = 'group-chips';
    paths.forEach(function (path) {
      chips.appendChild(groupChip(index, path));
    });
    if (!paths.length) {
      var empty = document.createElement('span');
      empty.className = 'group-empty';
      empty.textContent = 'Drop .xvg files here, or click to add';
      chips.appendChild(empty);
    }
    card.appendChild(chips);

    var add = document.createElement('button');
    add.type = 'button';
    add.className = 'btn btn-sm group-add-files';
    add.setAttribute('data-group-index', String(index));
    add.textContent = '+ Add files';
    card.appendChild(add);
    return card;
  }

  function renderGroups() {
    var list = node('groupList');
    if (!list) { return; }
    clearNode(list);
    groupRowValues().forEach(function (value, index) {
      list.appendChild(groupCard(index, value));
    });
  }

  function groupChanged() {
    invalidateInspectVerdict();
    syncLegendsFromFiles();
    markFormDirty();
    state.showRows = true;
    syncDropzoneState();
    scheduleFormStateSave();
    scheduleInspect();
  }

  function appendFilesToGroup(index, paths) {
    var input = pathInputs()[index];
    if (!input) { return false; }
    var before = String(input.value).trim();
    var next = appendGroupPaths(before, paths);
    if (next === before) { return true; }
    input.value = next;
    groupChanged();
    return true;
  }

  function removeGroupFile(index, path) {
    var input = pathInputs()[index];
    if (!input) { return; }
    input.value = removeGroupPath(input.value, path);
    groupChanged();
  }

  function addGroup(paths) {
    var row = addPathRow('', false);
    if (!row) { return null; }
    var input = row.querySelector('.path-input');
    if (input && paths && paths.length) {
      input.value = appendGroupPaths('', paths);
    }
    groupChanged();
    return row;
  }

  /* The last group is emptied instead of removed: the editor always keeps one
     row, so the user never loses the input area. */
  function removeGroup(index) {
    var inputs = pathInputs();
    if (!inputs[index]) { return; }
    if (inputs.length <= 1) {
      inputs[0].value = '';
    } else {
      var row = closest(inputs[index], '.path-row');
      if (row && row.parentNode) { row.parentNode.removeChild(row); }
    }
    groupChanged();
  }

  function browseGroupFiles(index) {
    browsePick(index, 'group');
  }

  function showPathError(message) {
    var slot = node('pathError');
    if (!slot) { return; }
    slot.textContent = message || '';
    slot.hidden = false;
    setInvalid(pathInputs(), true);
  }

  function clearPathError() {
    var slot = node('pathError');
    if (!slot) { return; }
    slot.textContent = '';
    slot.hidden = true;
    setInvalid(pathInputs(), false);
  }

  /* Inspect reports two kinds of notes. An ``error`` means the selection cannot
     render (wrong column count, incompatible xpm pair): it is printed in the
     file area and locks Draw until the paths change. A ``warning`` is a
     consistency note (energy files of different lengths) and never blocks. */
  function inspectErrorTexts(errors) {
    return (errors || []).map(inspectErrorText).filter(function (text) {
      return text;
    });
  }

  function warningText(warning) {
    var message = String((warning && warning.message) || '');
    if (!message) { return ''; }
    var path = String(
      (warning && (warning.path || warning.name)) || ''
    );
    var label = path ? basenameOf(path) : '';
    if (label && message.indexOf(label) !== 0) {
      return label + ': ' + message;
    }
    return message;
  }

  function showPathWarnings(warnings) {
    var slot = node('pathWarnings');
    if (!slot) { return; }
    var lines = (warnings || []).map(warningText).filter(function (text) {
      return text;
    });
    slot.textContent = lines.join('\n');
    slot.hidden = !lines.length;
  }

  /* The shared-column warning belongs next to the column list it describes, not
     in the file area. It is a consistency note: the form still draws. */
  function columnWarningText(warning) {
    var message = String((warning && warning.message) || '');
    return message.indexOf(COLUMN_MISMATCH_MARKER) >= 0 ? message : '';
  }

  function showColumnWarning(warnings) {
    var slot = node('columnsWarning');
    if (!slot) { return; }
    var lines = (warnings || []).map(columnWarningText).filter(function (text) {
      return text;
    });
    slot.textContent = lines.join('\n');
    slot.hidden = !lines.length;
  }

  function clearColumnWarning() {
    showColumnWarning([]);
  }

  function showMixedColumnHint(tooltip) {
    var hint = node('columnsMixedHint');
    if (!hint) { return; }
    hint.textContent = 'This column is disabled: ' +
      (tooltip || 'its name differs between files') + '.';
    hint.hidden = false;
  }

  function clearMixedColumnHint() {
    var hint = node('columnsMixedHint');
    if (!hint) { return; }
    hint.textContent = '';
    hint.hidden = true;
  }

  function clearPathWarnings() {
    var slot = node('pathWarnings');
    if (!slot) { return; }
    slot.textContent = '';
    slot.hidden = true;
  }

  function invalidateInspectVerdict() {
    resetInspectData();
    clearPathError();
  }

  function resetInspectData() {
    state.inspectErrors = [];
    state.inspectWarnings = [];
    state.ndxGroups = [];
    showDatShape(null);
    clearPathWarnings();
    clearColumnWarning();
    clearMixedColumnHint();
    updateDrawAvailability();
    applyNdxPolicy();
  }

  /* The dssp columns field names one label per matrix residue. inspect reports
     the residue count of the chosen .dat, so the hint can show the exact
     end-exclusive range the CLI expects without the browser expanding it. */
  function showDatShape(data) {
    var hint = node('datShapeHint');
    if (!hint) { return; }
    var shape = data && data.dat_shape;
    var residues = shape ? parseInt(shape.residues, 10) : 0;
    if (!residues) {
      hint.textContent = '';
      hint.hidden = true;
      return;
    }
    hint.textContent = residues + ' residues — e.g. 1-' + (residues + 1);
    hint.hidden = false;
  }

  function showInspectStatus(data) {
    state.inspectErrors = Array.isArray(data.errors) ? data.errors : [];
    state.inspectWarnings = Array.isArray(data.warnings) ? data.warnings : [];
    state.ndxGroups = Array.isArray(data.ndx_groups) ? data.ndx_groups : [];
    var errors = inspectErrorTexts(state.inspectErrors);
    if (errors.length) {
      showPathError(errors.join('\n'));
    } else {
      clearPathError();
    }
    showPathWarnings(state.inspectWarnings.filter(function (warning) {
      return !columnWarningText(warning);
    }));
    showColumnWarning(state.inspectWarnings);
    updateDrawAvailability();
  }

  function clearColumnsError() {
    qsa('[data-error-for="columns"]').forEach(function (slot) {
      slot.textContent = '';
      slot.hidden = true;
    });
    setInvalid(qsa('#columnsBody input, #columnsBody select'), false);
    var field = qs('#params .field[data-param="columns"]');
    setInvalid(field ? qsa('input, select, textarea', field) : [], false);
  }

  /* ---------- Form state: sessionStorage per command, restored on return ---------- */

  /* Paths and parameter values are kept per command name so hopping between the
     commands does not lose the form. Restoring sets values only: it never
     draws, and a debounced inspect still has to read the columns of the files. */

  function storage() {
    try {
      return window.sessionStorage || null;
    } catch (error) {
      return null;
    }
  }

  function readStorage(key) {
    var store = storage();
    if (!store) { return null; }
    try {
      return store.getItem(key);
    } catch (error) {
      return null;
    }
  }

  function writeStorage(key, value) {
    var store = storage();
    if (!store) { return; }
    try {
      store.setItem(key, value);
    } catch (error) {
      /* A full or disabled store must not break the workbench. */
    }
  }

  function removeStorage(key) {
    var store = storage();
    if (!store) { return; }
    try {
      store.removeItem(key);
    } catch (error) {
      /* Same: the in-memory form is still reset below. */
    }
  }

  function formStorageKey() {
    return FORM_STORAGE_PREFIX + command();
  }

  function collectFormState() {
    var data = {
      paths: pathRows(),
      fields: {},
      multi: {},
      /* Which fields the user actually typed into. A value the page filled from
         the file header is not a user decision, and pinning it would freeze the
         labels on the first file for the rest of the session. */
      edited: [],
      hideLegend: false,
      engine: currentEngine()
    };
    qsa('#params .field').forEach(function (field) {
      var name = field.getAttribute('data-param');
      if (!name) { return; }
      if (field.getAttribute('data-user-edited') === '1') {
        data.edited.push(name);
      }
      var multi = qsa('[data-multi]', field);
      if (multi.length) {
        data.multi[name] = multi.map(function (input) {
          return String(input.value);
        });
        return;
      }
      var first = field.querySelector('[name]');
      if (!first) { return; }
      if (first.type === 'checkbox') {
        data.fields[name] = !!first.checked;
        return;
      }
      if (first.type === 'radio') {
        var checked = qsa('input[type="radio"]', field).filter(function (radio) {
          return radio.checked;
        })[0];
        data.fields[name] = checked ? String(checked.value) : '';
        return;
      }
      data.fields[name] = String(first.value);
    });
    var hide = node('hideLegend');
    data.hideLegend = !!(hide && hide.checked);
    return data;
  }

  function scheduleFormStateSave() {
    if (state.stateSaveTimer) { window.clearTimeout(state.stateSaveTimer); }
    state.stateSaveTimer = window.setTimeout(function () {
      state.stateSaveTimer = null;
      saveFormState();
    }, STATE_SAVE_DEBOUNCE_MS);
  }

  function saveFormState() {
    if (state.formCleared) { return; }
    var name = command();
    if (!name) { return; }
    writeStorage(FORM_STORAGE_PREFIX + name, JSON.stringify(collectFormState()));
  }

  function flushFormState() {
    if (state.stateSaveTimer) {
      window.clearTimeout(state.stateSaveTimer);
      state.stateSaveTimer = null;
    }
    saveFormState();
  }

  function markFormDirty() {
    state.formCleared = false;
  }

  function restoreFormState() {
    var raw = readStorage(formStorageKey());
    if (!raw) { return false; }
    var data;
    try {
      data = JSON.parse(raw);
    } catch (error) {
      return false;
    }
    if (!data || typeof data !== 'object') { return false; }
    /* An old snapshot has no engine: the page starts on the server default. */
    applyEngineSelection(
      data.engine === undefined
        ? readFormPolicy().default_engine
        : data.engine
    );
    resetPathRows(Array.isArray(data.paths) ? data.paths : []);
    var fields = data.fields && typeof data.fields === 'object' ? data.fields : {};
    applyFormValues(
      fields,
      data.multi && typeof data.multi === 'object' ? data.multi : {},
      false
    );
    /* Only a field the user typed may hold its value against the file that is
       loaded next. A snapshot from before this list existed carries no record,
       so it pins nothing and a card already frozen heals on the next visit. */
    (Array.isArray(data.edited) ? data.edited : []).forEach(function (name) {
      var field = fieldByParam(name);
      if (field) { markFieldEdited(field); }
    });
    syncMappedChoices(true);
    applyMappedChoiceValues(fields);
    applyHideLegend(!!data.hideLegend);
    syncLegendInputs();
    scheduleInspect();
    return true;
  }

  function applyFormValues(fields, multi, markEdited) {
    Object.keys(fields).forEach(function (name) {
      var field = fieldByParam(name);
      if (!field) { return; }
      var first = field.querySelector('[name]');
      if (!first) { return; }
      var value = fields[name];
      if (first.type === 'checkbox') {
        first.checked = !!value;
      } else if (first.type === 'radio') {
        qsa('input[type="radio"]', field).forEach(function (radio) {
          radio.checked = String(radio.value) === String(value);
        });
      } else if (first.tagName === 'SELECT') {
        var text = value === null || value === undefined ? '' : String(value);
        var known = qsa('option', first).some(function (option) {
          return option.value === text;
        });
        first.value = known ? text : '';
      } else {
        first.value = value === null || value === undefined ? '' : String(value);
      }
      if (markEdited) { markFieldEdited(field); }
    });
    Object.keys(multi).forEach(function (name) {
      var field = fieldByParam(name);
      if (!field) { return; }
      var host = field.querySelector('.rows');
      var sample = host ? host.querySelector('.row') : null;
      if (!host || !sample) { return; }
      var values = Array.isArray(multi[name]) ? multi[name].slice() : [''];
      if (!values.length) { values = ['']; }
      clearNode(host);
      values.forEach(function (value) {
        var row = cloneMultiRow(sample);
        var input = row.querySelector('input');
        if (input) {
          input.value = value === null || value === undefined
            ? ''
            : String(value);
        }
        host.appendChild(row);
      });
      if (markEdited) { markFieldEdited(field); }
    });
  }

  function applyHideLegend(checked) {
    var box = node('hideLegend');
    if (box) { box.checked = !!checked; }
  }

  function clearFormState() {
    removeStorage(formStorageKey());
    if (state.stateSaveTimer) {
      window.clearTimeout(state.stateSaveTimer);
      state.stateSaveTimer = null;
    }
    state.formCleared = true;
    state.columnSelection = {};
    state.columnsUserEdited = false;
    if (baselineForm) {
      resetPathRows(baselineForm.paths || []);
      applyFormValues(
        baselineForm.fields || {},
        baselineForm.multi || {},
        false
      );
      applyHideLegend(!!baselineForm.hideLegend);
    } else {
      resetPathRows([]);
    }
    syncMappedChoices(true);
    applyMappedChoiceValues(baselineForm ? baselineForm.fields || {} : {});
    qsa('#params [data-user-edited]').forEach(function (element) {
      element.removeAttribute('data-user-edited');
    });
    clearErrors();
    invalidateInspectVerdict();
    syncModeFields();
    applyNdxPolicy();
    syncLegendInputs();
    syncCmapPreview();
    syncDropzoneState();
    scheduleInspect();
    markSettingsChanged();
  }

  function restoreFormat() {
    var stored = readStorage(FORMAT_STORAGE_KEY);
    if (!stored) { return; }
    var value = String(stored).toLowerCase();
    if (allowedFormats().indexOf(value) < 0) { return; }
    var select = node('formatSelect');
    if (select) { select.value = value; }
  }

  function saveFormat() {
    writeStorage(FORMAT_STORAGE_KEY, formatValue());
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
    var filesChanged = signature !== state.inspectedSignature;
    var seq = state.inspectSeq + 1;
    state.inspectSeq = seq;
    if (!files.length) {
      /* The form no longer describes any file, so the file derived lists must
         not keep the legend of the file that was just removed. */
      resetFileDerivedFields();
      resetColumns();
      pruneColumnSelection([]);
      state.inspectedSignature = '';
      invalidateInspectVerdict();
      return Promise.resolve(false);
    }
    setColumnsMessage('Reading columns…');
    return postJson('/api/inspect', { command: command(), files: files })
      .then(function (result) {
        if (seq !== state.inspectSeq) { return false; }
        if (!result.ok) {
          dropColumns();
          showPathError('Could not read file columns');
          resetInspectData();
          return false;
        }
        var data = result.data || {};
        captureColumnSelection();
        state.columnsMode = data.columns_mode || 'none';
        state.columnsFiles = data.files || [];
        pruneColumnSelection(state.columnsFiles);
        renderColumns(data);
        /* The legends describe the files, so a new file list makes the old
           values meaningless: drop them (and their "user edited" pin) before
           the defaults of the new files land. A column edit inside the same
           file list does not change the signature, so its legends survive. */
        if (filesChanged) { resetFileDerivedFields(); }
        applyDefaults(data.defaults || {});
        if (state.columnsMode === 'xy') { syncScatterLabels(); }
        else if (state.columnsUserEdited) {
          /* A user ticked columns before this inspect: the cached selection is
             back on screen, so the legends have to describe it again. On a
             fresh page the inspected defaults stay untouched. */
          syncColumnDependentFields();
        }
        /* Column linkage is a user action now: applyDefaults already carries
           the legends inspect derived (suffix included). */
        state.inspectedSignature = signature;
        clearColumnsError();
        showInspectStatus(data);
        showDatShape(data);
        syncModeFields();
        applyNdxPolicy();
        return true;
      })
      .catch(function () {
        if (seq !== state.inspectSeq) { return false; }
        dropColumns();
        showPathError('Could not read file columns');
        resetInspectData();
        return false;
      });
  }

  function inspectErrorText(error) {
    var first = Array.isArray(error) ? error[0] : error;
    if (!first) { return 'Could not read a file'; }
    var name = String(first.name || first.path || 'file');
    var message = String(first.message || 'Could not read this file');
    // A grouped row error already names the row ("a.xvg,b.xvg: file not found:
    // …"), so prefixing it again would print the row twice.
    if (name && message.indexOf(name + ':') === 0) { return message; }
    return basenameOf(name) + ': ' + message;
  }

  function resetColumns() {
    state.columnsMode = 'none';
    state.columnsFiles = [];
    var body = node('columnsBody');
    if (body) { clearNode(body); }
    clearColumnsError();
    clearColumnWarning();
    clearMixedColumnHint();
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
    clearColumnWarning();
    clearMixedColumnHint();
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
    clearMixedColumnHint();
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
    if (shared) {
      renderSharedColumns(body, data, files);
      return;
    }
    files.forEach(function (file, groupIndex) {
      if (!file) { return; }
      var selected = columnSelectionFor(file, defaultColumnToken(data, groupIndex));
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

  /* One ``-c`` list applies to every file of every group, so the panel must not
     pretend a column of the first file describes the others. /api/inspect sends
     the unified model; an older payload falls back to files[0], and a column
     that is missing from a file or named differently there is disabled rather
     than silently plotted as the same quantity. */
  var SHARED_COLUMNS_NOTE = 'One list for every file of every group. Selected columns become the bar categories; the groups become the legend.';
  var COLUMN_MISMATCH_MARKER = 'do not share the same column headers';

  function sharedColumnEntries(data, files) {
    if (Array.isArray(data.shared_columns)) { return data.shared_columns; }
    var file = files && files[0];
    return ((file && file.columns) || []).map(function (column) {
      return {
        index: column.index,
        label: columnName(column),
        present_in: 1,
        total: 1,
        consistent: true,
        labels: null,
        files: file ? [fileDisplayName(file)] : [],
        selected: !!column.selected
      };
    });
  }

  function renderSharedColumns(body, data, files) {
    var columns = sharedColumnEntries(data, files);
    if (!columns.length) {
      body.appendChild(textLine('column-empty', 'No columns available'));
      return;
    }
    body.appendChild(textLine('columns-note', SHARED_COLUMNS_NOTE));
    var group = document.createElement('div');
    group.className = 'columns-group';
    group.setAttribute('data-shared-group', '1');
    var list = document.createElement('div');
    list.className = 'columns-list';
    var selected = columnSelectionFor(files[0] || null, defaultColumnToken(data, 0));
    columns.forEach(function (column) {
      var total = parseInt(column.total, 10);
      if (!isFinite(total) || total < 1) { total = 1; }
      var present = parseInt(column.present_in, 10);
      if (!isFinite(present)) { present = total; }
      var compatible = column.consistent !== false && present >= total;
      var checked = compatible && (selected
        ? !!selected[column.index]
        : !!column.selected);
      list.appendChild(sharedColumnCheck(column, checked, compatible, present, total));
    });
    group.appendChild(list);
    body.appendChild(group);
  }

  function sharedColumnCheck(column, checked, compatible, present, total) {
    var label = document.createElement('label');
    label.className = 'column-check' + (compatible ? '' : ' column-mixed');
    label.title = sharedColumnTooltip(column);
    var input = document.createElement('input');
    input.type = 'checkbox';
    input.checked = !!checked;
    input.disabled = !compatible;
    input.setAttribute('data-column-index', String(column.index));
    input.setAttribute('data-column-label', columnName(column));
    if (!compatible) { input.setAttribute('data-column-mixed', '1'); }
    var text = document.createElement('span');
    text.className = 'column-label';
    text.textContent = '#' + column.index + ' \u00b7 ' + columnName(column);
    label.appendChild(input);
    label.appendChild(text);
    var count = document.createElement('span');
    count.className = 'column-count mono';
    count.textContent = '(' + present + '/' + total + ' files)';
    label.appendChild(count);
    return label;
  }

  function sharedColumnTooltip(column) {
    var labels = column && column.labels;
    var pairs = [];
    if (labels && typeof labels === 'object') {
      Object.keys(labels).forEach(function (name) {
        pairs.push(name + ': ' + labels[name]);
      });
    }
    if (pairs.length) { return pairs.join(' / '); }
    var files = (column && column.files) || [];
    if (files.length) { return files.join(', ') + ': ' + columnName(column); }
    return columnName(column);
  }

  /* A scatter draws one X / Y / Color selection per file: DIT reads -c as one
     list per input file and refuses a count mismatch. Each group is titled with
     the file name so the rows stay distinguishable, and no DOM id is reused
     across groups: the selects carry a role class and their file index. */
  function renderXyColumns(body, data, files) {
    files.forEach(function (file, fileIndex) {
      if (!file) { return; }
      var group = document.createElement('div');
      group.className = 'columns-group';
      group.setAttribute('data-file-index', String(fileIndex));
      var title = document.createElement('p');
      title.className = 'columns-group-title';
      title.textContent = fileDisplayName(file);
      title.title = file.path || title.textContent;
      group.appendChild(title);
      var columns = file.columns || [];
      if (!columns.length) {
        group.appendChild(textLine('column-empty', 'No columns available'));
        body.appendChild(group);
        return;
      }
      /* /api/inspect reports one token row per file, so every group starts from
         its own default. A missing token falls back to the column count of that
         same file only: borrowing another file's pair would silently plot the
         wrong columns. A file with the x column and one data column uses 0,1. */
      var tokens = indexList(defaultColumnToken(data, fileIndex));
      if (!tokens.length && columns.length === 2) { tokens = [0, 1]; }
      if (!tokens.length && columns.length > 2) { tokens = [1, 2]; }
      var wraps = document.createElement('div');
      wraps.className = 'columns-selects';
      wraps.appendChild(selectRow(fileIndex, 'x', 'X column', columns, false, tokens[0], false));
      wraps.appendChild(selectRow(fileIndex, 'y', 'Y column', columns, false, tokens[1], false));
      wraps.appendChild(selectRow(fileIndex, 'color', 'Color column (optional)', columns, false, tokens[2], true));
      group.appendChild(wraps);
      body.appendChild(group);
    });
  }

  /* Picking an x/y/color column changes which quantity the axis shows, so the
     axis labels follow the selection of the first group (one figure shares one
     set of axis labels) until the user types their own. */
  function syncScatterLabels() {
    var group = qs('#columnsBody .columns-group');
    if (!group) { return; }
    var files = state.columnsFiles || [];
    var fileIndex = parseInt(group.getAttribute('data-file-index') || '0', 10);
    var file = files[fileIndex] || files[0] || null;
    var columns = (file && file.columns) || [];
    var byIndex = {};
    columns.forEach(function (column) { byIndex[String(column.index)] = columnName(column); });
    [[qs('.col-x', group), 'xlabel'], [qs('.col-y', group), 'ylabel'], [qs('.col-color', group), 'zlabel']].forEach(function (pair) {
      var select = pair[0];
      if (!select) { return; }
      var field = qs('#params .field[data-param="' + pair[1] + '"]');
      if (!field || fieldHasUserEdit(field)) { return; }
      var input = field.querySelector('input[name]');
      if (!input) { return; }
      input.value = select.value === '' ? '' : (byIndex[select.value] || '');
    });
  }

  function selectRow(fileIndex, role, labelText, columns, withTime, token, optional) {
    var row = document.createElement('div');
    row.className = 'columns-select-row';
    var label = document.createElement('label');
    label.className = 'columns-select-label';
    label.textContent = labelText;
    row.appendChild(label);
    var select = document.createElement('select');
    select.className = 'column-select col-' + role;
    select.setAttribute('data-column-select', role);
    select.setAttribute('data-file-index', String(fileIndex));
    select.setAttribute('aria-label', labelText + ' for file ' + (fileIndex + 1));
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
    input.setAttribute('data-column-label', columnName(column));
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

  /* The inspected column list is rebuilt whenever a file is added, so the
     ticked boxes are cached per file path and put back afterwards. A file that
     left the list loses its cache: a later file of the same name must not
     inherit the old ticks. */
  function captureColumnSelection() {
    if (state.columnsMode !== 'series') { return; }
    var panel = node('columnsPanel');
    if (!panel) { return; }
    var groups = qsa('.columns-group', panel);
    if (!groups.length) { return; }
    var shared = panel.getAttribute('data-shared') === '1';
    var files = state.columnsFiles || [];
    groups.forEach(function (group, index) {
      var file = shared ? files[0] : files[index];
      if (!file || !file.path) { return; }
      state.columnSelection[String(file.path)] = checkedColumnIndices(group);
    });
  }

  function pruneColumnSelection(files) {
    var keep = {};
    (files || []).forEach(function (file) {
      if (file && file.path) { keep[String(file.path)] = true; }
    });
    Object.keys(state.columnSelection).forEach(function (key) {
      if (!keep[key]) { delete state.columnSelection[key]; }
    });
  }

  function cacheColumnSelection(target) {
    var group = closest(target, '.columns-group');
    var panel = node('columnsPanel');
    if (!group || !panel) { return; }
    var groups = qsa('.columns-group', panel);
    var index = groups.indexOf(group);
    if (index < 0) { return; }
    var shared = panel.getAttribute('data-shared') === '1';
    var files = state.columnsFiles || [];
    var file = shared ? files[0] : files[index];
    if (!file || !file.path) { return; }
    state.columnSelection[String(file.path)] = checkedColumnIndices(group);
  }

  function columnSelectionFor(file, token) {
    var key = file && file.path ? String(file.path) : '';
    if (key && Object.prototype.hasOwnProperty.call(state.columnSelection, key)) {
      var selected = {};
      state.columnSelection[key].forEach(function (index) {
        selected[index] = true;
      });
      return selected;
    }
    return token ? indexSet(token) : null;
  }

  function columnsPayload() {
    var mode = state.columnsMode;
    if (!mode || mode === 'none') { return null; }
    if (mode === 'xy') {
      var body = node('columnsBody');
      if (!body) { return null; }
      var groups = qsa('.columns-group', body);
      if (!groups.length) { return null; }
      var rows = [];
      groups.forEach(function (group) {
        var x = qs('.col-x', group);
        var y = qs('.col-y', group);
        var z = qs('.col-color', group);
        if (!x || !y || x.value === '' || y.value === '') {
          rows.push('');
          return;
        }
        var parts = [x.value, y.value];
        if (z && z.value !== '') { parts.push(z.value); }
        rows.push(parts.join(','));
      });
      return rows.length ? rows : null;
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

  /* The legends are read off the inspected files, so a new file list makes
     their old values stale. Clearing the values and the edit pins together is
     what lets applyDefaults install the defaults of the new files. Title and
     axis labels are wording the user owns, so they are never reset here. */
  function resetFileDerivedFields() {
    ['legends', 'additional_list'].forEach(function (name) {
      var field = fieldByParam(name);
      if (!field) { return; }
      field.removeAttribute('data-user-edited');
      qsa('[data-user-edited]', field).forEach(function (element) {
        element.removeAttribute('data-user-edited');
      });
      var host = field.querySelector('.rows');
      var rows = host ? qsa('.row', host) : [];
      if (host && rows.length) {
        /* One empty row is what a file without legend defaults shows; a new
           default list grows it again in setMultiDefault. */
        while (rows.length > 1) {
          host.removeChild(rows[rows.length - 1]);
          rows = qsa('.row', host);
        }
        rows.forEach(function (row) {
          qsa('input', row).forEach(function (input) { input.value = ''; });
        });
        return;
      }
      var input = field.querySelector('[name]');
      if (input) { input.value = ''; }
    });
  }

  function setMultiDefault(field, value) {
    var items = Array.isArray(value) ? value : [value];
    items = items.filter(function (item) {
      return item !== null && item !== undefined;
    }).map(function (item) {
      return String(item);
    });
    var host = field.querySelector('.rows');
    if (!host) { return; }
    var sample = host.querySelector('.row');
    if (!sample) { return; }
    var rows = qsa('.row', host);
    if (!items.length) {
      /* An empty default list means "no legends for this selection": the
         values go away and the list shrinks back to its single empty row. */
      while (rows.length > 1) {
        host.removeChild(rows[rows.length - 1]);
        rows = qsa('.row', host);
      }
      if (!rows.length) { host.appendChild(cloneMultiRow(sample)); }
      rows.forEach(function (row) {
        qsa('input', row).forEach(function (input) { input.value = ''; });
      });
      return;
    }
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
    browsePick(rowIndex, 'row');
  }

  /* ``mode`` is ``row`` for the old "fill the rows" pick, ``group`` to append
     every chosen file to one group, and ``new`` to put them all into a new one. */
  function browsePick(rowIndex, mode) {
    if (browseMode() === 'server') {
      openFilepick(rowIndex, mode);
      return;
    }
    pickNative(rowIndex, mode);
  }

  function browseAll() {
    if (groupedInput()) {
      browsePick(null, 'new');
      return;
    }
    browse(allowsMultipleFiles() ? emptyRowIndex() : 0);
  }

  function addFiles() {
    if (groupedInput()) {
      browsePick(null, 'new');
      return;
    }
    browse(appendIndex());
  }

  function pickNative(rowIndex, mode) {
    clearPathError();
    postJson('/api/pick', { kind: inputKinds().join(',') }).then(function (result) {
      if (!result.ok) { throw new Error('pick failed'); }
      var path = result.data && result.data.path
        ? String(result.data.path)
        : '';
      if (!path) { return; }
      if (mode === 'group') {
        appendFilesToGroup(rowIndex, [path]);
        return;
      }
      if (mode === 'new') {
        addGroup([path]);
        return;
      }
      setRowValue(rowIndex, path);
    }).catch(function () {
      showPathError('Could not open the system file dialog. Enter the path manually');
    });
  }

  /* ---------- Server file browser: directory navigation + multi select ---------- */

  var filepick = {
    rowIndex: 0,
    mode: 'row',
    paths: [],
    current: '',
    parent: '',
    loading: false,
    opener: null
  };

  function openFilepick(rowIndex, mode) {
    var modal = node('filepickModal');
    if (!modal) { return; }
    filepick.rowIndex = rowIndex;
    filepick.mode = mode || 'row';
    filepick.paths = [];
    filepick.opener = document.activeElement;
    clearFilepickError();
    var title = node('filepickTitle');
    if (title) {
      var label = inputKinds().map(function (kind) {
        return '.' + kind;
      }).join(' / ');
      title.textContent = label ? 'Choose ' + label + ' files' : 'Choose files';
    }
    modal.hidden = false;
    var close = node('filepickClose');
    if (close) { close.focus(); }
    syncFilepick();
    /* An empty path on the first open asks the server for the directory the user
       browsed last (the browse start the very first time); later opens reuse the
       current folder of this page. */
    loadDir(filepick.current || '');
  }

  function closeFilepick() {
    var modal = node('filepickModal');
    if (!modal) { return; }
    modal.hidden = true;
    clearFilepickError();
    showFilepickNote('');
    /* Escape, Cancel and the backdrop all return the caret to the button that
       opened the picker, so the keyboard flow continues where it stopped. */
    var opener = filepick.opener;
    filepick.opener = null;
    filepick.mode = 'row';
    if (opener && opener.focus) {
      try {
        opener.focus();
      } catch (error) {
      }
    }
  }

  function loadDir(path) {
    if (filepick.loading) { return; }
    filepick.loading = true;
    clearFilepickError();
    showFilepickNote('');
    setFilepickListMessage('Loading…');
    syncFilepick();
    var url = '/api/list?path=' + encodeURIComponent(path || '') +
      '&kind=' + encodeURIComponent(inputKinds().join(','));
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
    var kinds = inputKinds().map(function (kind) {
      return String(kind).toLowerCase();
    }).filter(function (kind) {
      return kind !== '';
    });
    if (!kinds.length) { return true; }
    var text = String(name || '').toLowerCase();
    return kinds.some(function (kind) {
      return text.slice(-(kind.length + 1)) === '.' + kind;
    });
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
    var mode = filepick.mode;
    closeFilepick();
    if (mode === 'group') {
      appendFilesToGroup(start, paths);
      return;
    }
    if (mode === 'new') {
      addGroup(paths);
      return;
    }
    fillPaths(paths, start);
  }

  /* Tab stays inside the open dialog: the browser's own focus order must not
     reach the page behind the modal. */
  function filepickFocusables() {
    var modal = node('filepickModal');
    if (!modal) { return []; }
    return qsa('button, input, select, textarea, a[href]', modal).filter(
      function (control) {
        return !control.disabled && control.tabIndex >= 0 &&
          control.getClientRects().length > 0;
      }
    );
  }

  function trapFilepickFocus(event) {
    var modal = node('filepickModal');
    if (!modal || modal.hidden) { return; }
    var controls = filepickFocusables();
    if (!controls.length) {
      event.preventDefault();
      return;
    }
    var first = controls[0];
    var last = controls[controls.length - 1];
    var active = document.activeElement;
    if (event.shiftKey) {
      if (active === first || !modal.contains(active)) {
        event.preventDefault();
        last.focus();
      }
      return;
    }
    if (active === last || !modal.contains(active)) {
      event.preventDefault();
      first.focus();
    }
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
      if (modal.hidden) { return; }
      if (event.key === 'Escape' || event.keyCode === 27) {
        event.preventDefault();
        closeFilepick();
        return;
      }
      if (event.key === 'Tab' || event.keyCode === 9) {
        trapFilepickFocus(event);
      }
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
      /* A click on a group card must not open the picker: adding files to that
         group is what its own ``Add files`` button is for. The blank space
         around the editor still chooses files for a new group. */
      if (closest(event.target, '#groupList')) { return; }
      browseAll();
    });
    window.addEventListener('dragend', function () {
      depth = 0;
      zone.classList.remove('active');
    });
  }

  /* Group cards are drop targets of their own. The drop listener is attached to
     the stable ``#groupList`` container, because ``renderGroups`` replaces the
     cards on every row edit. */
  function initGroupEditor() {
    var list = node('groupList');
    if (!list) { return; }
    list.addEventListener('dragenter', function (event) {
      var card = closest(event.target, '.group-card');
      if (!card) { return; }
      event.preventDefault();
      event.stopPropagation();
      card.classList.add('is-drop-target');
    });
    list.addEventListener('dragover', function (event) {
      var card = closest(event.target, '.group-card');
      if (!card) { return; }
      event.preventDefault();
      event.stopPropagation();
      if (event.dataTransfer) { event.dataTransfer.dropEffect = 'copy'; }
      card.classList.add('is-drop-target');
    });
    list.addEventListener('dragleave', function (event) {
      var card = closest(event.target, '.group-card');
      if (!card) { return; }
      if (event.relatedTarget && card.contains(event.relatedTarget)) { return; }
      card.classList.remove('is-drop-target');
    });
    list.addEventListener('drop', function (event) {
      var card = closest(event.target, '.group-card');
      if (!card) { return; }
      event.preventDefault();
      event.stopPropagation();
      card.classList.remove('is-drop-target');
      dropGroupFiles(card, event);
    });
    /* A click on the card padding, its header or the blank chip area is the
       same as `+ Add files` for that group. A click that falls through to the
       outer dropzone would create a brand new group instead. */
    list.addEventListener('click', function (event) {
      var card = closest(event.target, '.group-card');
      if (!card) { return; }
      if (closest(event.target, 'button, .group-chip')) { return; }
      var index = parseInt(card.getAttribute('data-group-index'), 10);
      if (!isNaN(index)) { browseGroupFiles(index); }
    });
    /* Enter and Space on the focused card repeat that click. A focused inner
       button keeps its own native key handling. */
    list.addEventListener('keydown', function (event) {
      var key = event.key || '';
      if (key !== 'Enter' && key !== ' ' && key !== 'Spacebar') { return; }
      var card = closest(event.target, '.group-card');
      if (!card || event.target !== card) { return; }
      event.preventDefault();
      var index = parseInt(card.getAttribute('data-group-index'), 10);
      if (!isNaN(index)) { browseGroupFiles(index); }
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
      /* A grouped command reads one token per group: a drop in the blank area
         becomes a single new group holding the whole batch. */
      if (groupedInput()) {
        addGroup(paths);
        return;
      }
      fillPaths(paths, appendIndex());
      return;
    }
    var dropped = transfer.files;
    if (!dropped || !dropped.length) {
      showPathError('No files were read. Try clicking the file card');
      return;
    }
    if (groupedInput()) {
      uploadDroppedFiles(dropped, '', { mode: 'new' });
      return;
    }
    if (!allowsMultipleFiles()) {
      // Upload and fill only the first file: the second one would be refused by
      // the render route, so it must not reach the run directory either.
      var note = dropped.length > 1 ? SINGLE_FILE_TEXT : '';
      uploadDroppedFiles([dropped[0]], note);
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

  /* A drop on a group card appends to that card only; the zone level drop would
     otherwise create a brand new group. */
  function dropGroupFiles(card, event) {
    var transfer = event.dataTransfer;
    if (!transfer) { return; }
    var index = parseInt(card.getAttribute('data-group-index'), 10);
    if (isNaN(index)) { return; }
    var paths = filePathsFromUriText(
      transfer.getData('text/uri-list') || transfer.getData('text/plain')
    );
    if (paths.length) {
      clearPathError();
      appendFilesToGroup(index, paths);
      return;
    }
    var dropped = transfer.files;
    if (!dropped || !dropped.length) {
      showPathError('No files were read. Try clicking the group card');
      return;
    }
    uploadDroppedFiles(dropped, '', { mode: 'group', index: index });
  }

  function uploadDroppedFiles(files, note, target) {
    var form = new FormData();
    for (var i = 0; i < files.length; i++) { form.append('file', files[i]); }
    clearPathError();
    if (note) { showPathError(note); }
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
      if (target && target.mode === 'group') {
        appendFilesToGroup(target.index, paths.map(String));
        return;
      }
      if (target && target.mode === 'new') {
        addGroup(paths.map(String));
        return;
      }
      fillPaths(paths.map(String), appendIndex());
    }).catch(function () {
      if (zone) { zone.classList.remove('active'); }
      showPathError('Upload failed. Try clicking the file card');
    });
  }

  /* ---------- Command tooltip: summary, example and CLI hint on hover ---------- */

  var commandGuideCache = null;
  var baselineForm = null;

  /* The page injects every guide as one JSON block, so hovering through the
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
      item.addEventListener('click', function () { showCommandTip(item); });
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
  var showParamTipTimer = null;

  /* Every documentation card opens on hover, on click and on keyboard focus:
     the label is a tab stop (workbench.html), and Escape closes the card. */
  function initParamTips() {
    qsa('#params .field-label .param-tip').forEach(function (tip) {
      var label = closest(tip, '.field-label');
      if (!label) { return; }
      /* The hover answers the parameter name, not the whole row: a card that
         opened from the row padding flashed whenever the pointer crossed the
         column on its way to a control. */
      var title = label.querySelector('.field-title');
      if (title) {
        title.addEventListener('mouseenter', function () {
          scheduleShowParamTip(label);
        });
        title.addEventListener('mouseleave', function () {
          cancelShowParamTip();
          scheduleHideParamTip();
        });
      }
      label.addEventListener('click', function (event) {
        if (closest(event.target, '.param-tip')) {
          cancelHideParamTip();
          return;
        }
        /* A mouse click focuses the label first, so this must open again
           rather than toggle the card the focus event just opened. */
        showParamTip(label);
      });
      label.addEventListener('focus', function () { showParamTip(label); });
      label.addEventListener('blur', scheduleHideParamTip);
      label.addEventListener('keydown', function (event) {
        var key = event.key || '';
        var activate = key === 'Enter' || key === ' ' ||
          event.keyCode === 13 || event.keyCode === 32;
        if (!activate) { return; }
        event.preventDefault();
        if (activeParamTip === tip) {
          hideParamTip();
        } else {
          showParamTip(label);
        }
      });
      tip.addEventListener('mouseenter', cancelHideParamTip);
    });
    document.addEventListener('click', function (event) {
      if (!activeParamTip) { return; }
      var label = closest(activeParamTip, '.field-label');
      if (label && label.contains(event.target)) { return; }
      hideParamTip();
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

  /* The pointer has to rest on the name before the card appears. */
  function scheduleShowParamTip(label) {
    cancelShowParamTip();
    showParamTipTimer = window.setTimeout(function () {
      showParamTipTimer = null;
      showParamTip(label);
    }, PARAM_TIP_DELAY_MS);
  }

  function cancelShowParamTip() {
    if (showParamTipTimer === null) { return; }
    window.clearTimeout(showParamTipTimer);
    showParamTipTimer = null;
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

  /* A plotly figure carries its own bundled template, so the matplotlib sheet
     is not applied. The values stay stored for a return to matplotlib, but the
     controls are locked and the note says why. */
  function setStylePanelDisabled(disabled) {
    var panel = node('stylePanel');
    if (!panel) { return; }
    qsa('input, select, button', panel).forEach(function (control) {
      control.disabled = !!disabled;
    });
    panel.classList.toggle('is-engine-disabled', !!disabled);
  }

  function syncStyleEngine() {
    var plotly = currentEngine() === 'plotly';
    var note = node('styleEngineNote');
    if (note) { note.hidden = !plotly; }
    setStylePanelDisabled(plotly);
  }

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
    input.setAttribute('aria-label', 'Colour');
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

  /* Preset switches and the add/remove buttons rebuild the colour rows, so the
     numbered names are re-applied after every change of the list. */
  function labelStyleColors(field) {
    qsa('[data-style-color]', field).forEach(function (input, index) {
      input.setAttribute('aria-label', 'Colour ' + (index + 1));
    });
  }

  function writeStyleColors(field, colors) {
    var host = field.querySelector('.style-color-rows');
    var hidden = field.querySelector('[data-style-colors-value]');
    if (!host) { return; }
    clearNode(host);
    colors.forEach(function (color) { host.appendChild(colorRow(color)); });
    labelStyleColors(field);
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
    labelStyleColors(field);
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
    labelStyleColors(field);
    syncStyleColors(field);
    scheduleStyleSave();
  }

  function clearStyleErrors() {
    qsa('[data-style-error-for]').forEach(function (slot) {
      slot.textContent = '';
      slot.hidden = true;
    });
    setInvalid(qsa('[data-style-key] input, [data-style-key] select'), false);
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
      var field = closest(slot, '.style-field');
      if (field) { setInvalid(qsa('input, select', field), true); }
      slot.setAttribute('role', 'alert');
      slot.textContent = slot.textContent
        ? slot.textContent + '; ' + message
        : message;
      slot.hidden = false;
      return;
    }
    var banner = node('styleError');
    if (!banner) { return; }
    banner.setAttribute('role', 'alert');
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
    markSettingsChanged();
    if (state.styleSaveTimer) { window.clearTimeout(state.styleSaveTimer); }
    state.styleSaveTimer = window.setTimeout(function () {
      state.styleSaveTimer = null;
      saveStyle();
    }, STYLE_SAVE_DEBOUNCE_MS);
  }

  /* Saves are serialised so a preset switch cannot land after the edit that
     followed it; each queued request reads the panel when it actually runs. */
  function saveStyle() {
    clearStyleErrors();
    var run = (state.styleSaveInFlight || Promise.resolve(true)).then(function () {
      return postStyle();
    });
    state.styleSaveInFlight = run;
    run.then(function () {
      if (state.styleSaveInFlight === run) { state.styleSaveInFlight = null; }
    });
    return run;
  }

  function postStyle() {
    return postJson('/api/style', {
      preset: stylePreset(),
      values: readStyleValues()
    }).then(function (result) {
      if (result.ok) { return true; }
      var errors = (result.data && result.data.errors) || [];
      if (!errors.length) {
        showStyleError('', (result.data && result.data.error) ||
          'Could not save the style');
        return false;
      }
      errors.forEach(function (error) {
        showStyleError(
          String(error.field || ''),
          String(error.message || 'Invalid value')
        );
      });
      return false;
    }).catch(function () {
      showStyleError('', 'Could not reach the server');
      return false;
    });
  }

  /* Draw calls this before POST /api/render: a pending debounce is started now
     and every save still in flight is awaited, including edits queued while we
     waited. A rejected value returns false so no figure is drawn with the old
     sheet. */
  function flushStyleSave() {
    var started = null;
    if (state.styleSaveTimer) {
      window.clearTimeout(state.styleSaveTimer);
      state.styleSaveTimer = null;
      started = saveStyle();
    }
    var pending = started || state.styleSaveInFlight;
    if (!pending) { return Promise.resolve(true); }
    return pending.then(function (saved) {
      if (!saved) { return false; }
      if (state.styleSaveTimer) { return flushStyleSave(); }
      return true;
    });
  }

  /* Switching preset fills the whole panel from the server rendered JSON; the
     page does not keep a second copy of the three sheets. */
  function applyStylePreset() {
    markSettingsChanged();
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
        button.tabIndex = pair[1] ? 0 : -1;
      }
    );
    var commandPanel = node('commandPanel');
    var stylePanelNode = node('stylePanel');
    if (commandPanel) { commandPanel.hidden = !commandActive; }
    if (stylePanelNode) { stylePanelNode.hidden = commandActive; }
  }

  /* Left/Right wrap between the two tabs; Home/End jump to the first/last one.
     Selecting on focus matches the automatic-activation tab pattern, so
     aria-selected always names the visible panel. */
  function initTabs() {
    var buttons = qsa('[data-tab]');
    buttons.forEach(function (button) {
      button.addEventListener('click', function () {
        setTab(button.getAttribute('data-tab') || 'command');
      });
      button.addEventListener('keydown', function (event) {
        var key = event.key || '';
        var index = buttons.indexOf(button);
        var target = null;
        if (key === 'ArrowLeft') {
          target = buttons[(index - 1 + buttons.length) % buttons.length];
        } else if (key === 'ArrowRight') {
          target = buttons[(index + 1) % buttons.length];
        } else if (key === 'Home') {
          target = buttons[0];
        } else if (key === 'End') {
          target = buttons[buttons.length - 1];
        }
        if (!target) { return; }
        event.preventDefault();
        setTab(target.getAttribute('data-tab') || 'command');
        target.focus();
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
    var addGroupFiles = closest(event.target, '.group-add-files');
    if (addGroupFiles) {
      var addGroupIndex = parseInt(
        addGroupFiles.getAttribute('data-group-index'),
        10
      );
      if (!isNaN(addGroupIndex)) { browseGroupFiles(addGroupIndex); }
      return;
    }
    var removeChip = closest(event.target, '.group-chip-remove');
    if (removeChip) {
      var chipIndex = parseInt(removeChip.getAttribute('data-group-index'), 10);
      if (!isNaN(chipIndex)) {
        removeGroupFile(chipIndex, removeChip.getAttribute('data-file-path') || '');
      }
      return;
    }
    var removeGroupButton = closest(event.target, '.group-remove');
    if (removeGroupButton) {
      var removeGroupIndex = parseInt(
        removeGroupButton.getAttribute('data-group-index'),
        10
      );
      if (!isNaN(removeGroupIndex)) { removeGroup(removeGroupIndex); }
      return;
    }
    var styleAdd = closest(event.target, '[data-style-add-color]');
    if (styleAdd) { addStyleColor(styleAdd); return; }
    var styleRemove = closest(event.target, '.style-color-row .row-del');
    if (styleRemove) { removeStyleColor(styleRemove); return; }
    var addPath = closest(event.target, '.path-add');
    if (addPath) { showPathRows(); return; }
    var browsePath = closest(event.target, '.path-browse');
    if (browsePath) {
      /* The field keeps its caret for a typed path, so the picker gets its own
         target: the folder at the end of the row. */
      var browseRow = closest(browsePath, '.path-row');
      var browseRows = qsa('#pathRows .path-row');
      var browseIndex = browseRows.indexOf(browseRow);
      browse(browseIndex >= 0 ? browseIndex : 0);
      return;
    }
    var removePath = closest(event.target, '.path-del');
    if (removePath) {
      removePathRow(closest(removePath, '.path-row'));
      return;
    }
    var add = closest(event.target, '.row-add');
    if (add) {
      var rows = document.getElementById(add.getAttribute('data-rows'));
      markFieldEdited(closest(add, '.field'));
      markFormDirty();
      scheduleFormStateSave();
      markSettingsChanged();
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
    markFormDirty();
    scheduleFormStateSave();
    markSettingsChanged();
    var list = host.parentNode;
    if (list.querySelectorAll('.row').length <= 1) {
      qsa('input', host).forEach(function (input) { input.value = ''; });
    } else {
      list.removeChild(host);
    }
  }

  /* Which fields follow the column choice is decided by the command policy:
     ``legend_scope`` says whether -l takes one label per drawn column, per
     file, per input group or per stack layer. -al on xvg_ave_bar is the x tick
     title, one per column. Everything below rebuilds those fields from the
     current ticks so a form never carries a list counted for the previous
     selection. */
  function fieldByParam(name) {
    return qs('#params .field[data-param="' + name + '"]');
  }

  /* A choice may depend on another field: ``show_style.output`` lists the style
     sheets of ``show_style.engine``. The server validates the pair and paints
     the default engine's options; rebuilding the select on an engine change is
     what keeps the visible list true for the other engines. */
  function parseChoicePairs(raw) {
    var pairs = {};
    if (!raw) { return pairs; }
    var parsed;
    try {
      parsed = JSON.parse(raw);
    } catch (error) {
      return pairs;
    }
    if (!Array.isArray(parsed)) { return pairs; }
    parsed.forEach(function (pair) {
      if (!Array.isArray(pair) || pair.length < 2) { return; }
      pairs[String(pair[0])] = Array.isArray(pair[1])
        ? pair[1].map(function (item) { return String(item); })
        : String(pair[1]);
    });
    return pairs;
  }

  function fieldValue(field) {
    var radios = qsa('input[type="radio"]', field);
    if (radios.length) {
      var chosen = radios.filter(function (radio) { return radio.checked; })[0];
      return chosen ? String(chosen.value) : '';
    }
    var first = field.querySelector('[name]');
    return first ? String(first.value || '') : '';
  }

  function syncMappedChoices(forceDefault, sourceName) {
    qsa('#params select[data-choice-source]').forEach(function (select) {
      var source = select.getAttribute('data-choice-source') || '';
      if (sourceName && source !== sourceName) { return; }
      var sourceField = fieldByParam(source);
      if (!sourceField) { return; }
      var key = fieldValue(sourceField);
      var map = parseChoicePairs(select.getAttribute('data-choice-map'));
      var defaults = parseChoicePairs(select.getAttribute('data-choice-defaults'));
      var options = Array.isArray(map[key]) ? map[key] : [];
      var previous = String(select.value || '');
      clearNode(select);
      var fallback = document.createElement('option');
      fallback.value = '';
      fallback.textContent = 'Default';
      select.appendChild(fallback);
      options.forEach(function (option) {
        var item = document.createElement('option');
        item.value = option;
        item.textContent = option;
        select.appendChild(item);
      });
      var next = previous;
      if ((forceDefault || previous !== '') && options.indexOf(previous) < 0) {
        next = defaults[key] ? String(defaults[key]) : '';
        if (options.indexOf(next) < 0) { next = ''; }
      }
      select.value = next;
    });
  }

  function applyMappedChoiceValues(fields) {
    qsa('#params select[data-choice-source]').forEach(function (select) {
      var name = select.getAttribute('name');
      if (!name || !fields || !Object.prototype.hasOwnProperty.call(fields, name)) {
        return;
      }
      var text = fields[name] === null || fields[name] === undefined
        ? ''
        : String(fields[name]);
      var known = qsa('option', select).some(function (option) {
        return option.value === text;
      });
      select.value = known ? text : '';
    });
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
      var mixed = false;
      qsa('input[type="checkbox"]', group).forEach(function (box) {
        if (!box.checked) { return; }
        if (box.disabled || closest(box, '.column-mixed')) { mixed = true; }
        var key = String(box.getAttribute('data-column-index'));
        labels.push(
          box.getAttribute('data-column-label') || byIndex[key] || ('Column ' + key)
        );
      });
      groups.push({ file: file, labels: labels, mixed: mixed });
    });
    return groups;
  }

  /* ``legendRule`` is the client half of ``CommandSpec.legend_scope``. It only
     runs when the user ticks a column or edits a path, never while the inspect
     defaults are applied: those already come from the same policy on the
     server, and recomputing them here would strip the suffix or empty a list
     the file reader just filled. */
  function legendRule(policy, mode, groups) {
    var scope = String((policy && policy.legend_scope) || 'none');
    if (scope === 'none') { return []; }
    if (scope === 'per_column') {
      var legends = [];
      (groups || []).forEach(function (group) {
        var name = group && group.file
          ? String(group.file.name || basenameOf(group.file.path))
          : '';
        (group.labels || []).forEach(function (label) {
          legends.push(
            policy && policy.legend_suffix && name
              ? label + ' - ' + name
              : label
          );
        });
      });
      return legends;
    }
    if (scope === 'per_file') { return fileLegends(pathRows()); }
    if (scope === 'per_group') { return groupLegends(); }
    if (scope === 'per_layer') {
      return groups && groups.length ? groups[0].labels.slice() : [];
    }
    return [];
  }

  /* One legend per file, named after the file without its suffix. Two files may
     share a basename in different directories; the parent name then tells them
     apart, exactly like the inspect default of a scatter. */
  function fileLegends(paths) {
    var stems = (paths || []).map(fileStem);
    var seen = {};
    stems.forEach(function (stem) { seen[stem] = (seen[stem] || 0) + 1; });
    return stems.map(function (stem, index) {
      if (seen[stem] <= 1) { return stem; }
      var parent = basenameOf(
        String(paths[index]).replace(/[\\\/][^\\\/]*$/, '')
      );
      return parent ? parent + '/' + stem : stem;
    });
  }

  /* One legend per submitted row of ``xvg_ave_bar``: the row is a group and its
     first file names the bar. An empty row describes nothing and is skipped. */
  function groupLegends() {
    var labels = [];
    pathInputs().forEach(function (input) {
      var value = String(input.value || '').trim();
      if (!value) { return; }
      var first = value.split(',')[0].trim();
      if (first) { labels.push(basenameOf(first)); }
    });
    return labels;
  }

  function columnLinkage(command, mode, groups) {
    var flat = [];
    groups.forEach(function (group) { flat = flat.concat(group.labels); });
    var policy = readFormPolicy();
    var out = { legends: null, additionalList: null, ylabel: null };
    if (command === 'xvg_combine') {
      // The first ticked column is the output x axis; every remaining ticked
      // column gets one legend, in column order. No ylabel is derived here:
      // the output y label comes from the first file's header, not a column.
      out.legends = flat.slice(1);
      return out;
    }
    out.legends = legendRule(policy, mode, groups);
    if (command === 'xvg_ave_bar') {
      // -l is one label per file group here, -al is one title per column. A
      // mixed column has no safe title, so the list stays empty. Title and
      // y label are never derived from a column for this command.
      var first = groups[0];
      out.additionalList = first && !first.mixed ? first.labels.slice() : [];
      return out;
    }
    if (policy.label_mode !== 'none' && policy.auto_ylabel) {
      out.ylabel = flat.length === 1 ? flat[0] : null;
    }
    return out;
  }

  /* A file/group scoped legend follows the paths alone, so a path edit can
     refresh it before the debounced inspect answers. Column scoped legends
     wait for inspect, which is the only place that knows the new labels. */
  function syncLegendsFromFiles() {
    var policy = readFormPolicy();
    var scope = String(policy.legend_scope || 'none');
    if (scope !== 'per_group' && scope !== 'per_file') { return; }
    if (hideLegendChecked()) { return; }
    setMultiValues(
      fieldByParam('legends'),
      legendRule(policy, state.columnsMode, selectedLabelsByGroup())
    );
  }

  function syncColumnDependentFields() {
    if (!state.columnsMode || state.columnsMode === 'none') { return; }
    var groups = selectedLabelsByGroup();
    var plan = columnLinkage(command(), state.columnsMode, groups);
    var policy = readFormPolicy();
    if (plan.legends !== null && !hideLegendChecked()) {
      setMultiValues(fieldByParam('legends'), plan.legends);
    }
    if (plan.additionalList !== null && !hideLegendChecked()) {
      setMultiValues(fieldByParam('additional_list'), plan.additionalList);
    }
    if (command() === 'xvg_ave_bar') {
      // The y axis is the average of the ticked columns, which no single input
      // column can name: the server leaves it blank, and so does a column edit.
      return;
    }
    if (policy.label_mode === 'none') { return; }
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

  /* ---------- Mode driven fields: options the CLI ignores in this mode ---------- */

  /* ``param_modes`` / ``mode_dependencies`` list, per parameter, the controlling
     values it applies to. xvg_compare is the one command whose controller is
     not ``-m``: its ``showMV`` value drives windowsize, confidence and alpha. */
  function modeControlName() {
    return command() === 'xvg_compare' ? 'showMV' : 'mode';
  }

  function modeControlField() {
    return fieldByParam(modeControlName());
  }

  function modeDependencies() {
    var policy = readFormPolicy();
    var merged = {};
    [policy.param_modes, policy.mode_dependencies].forEach(function (map) {
      Object.keys(map || {}).forEach(function (name) {
        merged[name] = map[name].map(String);
      });
    });
    return merged;
  }

  function setModeAvailability(name, available) {
    var field = fieldByParam(name);
    if (!field) { return; }
    qsa('input, select, textarea', field).forEach(function (input) {
      input.disabled = !available;
    });
    field.classList.toggle('is-mode-disabled', !available);
    var note = field.querySelector('.mode-disabled-note');
    if (available) {
      field.removeAttribute('title');
      if (note) { note.hidden = true; }
      return;
    }
    field.setAttribute('title', 'Not used in this mode');
    if (!note) {
      note = document.createElement('p');
      note.className = 'field-hint mode-disabled-note';
      note.textContent = 'Not used in this mode';
      field.appendChild(note);
    }
    note.hidden = false;
  }

  /* Disabled inputs are left out of ``valuesPayload`` and ``validate``: the
     form must not submit an option the selected mode ignores. */
  function syncModeFields() {
    var control = modeControlField();
    if (!control) { return; }
    var dependencies = modeDependencies();
    var current = fieldValue(control).trim();
    /* Plotly has no imshow: its empty mode means pcolormesh, so the
       interpolation fold of that default must stay available. dat_matrix has
       the same default mode as xpm_show on both engines. */
    if ((command() === 'xpm_show' || command() === 'dat_matrix') &&
        currentEngine() === 'plotly' && current === '') {
      current = 'pcolormesh';
    }
    Object.keys(dependencies).forEach(function (name) {
      var allowed = dependencies[name];
      /* An empty list is how the contract spells "always available". */
      setModeAvailability(
        name, !allowed.length || allowed.indexOf(current) >= 0
      );
    });
  }

  /* ---------- ndx groups: names and atom counts from /api/inspect ---------- */

  function ndxDatalist(id) {
    var list = node(id);
    if (list) { return list; }
    list = document.createElement('datalist');
    list.id = id;
    document.body.appendChild(list);
    return list;
  }

  function fillNdxDatalist(id, groups) {
    var list = ndxDatalist(id);
    clearNode(list);
    (groups || []).forEach(function (group) {
      var name = String((group && group.name) || '');
      if (!name) { return; }
      var option = document.createElement('option');
      option.value = name;
      list.appendChild(option);
    });
    return list;
  }

  function ndxHint(field, id) {
    var hint = node(id);
    if (hint) { return hint; }
    hint = document.createElement('p');
    hint.className = 'field-hint ndx-hint';
    hint.id = id;
    hint.setAttribute('aria-live', 'polite');
    hint.hidden = true;
    field.appendChild(hint);
    return hint;
  }

  function applyNdxPolicy() {
    if (command() === 'find_center') { syncFindCenterGroup(); }
    else if (command() === 'ndx_split') { syncNdxSplit(); }
  }

  /* find_center reads the group from stdin only when an index file is among the
     rows: with no .ndx file the field has nothing to choose from and is off. */
  function syncFindCenterGroup() {
    if (command() !== 'find_center') { return; }
    var field = fieldByParam('group');
    var input = field ? field.querySelector('input[name="group"]') : null;
    if (!field || !input) { return; }
    var groups = state.ndxGroups || [];
    var hint = ndxHint(field, 'ndxGroupHint');
    if (groups.length) {
      fillNdxDatalist('ndxGroupList', groups);
      input.setAttribute('list', 'ndxGroupList');
      input.disabled = false;
      field.classList.remove('is-mode-disabled');
      field.removeAttribute('title');
      hint.textContent = '';
      hint.hidden = true;
      return;
    }
    input.disabled = true;
    field.classList.add('is-mode-disabled');
    field.setAttribute('title', 'Add an .ndx file to choose a group');
    hint.textContent = 'Add an .ndx file to choose a group';
    hint.hidden = false;
  }

  function ndxGroupByName(name) {
    var wanted = String(name || '').trim();
    if (!wanted) { return null; }
    var groups = state.ndxGroups || [];
    for (var i = 0; i < groups.length; i += 1) {
      if (String(groups[i].name) === wanted) { return groups[i]; }
    }
    return null;
  }

  function ndxSplitField() { return fieldByParam('additional_list'); }

  function ndxSplitTokens() {
    var field = ndxSplitField();
    var input = field ? field.querySelector('input[name="additional_list"]') : null;
    if (!input) { return []; }
    return String(input.value || '').trim().split(/\s+/).filter(function (token) {
      return token !== '';
    });
  }

  /* "Group N" on one line: the group must exist and N must divide its atom
     count, otherwise DIT would split the group unevenly. */
  function ndxSplitError() {
    if (command() !== 'ndx_split') { return null; }
    var field = ndxSplitField();
    var input = field ? field.querySelector('input[name="additional_list"]') : null;
    if (!field || !input || input.disabled) { return null; }
    var groups = state.ndxGroups || [];
    if (!groups.length) { return null; }
    var tokens = ndxSplitTokens();
    if (!tokens.length) { return null; }
    if (tokens.length < 2) {
      return {
        field: 'additional_list',
        message: 'Enter a group and the number of pieces, e.g. Protein 2'
      };
    }
    var group = ndxGroupByName(tokens[0]);
    if (!group) {
      return {
        field: 'additional_list',
        message: 'Group not found in this index file'
      };
    }
    if (!/^\d+$/.test(tokens[1]) || parseInt(tokens[1], 10) < 1) {
      return { field: 'additional_list', message: 'N must be a positive integer' };
    }
    var pieces = parseInt(tokens[1], 10);
    if (parseInt(group.count, 10) % pieces !== 0) {
      return {
        field: 'additional_list',
        message: 'N must divide the group of ' + group.count + ' atoms evenly'
      };
    }
    return null;
  }

  function setNdxSplitInlineError(message) {
    var slot = document.querySelector('[data-error-for="additional_list"]');
    var field = ndxSplitField();
    if (!slot) { return; }
    slot.textContent = message || '';
    slot.hidden = !message;
    if (field) {
      setInvalid(qsa('input, select, textarea', field), !!message);
    }
  }

  function syncNdxSplit() {
    if (command() !== 'ndx_split') { return; }
    var field = ndxSplitField();
    var input = field ? field.querySelector('input[name="additional_list"]') : null;
    if (!field || !input) { return; }
    var groups = state.ndxGroups || [];
    var hint = ndxHint(field, 'ndxSplitHint');
    if (!groups.length) {
      input.removeAttribute('list');
      hint.textContent = '';
      hint.hidden = true;
      hint.classList.remove('is-error');
      setNdxSplitInlineError('');
      return;
    }
    fillNdxDatalist('ndxSplitGroups', groups);
    input.setAttribute('list', 'ndxSplitGroups');
    var tokens = ndxSplitTokens();
    var lines = [];
    var invalid = '';
    var group = ndxGroupByName(tokens[0]);
    if (!tokens.length) {
      lines.push('Pick a group name, then the number of pieces.');
    } else if (!group) {
      lines.push('Group ' + tokens[0] + ' is not in this index file.');
      invalid = 'Group not found in this index file';
    } else {
      lines.push('Group ' + group.name + ' has ' + group.count + ' atoms.');
      var pieces = tokens[1] && /^\d+$/.test(tokens[1])
        ? parseInt(tokens[1], 10)
        : 0;
      if (!tokens[1]) {
        lines.push('Enter N so that ' + group.count + ' % N == 0.');
      } else if (!pieces) {
        lines.push('N must be a positive integer.');
        invalid = 'N must be a positive integer';
      } else if (parseInt(group.count, 10) % pieces !== 0) {
        lines.push(group.count + ' % ' + pieces + ' != 0; pick another N.');
        invalid = 'N must divide the group of ' + group.count + ' atoms evenly';
      } else {
        lines.push(
          'N = ' + pieces + ' splits the group into ' +
          (group.count / pieces) + ' atoms per piece.'
        );
      }
    }
    hint.textContent = lines.join('\n');
    hint.hidden = false;
    hint.classList.toggle('is-error', !!invalid);
    setNdxSplitInlineError(invalid);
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
    markFormDirty();
    scheduleFormStateSave();
    markSettingsChanged();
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
    if (target.id === 'engineSelect') {
      if (event.type === 'change') { onEngineChange(); }
      return;
    }
    if (target.id === 'formatSelect') { saveFormat(); return; }
    var styleField = closest(target, '[data-style-key]');
    if (styleField) {
      if (target.type === 'color') { syncStyleColors(styleField); }
      scheduleStyleSave();
      return;
    }
    if (closest(target, '#pathRows')) {
      invalidateInspectVerdict();
      syncLegendsFromFiles();
      markFormDirty();
      state.showRows = true;
      syncDropzoneState();
      scheduleFormStateSave();
      scheduleInspect();
      return;
    }
    if (closest(target, '#columnsBody')) {
      clearColumnsError();
      state.columnsUserEdited = true;
      // A mixed column cannot be selected, so a programmatic tick would claim
      // one quantity for every file. Refuse it and say why on the spot.
      var mixedCheck = target.type === 'checkbox'
        ? closest(target, '.column-check.column-mixed')
        : null;
      if (mixedCheck) {
        target.checked = false;
        showMixedColumnHint(mixedCheck.title);
        markSettingsChanged();
        return;
      }
      clearMixedColumnHint();
      // A scatter's x/y/color selects change the axis labels, not a checkbox
      // selection, so they take the xy branch instead of the series cache.
      if (state.columnsMode === 'xy') {
        syncScatterLabels();
      } else {
        cacheColumnSelection(target);
        syncColumnDependentFields();
      }
      markSettingsChanged();
      return;
    }
    if (target.id === 'hideLegend') {
      markFormDirty();
      syncLegendInputs();
      scheduleFormStateSave();
      markSettingsChanged();
      return;
    }
    if (target.getAttribute('data-column-select')) {
      syncScatterLabels();
      markSettingsChanged();
      return;
    }
    if (target.id === 'colormap' || target.name === 'colormap') {
      syncCmapPreview();
    }
    markUserEdit(target);
    if (target.name && target.name === modeControlName()) {
      syncModeFields();
    }
    if (command() === 'ndx_split' && target.name === 'additional_list') {
      syncNdxSplit();
    }
    if (closest(target, '#params .field')) {
      if (target.name) { syncMappedChoices(false, target.name); }
      markFormDirty();
      scheduleFormStateSave();
      markSettingsChanged();
    }
  }

  /* Ctrl+Enter (Cmd+Enter on macOS) draws from any input of the parameter
     column. draw() owns the busy guard, so a repeated shortcut during a render
     is ignored; Escape closes a tooltip card wherever the focus is. */
  function initShortcuts() {
    document.addEventListener('keydown', function (event) {
      var key = event.key || '';
      if (key === 'Escape' || event.keyCode === 27) {
        hideParamTip();
        hideCommandTip();
        return;
      }
      if (!(event.ctrlKey || event.metaKey)) { return; }
      if (key !== 'Enter' && event.keyCode !== 13) { return; }
      if (!closest(event.target, '#params')) { return; }
      event.preventDefault();
      if (state.busy || state.drawPending) { return; }
      draw();
    });
  }

  function initEvents() {
    var button = renderButton();
    if (button) { button.addEventListener('click', draw); }
    var bottom = node('renderBtnBottom');
    if (bottom) { bottom.addEventListener('click', draw); }
    var cancel = cancelButton();
    if (cancel) { cancel.addEventListener('click', cancelJob); }
    var clear = node('clearStateBtn');
    if (clear) { clear.addEventListener('click', clearFormState); }

    document.addEventListener('click', handleClick);
    document.addEventListener('input', handleInputEvent);
    document.addEventListener('change', handleInputEvent);

    var addFileButton = node('addFile');
    if (addFileButton) { addFileButton.addEventListener('click', addFiles); }
    var emptyButton = node('dropzoneEmpty');
    if (emptyButton) { emptyButton.addEventListener('click', browseAll); }
    var groupAddButton = node('groupAdd');
    if (groupAddButton) {
      groupAddButton.addEventListener('click', function () { addGroup([]); });
    }

    qsa('.cmd-item').forEach(function (item) {
      item.addEventListener('click', flushFormState);
    });
    window.addEventListener('pagehide', flushFormState);
    window.addEventListener('beforeunload', flushFormState);

    var image = node('chartImg');
    if (image) {
      image.addEventListener('click', function () {
        var source = image.getAttribute('src');
        if (source) { window.open(source, '_blank', 'noopener'); }
      });
    }

    initCommandTips();
    initParamTips();
    initChartResizer();
    initFilepick();
    initDropzone();
    initGroupEditor();
    initShortcuts();
  }

  function boot() {
    var panel = node('columnsPanel');
    state.columnsSupported = panel
      ? panel.getAttribute('data-supported') === '1'
      : false;
    applyEngineSelection(
      node('engineSelect')
        ? node('engineSelect').value
        : readFormPolicy().default_engine
    );
    baselineForm = collectFormState();
    restoreFormState();
    syncFormatOptions();
    restoreFormat();
    applyPathRoles();
    initEvents();
    syncMappedChoices(false);
    syncModeFields();
    applyNdxPolicy();
    initCmap();
    initTabs();
    initStyle();
    syncDropzoneState();
    refreshRecent();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
