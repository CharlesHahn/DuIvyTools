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
 * 页面加载、切换文件、改参数都不会发起渲染：图只在用户点「绘制」之后出现。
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

  function checkedFiles() {
    return qsa('input[name="file"]:checked').map(function (input) {
      return input.value;
    });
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
      files: checkedFiles(),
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
    if (!checkedFiles().length) {
      errors.push({ field: 'input', message: '请先选择文件' });
    }
    return errors;
  }

  function slotFor(field) {
    var slot = field
      ? document.querySelector('[data-error-for="' + field + '"]')
      : null;
    if (slot) { return slot; }
    return node('fileError');
  }

  function clearErrors() {
    qsa('[data-error-for]').forEach(function (slot) {
      slot.textContent = '';
      slot.hidden = true;
    });
    var files = node('fileError');
    if (files) {
      files.textContent = '';
      files.hidden = true;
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
    if (!command() || !checkedFiles().length) { return; }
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

  /* ---------- 文件区 / 命令链接的同步 ---------- */

  function syncFileRows() {
    qsa('.file-row').forEach(function (row) {
      var input = row.querySelector('input[name="file"]');
      if (!input) { return; }
      if (input.checked) {
        row.classList.add('selected');
      } else {
        row.classList.remove('selected');
      }
    });
  }

  function syncCommandLinks() {
    var files = checkedFiles();
    qsa('.cmd-item').forEach(function (item) {
      var url = '/?command=' + encodeURIComponent(
        item.getAttribute('data-command')
      );
      files.forEach(function (path) {
        url += '&file=' + encodeURIComponent(path);
      });
      item.setAttribute('href', url);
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

    document.addEventListener('change', function (event) {
      var target = event.target;
      if (target && closest(target, '#fileList')) {
        syncFileRows();
        syncCommandLinks();
      }
    });

    document.addEventListener('click', function (event) {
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
  }

  function boot() {
    syncFileRows();
    syncCommandLinks();
    initEvents();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
