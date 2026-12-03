/* DIT Web — 无依赖交互脚本：三栏工作台 / 显式绘制 / 命令回显
 *
 * 一次交互只有一条路径：
 *
 *   点「绘制」 ──▶ 本地校验 ──失败──▶ 字段红字（不发起渲染）
 *                    │通过
 *                    ▼
 *              POST /api/render ──400──▶ 字段红字 / 顶部错误条
 *                    │200 {job_id, argv}
 *                    ▼
 *              GET /api/job/{id}?since= 轮询
 *                    ├ done     → img.src=/chart/{id}?v=…，按钮恢复
 *                    ├ failed   → 红色错误块 + 日志末 10 行，按钮恢复
 *                    └ cancelled→ 按钮恢复
 *
 * 页面加载、改路径、改参数都不会发起渲染：图只在用户点「绘制」之后出现。
 */
(function () {
  'use strict';

  var POLL_MS = 350;
  var LOG_TAIL = 10;
  var MAX_POLL_ERRORS = 6;
  var INT_RE = /^[+-]?\d+$/;

  var state = {
    busy: false,
    jobId: null,
    cursor: 0,
    lines: [],
    poll: null,
    pollErrors: 0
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

  /* ---------- 提交载荷 ---------- */

  function valuesPayload() {
    var values = {};
    qsa('#params [name]').forEach(function (input) {
      if (input.getAttribute('data-multi')) {
        if (!values[input.name]) { values[input.name] = []; }
        var item = String(input.value).trim();
        if (item !== '') { values[input.name].push(item); }
        return;
      }
      if (input.type === 'checkbox') {
        values[input.name] = input.checked;
        return;
      }
      values[input.name] = input.value;
    });
    return values;
  }

  function payload() {
    return {
      command: command(),
      files: pathRows(),
      values: valuesPayload()
    };
  }

  /* ---------- 就地校验（与 core.validate 同规则的最小子集） ---------- */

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
      if (first.getAttribute('data-multi')) {
        var filled = inputs.some(function (input) {
          return String(input.value).trim() !== '';
        });
        if (!filled && required(field)) {
          errors.push({ field: name, message: '必填项' });
        }
        return;
      }
      var text = String(first.value).trim();
      if (text === '') {
        if (required(field)) { errors.push({ field: name, message: '必填项' }); }
        return;
      }
      var kind = first.getAttribute('data-kind');
      if (kind === 'int' && !INT_RE.test(text)) {
        errors.push({ field: name, message: '必须是整数' });
      } else if (kind === 'float' && !isFinite(Number(text))) {
        errors.push({ field: name, message: '必须是数字' });
      }
    });
    if (!pathRows().length) {
      errors.push({ field: 'input', message: '请至少填写一行文件路径' });
    }
    return errors;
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
    var paths = node('pathError');
    if (paths) {
      paths.textContent = '';
      paths.hidden = true;
    }
  }

  function showErrors(errors) {
    clearErrors();
    (errors || []).forEach(function (error) {
      var slot = slotFor(error.field);
      if (!slot) { return; }
      slot.textContent = slot.textContent
        ? slot.textContent + '；' + error.message
        : error.message;
      slot.hidden = false;
    });
  }

  /* ---------- 绘制按钮 ---------- */

  function renderButton() { return node('renderBtn'); }

  function setBusy(on) {
    state.busy = on;
    var button = renderButton();
    if (!button) { return; }
    button.disabled = on;
    button.textContent = on ? '绘制中…' : (button.getAttribute('data-label') || '绘制');
    var overlay = node('chartOverlay');
    if (overlay) { overlay.hidden = !on; }
  }

  /* ---------- 图表区 ---------- */

  function showChartError(message, lines) {
    var box = node('chartError');
    if (!box) { return; }
    box.innerHTML = '';
    var head = document.createElement('div');
    head.textContent = message || '绘制失败';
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
    box.innerHTML = '';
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

  /* ---------- 渲染：发起 / 轮询 / 收工 ---------- */

  function draw() {
    if (state.busy) { return; }
    var errors = validate();
    if (errors.length) {
      showErrors(errors);
      return;
    }
    if (!command() || !pathRows().length) { return; }
    clearErrors();
    hideChartError();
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
          showChartError((result.data && result.data.error) || '渲染请求失败');
        }
        return;
      }
      if (!result.data || !result.data.job_id) {
        setBusy(false);
        showChartError('渲染请求失败');
        return;
      }
      state.jobId = result.data.job_id;
      showEcho(result.data.argv);
      pollJob();
    }).catch(function () {
      setBusy(false);
      showChartError('无法连接服务端');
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
        if (data.status === 'done') { settle(true, id); return; }
        if (data.status === 'failed') { settle(false, id, data.error); return; }
        if (data.status === 'cancelled') { setBusy(false); return; }
        state.poll = window.setTimeout(pollJob, POLL_MS);
      })
      .catch(function () {
        if (id !== state.jobId) { return; }
        state.pollErrors += 1;
        if (state.pollErrors >= MAX_POLL_ERRORS) {
          setBusy(false);
          showChartError('无法读取任务状态', state.lines);
          return;
        }
        state.poll = window.setTimeout(pollJob, POLL_MS * 2);
      });
  }

  function settle(ok, id, error) {
    setBusy(false);
    if (ok) {
      var image = node('chartImg');
      var empty = node('chartEmpty');
      if (image) {
        image.src = '/chart/' + encodeURIComponent(id) + '?v=' + Date.now();
        image.hidden = false;
      }
      if (empty) { empty.hidden = true; }
      hideChartError();
    } else {
      showChartError(error || '绘制失败', state.lines);
    }
    if (state.poll) {
      window.clearTimeout(state.poll);
      state.poll = null;
    }
  }

  /* ---------- 路径行：一行一个绝对路径 ---------- */

  function pathInputs() { return qsa('#pathRows .path-input'); }

  function pathRows() {
    return pathInputs().map(function (input) {
      return String(input.value).trim();
    }).filter(function (value) {
      return value !== '';
    });
  }

  function inputKind() {
    var panel = node('pathPanel');
    return panel ? panel.getAttribute('data-kind') || '' : '';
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
      if (focus !== false) { input.focus(); }
    }
    rows.appendChild(copy);
    return copy;
  }

  function removePathRow(row) {
    var rows = node('pathRows');
    if (!rows || !row) { return; }
    if (rows.querySelectorAll('.path-row').length <= 1) {
      qsa('.path-input', row).forEach(function (input) { input.value = ''; });
      return;
    }
    rows.removeChild(row);
  }

  function setRowValue(index, value) {
    var target = pathInputs()[index];
    if (!target) {
      var row = addPathRow('', false);
      target = row ? row.querySelector('.path-input') : null;
    }
    if (target) { target.value = value; }
  }

  function emptyRowIndex() {
    var inputs = pathInputs();
    for (var i = 0; i < inputs.length; i++) {
      if (String(inputs[i].value).trim() === '') { return i; }
    }
    return inputs.length;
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

  /* ---------- 浏览：picker 模式用系统对话框，server 模式用内置弹窗 ---------- */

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
      showPathError('无法打开系统文件选择框，请手动填写路径');
    });
  }

  /* ---------- 服务端文件浏览器：目录导航 + 多选回填 ---------- */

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
    setFilepickListMessage('加载中…');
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
        setFilepickListMessage('该目录读取失败');
        showFilepickError('无法读取该目录');
        syncFilepick();
        return;
      }
      applyListing(result.data);
    }).catch(function () {
      filepick.loading = false;
      setFilepickListMessage('该目录读取失败');
      showFilepickError('无法连接服务端');
      syncFilepick();
    });
  }

  function applyListing(data) {
    filepick.current = String(data.path || '');
    filepick.parent = data.parent ? String(data.parent) : '';
    node('filepickPath').value = filepick.current;
    node('filepickCurrent').textContent = data.rel || filepick.current;
    renderListing(data);
    showFilepickNote(data.truncated ? '文件过多，列表已截断' : '');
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
      list.appendChild(filepickMessage('这里没有 .' + inputKind() + ' 文件'));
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

  /* ---------- 拖拽投放：本地 file:// 直接填行，否则上传 ---------- */

  function initDropzone() {
    var zone = node('dropzone');
    if (!zone) { return; }
    zone.addEventListener('dragenter', function (event) {
      event.preventDefault();
      zone.classList.add('active');
    });
    zone.addEventListener('dragover', function (event) {
      event.preventDefault();
      zone.classList.add('active');
    });
    zone.addEventListener('dragleave', function () {
      zone.classList.remove('active');
    });
    zone.addEventListener('drop', function (event) {
      event.preventDefault();
      zone.classList.remove('active');
      handleDrop(event);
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
      fillPaths(paths, emptyRowIndex());
      return;
    }
    var dropped = transfer.files;
    if (!dropped || !dropped.length) {
      showPathError('没有读到拖入的文件，请改用「浏览…」');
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
      fillPaths(paths.map(String), emptyRowIndex());
    }).catch(function () {
      if (zone) { zone.classList.remove('active'); }
      showPathError('上传失败，请改用「浏览…」');
    });
  }

  /* ---------- 事件绑定 ---------- */

  function addRow(rows) {
    var sample = rows.querySelector('.row');
    if (!sample) { return null; }
    var copy = sample.cloneNode(true);
    qsa('input', copy).forEach(function (input) { input.value = ''; });
    rows.appendChild(copy);
    return copy;
  }

  function initEvents() {
    var button = renderButton();
    if (button) { button.addEventListener('click', draw); }

    document.addEventListener('click', function (event) {
      var addPath = closest(event.target, '.path-add');
      if (addPath) { addPathRow('', true); return; }
      var removePath = closest(event.target, '.path-del');
      if (removePath) {
        removePathRow(closest(removePath, '.path-row'));
        return;
      }
      var browseButton = closest(event.target, '.path-browse');
      if (browseButton) {
        var pathRow = closest(browseButton, '.path-row');
        browse(qsa('#pathRows .path-row').indexOf(pathRow));
        return;
      }
      var add = closest(event.target, '.row-add');
      if (add) {
        var rows = document.getElementById(add.getAttribute('data-rows'));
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
      var list = host.parentNode;
      if (list.querySelectorAll('.row').length <= 1) {
        qsa('input', host).forEach(function (input) { input.value = ''; });
      } else {
        list.removeChild(host);
      }
    });

    var image = node('chartImg');
    if (image) {
      image.addEventListener('click', function () {
        var source = image.getAttribute('src');
        if (source) { window.open(source, '_blank', 'noopener'); }
      });
    }

    initFilepick();
    initDropzone();
  }

  function boot() {
    initEvents();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
