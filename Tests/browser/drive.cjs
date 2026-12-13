/*
 * Drive the workbench in a real Chrome and report what the form did.
 *
 * The page auto-fills the title and the axis labels from the file header after
 * /api/inspect answers. A saved form used to pin every restored field as user
 * edited, so the header could never fill those fields again, and the labels
 * stayed frozen on the first file of the session.
 *
 * The script walks three steps: pick a file, reload and pick it again, then
 * swap in a second file whose header differs. The third step is what shows the
 * fields are still owned by the file rather than by the saved form.
 *
 * Usage: node drive.cjs <base-url> <first-xvg> <second-xvg> <chrome-executable>
 * Prints one JSON object on the last line of stdout.
 */
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");

const [, , baseUrl, firstXvg, secondXvg, chromePath] = process.argv;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function freePort() {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.listen(0, "127.0.0.1", () => {
      const port = server.address().port;
      server.close(() => resolve(port));
    });
  });
}

/* The fields the file header is supposed to fill, plus their pin state. */
const READ_FIELDS = `(function () {
  var pick = function (name) {
    var field = document.querySelector('#params .field[data-param="' + name + '"]');
    if (!field) { return { value: null, pinned: false }; }
    var input = field.querySelector('[name]');
    return {
      value: input ? input.value : null,
      pinned: field.getAttribute('data-user-edited') === '1',
    };
  };
  return { title: pick('title'), xlabel: pick('xlabel'), ylabel: pick('ylabel') };
})()`;

/* Whether the card of one parameter is on screen. */
const TIP_HIDDEN = `(function () {
  var tip = document.querySelector('#params .field[data-param="xlabel"] .param-tip');
  return tip ? tip.hidden : null;
})()`;

/* The card answers a pointer that rests on the parameter name, not one that
   crosses the row, so the row and the name are probed separately. */
const HOVER_PROBE = `(function (target) {
  var field = document.querySelector('#params .field[data-param="xlabel"]');
  var element = field.querySelector(target);
  if (!element) { return false; }
  element.dispatchEvent(new MouseEvent('mouseleave'));
  element.dispatchEvent(new MouseEvent('mouseenter'));
  return true;
})`;

async function main() {
  const debugPort = await freePort();
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "dit-browser-profile-"));
  const chrome = spawn(
    chromePath,
    [
      "--headless=new",
      "--disable-gpu",
      "--no-first-run",
      "--no-default-browser-check",
      `--user-data-dir=${profile}`,
      `--remote-debugging-port=${debugPort}`,
      "about:blank",
    ],
    { stdio: "ignore" }
  );

  let target = null;
  for (let attempt = 0; attempt < 80 && !target; attempt += 1) {
    await sleep(250);
    try {
      const list = await (await fetch(`http://127.0.0.1:${debugPort}/json/list`)).json();
      target = list.find((entry) => entry.type === "page") || null;
    } catch (error) {
      /* the debugging endpoint is not up yet */
    }
  }
  if (!target) {
    throw new Error("chrome did not expose a page target");
  }

  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve) => socket.addEventListener("open", resolve));

  let nextId = 0;
  const pending = new Map();
  socket.addEventListener("message", (event) => {
    const message = JSON.parse(event.data);
    const resolve = pending.get(message.id);
    if (resolve) {
      pending.delete(message.id);
      resolve(message);
    }
  });
  const send = (method, params = {}) =>
    new Promise((resolve) => {
      const id = (nextId += 1);
      pending.set(id, resolve);
      socket.send(JSON.stringify({ id, method, params }));
    });
  const evaluate = async (expression) => {
    const answer = await send("Runtime.evaluate", {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    const failure = answer.result && answer.result.exceptionDetails;
    if (failure) {
      throw new Error(failure.exception && failure.exception.description
        ? failure.exception.description
        : "evaluation failed");
    }
    return answer.result && answer.result.result ? answer.result.result.value : undefined;
  };

  const pick = (file) => evaluate(`(function () {
    var input = document.querySelector('#pathRows input');
    if (!input) { return false; }
    input.value = ${JSON.stringify(file)};
    input.dispatchEvent(new Event('input', { bubbles: true }));
    return true;
  })()`);

  /* Wait until the header supplied a title, then report the whole field state. */
  const waitForFill = async (reject) => {
    for (let attempt = 0; attempt < 60; attempt += 1) {
      await sleep(300);
      const state = await evaluate(READ_FIELDS);
      const title = state.title && state.title.value;
      if (title && title !== reject) {
        return state;
      }
    }
    return evaluate(READ_FIELDS);
  };

  await send("Page.enable");
  await send("Runtime.enable");

  const openFresh = async () => {
    await send("Page.navigate", { url: `${baseUrl}/?command=xvg_show` });
    await sleep(2500);
  };

  await openFresh();
  if (!(await pick(firstXvg))) {
    throw new Error("the path row never rendered");
  }
  const afterTyping = await waitForFill(null);

  /* Reload straight away: the debounced save runs long before /api/inspect
     answers, which is the state that used to pin the blank labels. */
  await send("Page.reload");
  await sleep(2500);
  if (!(await pick(firstXvg))) {
    throw new Error("the path row never rendered after the reload");
  }
  const afterReload = await waitForFill(null);

  /* A different file must own the labels again: a frozen card would keep the
     header of the first file. */
  if (!(await pick(secondXvg))) {
    throw new Error("the path row never rendered for the second file");
  }
  const afterSwitch = await waitForFill(afterReload.title && afterReload.title.value);

  /* Hover: the row stays quiet, the name opens the card only after a pause. */
  const probe = (selector) =>
    evaluate(`(${HOVER_PROBE})(${JSON.stringify(selector)})`);
  const tipHidden = () => evaluate(TIP_HIDDEN);
  const leave = () =>
    evaluate(`(function () {
      var title = document.querySelector('#params .field[data-param="xlabel"] .field-title');
      if (title) { title.dispatchEvent(new MouseEvent('mouseleave')); }
      return true;
    })()`);

  await leave();
  await sleep(400);
  await probe('.field-label');
  await sleep(600);
  const rowHover = await tipHidden();

  await leave();
  await sleep(400);
  await probe('.field-title');
  await sleep(120);
  const shortlyAfterHover = await tipHidden();
  await sleep(450);
  const afterDwell = await tipHidden();

  await leave();
  await sleep(400);
  const hover = { rowHover, shortlyAfterHover, afterDwell };

  /* Picker button: the folder must be a real, visible target that opens the
     native dialog for its own row. The network call is stubbed so no system
     dialog opens, and the focus check proves the field kept its caret. */
  await evaluate(`(function () {
    window.__pickCalls = [];
    window.fetch = function (url) {
      window.__pickCalls.push(String(url));
      return Promise.resolve({
        ok: true,
        status: 200,
        json: function () { return Promise.resolve({ ok: false, error: 'stubbed' }); },
      });
    };
    return true;
  })()`);
  const picker = await evaluate(`(function () {
    var row = document.querySelector('#pathRows .path-row');
    var button = row ? row.querySelector('.path-browse') : null;
    if (!button) { return null; }
    var box = button.getBoundingClientRect();
    button.click();
    return {
      width: Math.round(box.width),
      height: Math.round(box.height),
      label: button.getAttribute('aria-label'),
      calls: window.__pickCalls.slice(),
      fieldFocused: document.activeElement === row.querySelector('.path-input'),
    };
  })()`);

  socket.close();
  chrome.kill();
  console.log(JSON.stringify({ afterTyping, afterReload, afterSwitch, hover, picker }));
}

main().catch((error) => {
  console.error(error && error.message ? error.message : String(error));
  process.exit(1);
});
