# DuIvyTools Web Interface Guide

The DuIvyTools web interface is a local workbench that runs on your own machine. In a browser you choose a command and its input files, fill in the parameters, draw, and download the result. It turns command-line flags into labelled fields with hints, so it is a friendly entry point for new users and a useful parameter explorer for everyone else.

The sections below follow the same order: starting the service, the layout, one complete plotting run, outputs and styling, run directories and safety, then troubleshooting.

## 1. What it is

- **A local service, not a hosted website.** `dit web` starts a small HTTP service on your machine, and the page is served from a local address. DIT commands run in local child processes. The page needs no internet connection and does not upload your input files to a third party.
- **A front end to the command line, not a second plotting implementation.** The page collects files and parameters; the server turns them into one `dit ...` command and runs DIT. The same input therefore behaves the same way in the web interface and on the command line.
- **Friendly to users who do not know the CLI.** Every field shows its flag (`-l`, `-x`, `-t`, and so on), a short help line, and a more detailed tooltip. You do not have to remember flag spellings or defaults.
- **A parameter explorer.** After each run, the page shows the exact command it executed below the result. Expand it, copy it, and continue with the CLI when you need batch processing.

## 2. Starting the interface

### Install and launch

The web dependencies ship with the base install. No extra packages are needed, and no environment variable has to be set:

```bash
pip install DuIvyTools
dit web
```

The current version listens on `127.0.0.1:8888` by default, so the usual address is:

```text
http://127.0.0.1:8888/
```

If port 8888 is already in use, DIT tries up to 10 more ports after it (8888–8898). Always use the URL printed in the terminal. If every port is busy, DIT reports `no free port`; pick another starting point with `--port`.

The terminal also prints the browse scope and the runs directory, for example:

```text
DuIvyTools web interface: http://127.0.0.1:8888/
browse: unrestricted, starts at /home/me/md
note: --root only limits the file browser; hand typed or pasted absolute paths are not restricted
browse mode: picker
runs: /home/me/md/DIT_web_run (removed on exit)
```

This is only an example; paths and the browse mode vary by machine. `picker` means the system file dialog is used, while `server` means the page's built-in directory browser is used.

### Options

- `--port PORT`: starting port, default `8888`; DIT scans upward when it is busy.
- `--host HOST`: bind address, default `127.0.0.1`; keep the default for local use.
- `--root DIR`: confine the **built-in directory browser** to `DIR`; absolute paths typed or pasted by hand are not restricted by it (see section 7).
- `--runs DIR`: run directory root, default `DIT_web_run` under the directory you launched from; it is cleared at start up and removed on exit (see section 7).
- `--token TOKEN`: access token. Access to a non-loopback address requires a token; when `--token` is omitted, DIT generates a random token and puts it in the printed URL.
- `--no-browser`: do not open a browser.

### Browser, WSL, and the token

- On a loopback binding (the default `127.0.0.1`, `localhost`, and so on), without `--no-browser`, DIT tries to open the page in your default browser after start up.
- On a non-loopback binding (for example `--host 0.0.0.0`), DIT does not open a browser. That binding is usually chosen so that another machine can connect, so the printed URL is the way in.
- In WSL, on a headless host, or when no usable browser is installed, the automatic open may silently do nothing. This is not a start-up failure; copy the printed URL and open it yourself. In WSL, if the Windows browser cannot reach `127.0.0.1`, bind to `0.0.0.0` and open the printed URL:

  ```bash
  dit web --host 0.0.0.0
  ```

- A non-loopback URL carries `?token=...`. Opening that full URL stores the token in the browser; a `token required` page usually means the `?token=...` part was lost when the URL was copied.
- Treat the token as a password: do not post it publicly or include it in screenshots. Stop the service with `Ctrl+C` when you are done.

## 3. Layout

![Workbench](static/web/web-workbench.png)

*Figure 1: the three-column workbench. Commands are on the left, files and results in the middle, and parameters on the right.*

- **Left column, `Commands`**: the roughly 30 commands the web interface currently exposes (27 command classes in this build). Plotting commands come first, plain text/file commands after them. Clicking a command switches the page, and the URL becomes `/?command=<name>`, so a refresh or bookmark returns to the same command.
- **Middle column, `Files`**: one input path per row. Type an absolute path, click the card to open a file chooser, or drag files in from a file manager. The number of rows depends on the command: one file, several files, an exact count of two or three, or grouped input for `xvg_ave_bar`.
- **Middle column, `Result`**: for figure commands this area shows `Output` (Static / Interactive) and `Format` (PNG / SVG / PDF), plus `Download`, `Open`, and `Clear`. Plain commands show their text output or run log here instead.
- **`Files` below the result**: every file the run wrote, possibly including figures, CSV tables, the style sheet, and `Run log`; click a row to download it.
- **Command echo and `Recent`**: the exact `dit ...` command is shown below, and expanding it lets you copy the line. Below that, `Recent` lists the latest runs of this serving session; click one to restore its result and log.
- **Right column, parameters**: the current command name and a `Draw` button at the top, then the `Command options` and `Plot style` tabs. In `Command options`, the common fields are grouped by data and annotation, while fine-tuning fields sit in the collapsed `Advanced` section. Each field shows its CLI flag on the left and its parameter name on the right. Commands with `-c` also get a `Columns` panel once files are chosen.
- A second `Draw` button sits at the bottom of the page, so you do not have to scroll back up. `Ctrl+Enter` (`Cmd+Enter` on macOS) also draws.
- `Clear` removes the paths and parameters this command has remembered in the current browser tab; it does not delete results that have already been produced.

When the window is narrow, the three columns stack vertically; the controls are the same.

## 4. A complete plotting walkthrough

The example below uses `xvg_show` to draw a radius-of-gyration (Rg) curve. It takes one input file and has relatively few parameters, which makes it a good first run.

### 4.1 Choose a command

Click `xvg_show` in the left column. It is also the command opened when no `?command=` is given. After switching commands, the file area, parameters, output engine, and format choices are rebuilt for that command.

### 4.2 Provide the input file

Put a file into the path row under `Files`, for example:

```text
/home/me/md/gyrate.xvg
```

There are three common ways to do this:

1. **Type or paste a path.** Absolute is safest; a relative path also works and is resolved against the launch directory. The file must exist and end in a suffix the command accepts (`xvg_show` accepts only `.xvg`).
2. **Browse.** Click the file card or a blank part of the drop zone. A native system dialog is used when one is available; otherwise the page opens its built-in directory browser. The file list is filtered by the current command's suffixes.
3. **Drag and drop.** Drop files from a file manager. If the browser exposes a local `file://` path for the drop, the page fills that path directly. If it only exposes the file contents, the page uploads a copy under the run directory's `uploads` subdirectory and fills the copy's path instead.

Relative paths are resolved against the directory where you started `dit web`, not against `DIT_web_run`; `~` is expanded. Uploaded copies are limited to 200 MB per file and to the suffixes DIT reads (`.xvg`, `.xpm`, `.dat`, `.agr`, `.xmgr`, `.ndx`, `.gro`).

For multi-file commands such as `xvg_compare` or `dat_show`, add more path rows or drop several files at once. Commands with a fixed count (for example `xpm_diff` with two files or `xvg_energy_compute` with three) show that many fixed rows; row order matters.

### 4.3 Read the header, columns, and pre-filled labels

Once the path is valid, the page reads the input header and, where the command supports it, pre-fills legends, X/Y labels, and the title. This pass reads only the header, not the whole data file. A `From file` badge next to a field means the value came from the header; you can still edit it.

`xvg_show` has no column selection: it draws every data column in the file, so no `Columns` panel appears. To draw only selected columns, use a command with `-c`, such as `xvg_compare` or `dat_show`. After files are chosen, a `Columns` panel appears on the right; tick the columns you want. For most xvg-family commands, column 0 is the X axis and the first selectable Y column is 1; follow the columns the `Columns` panel actually offers. The panel turns the ticks into the `-c` argument, and warns when selected files do not share the same column layout.

To trim a time range or change the sampling step, you do not need a different command: use the `-b`, `-e`, and `-dt` fields.

### 4.4 Fill in parameters and choose an output

In the `Command options` tab:

- Common fields include `-l` (legends, one per row), `-x` (X label), `-y` (Y label), and `-t` (title). Many of them are already filled from the header.
- Hover over a field label to see its flag, meaning, blank behaviour, and related parameters. Check the tooltip if you are unsure what to enter.
- Open `Advanced` for finer control: axis limits, tick counts, legend placement, numeric precision, and similar options. A blank fine-tuning field usually means "use DIT's or matplotlib's default".
- Required fields are marked with `*`. The input path is not a normal field; the `Files` area owns it.

The `Output` selector above the result chooses the kind of figure:

- `Static (matplotlib)`: a static image, PNG by default, switchable to SVG or PDF.
- `Interactive (plotly)`: one interactive HTML file; image formats are not offered.

`Format` appears only for static figures whose command supports more than one format. `xvg_show` supports PNG/SVG/PDF, while `xvg_rama` only supports PNG; plotly always writes HTML.

If you change a parameter or the style after drawing, the result card shows `Settings changed — Draw again`; press `Draw` once more to update it.

### 4.5 Draw, wait, and read the result

Click `Draw` at the top right or at the bottom of the page. While the run is active, the result area shows `Drawing…` with an elapsed timer and the log tail under an overlay. If it takes longer than expected, click `Cancel` to stop that run.

After a successful run:

- A static figure appears directly in the result area; HTML appears in a sandboxed iframe.
- `Download` saves the current figure. HTML results also get `Open`, which opens them in a new tab.
- A PDF cannot be embedded like an image, so the page shows a "PDF ready — download it" card with a download button.
- The `Files` list below shows the artifacts, typically the figure and `Run log`; a matplotlib run also leaves its style sheet there, named after the current preset (for example `DIT.mplstyle`) or `custom.mplstyle`. If you filled in `-csv`, the CSV appears there too.
- The command echo below the `Files` list shows the exact `dit ...` command that ran; copy it to reproduce the run in a terminal.
- The run appears in `Recent`; click its thumbnail to restore the result and log.

![Result](static/web/web-result.png)

*Figure 2: the result of an `xvg_show` run. The output engine and format are at the top, the PNG is in the middle, and `Files` and the command echo are below.*

### 4.6 Where errors appear

- File problems appear below the `Files` area, for example a missing file or a wrong suffix.
- Parameter problems appear below the offending field; when several fields fail, a summary appears at the top of the right column.
- Errors from the command itself appear in the result area: a red box with the message, the last log lines, and a `Download full log` link. A failed run also shows its exit code.
- To reproduce a problem, expand the command echo below the result and run the command in a terminal; the CLI log is usually more complete than the page log.
- Fix the field and press `Draw` again; no page refresh is needed.

## 5. Output formats

### Static figures: matplotlib

With `Output` set to `Static (matplotlib)`, `Format` chooses the file type:

- **PNG**: the default, convenient for slides and documents.
- **SVG**: vector output for lossless scaling.
- **PDF**: convenient for paper layout. A browser cannot embed a PDF as an image, so the page shows a download card instead.

A static figure is written as `<command>.<format>`, for example `xvg_show.png`. `xvg_rama` supports PNG only; most other figure commands support all three formats.

### Interactive figures: plotly

With `Output` set to `Interactive (plotly)`, DIT writes one self-contained HTML file. plotly.js is embedded, so the file opens offline and can be shared or archived as a single file. The page displays it in an iframe and offers `Open` and `Download`. This engine does not produce PNG, SVG, or PDF.

### Text and file outputs

Non-plotting commands have no `Output` or `Format`:

- `xvg_ave`, `ndx_show`, and `find_center` print text, which is shown in the result area.
- `xpm2csv`, `xpm2dat`, `xpm_diff`, `xpm_merge`, `xvg_combine`, `xvg_energy_compute`, `dssp`, `dccm_ascii`, `ndx_add`, `ndx_split`, `mdp_gen`, and `show_style` write files, which are listed in `Files` for download. Output names are chosen by the command, for example `xpm2csv.csv` or `index.ndx`.

Some figure commands also accept a `-csv` field (`xvg_compare`, `xvg_show_distribution`, `xvg_ave_bar`, `dat_show`, `dat_matrix`, and `agr_show`). Fill it in and the CSV appears in `Files` next to the figure.

### Engine and format limits

The web `Output` selector has only two choices: `Static (matplotlib)` and `Interactive (plotly)`. Other CLI plotting engines do not appear here, and the web interface has no plotly template or gnuplot style editor. Use the command line when you need those.

## 6. Editing the plot style

![Plot style](static/web/web-style.png)

*Figure 3: the `Plot style` tab. Presets can be switched and individual matplotlib rc parameters edited without immediately redrawing; the panel notes that the sheet is shared by every tab of this browser session.*

Click the `Plot style` tab in the right column to edit the matplotlib style. The sheet is **session state**, not a per-figure or per-command setting: every tab served by this running instance shares the same sheet.

- **Preset**: the built-in presets are `DIT`, `colorblind`, `ieee`, `nature`, and `science`, plus `custom`. Switching a preset fills the whole panel from that sheet; the default is `DIT`.
- **Individual values**: the panel exposes 41 common rc parameters in six groups: `Figure & output`, `Font & text`, `Axes & ticks`, `Lines & grid`, `Legend`, and `Image & color`. As soon as you edit any value, `Preset` switches to `custom` and the change is saved automatically; there is no separate Save button.
- **How it is applied**: on the next matplotlib draw, the server writes the current sheet into that run's directory under the preset name (for example `DIT.mplstyle`) or as `custom.mplstyle`. DIT reads that file and applies it. The sheet also appears in `Files`, where you can download it.
- **When it takes effect**: the style is written when you press `Draw`, so an existing figure is not redrawn automatically. Draw again after editing; the `Settings changed — Draw again` badge is the page telling you a redraw is pending.
- **plotly is different**: plotly does not read `.mplstyle`; it uses the bundled `DIT.json` template. When plotly is selected, the `Plot style` tab notes that the matplotlib fields do not apply. The web interface currently has no plotly template editor.

The style sheet affects matplotlib figures only. It does not modify input files or change the data a command computes.

## 7. Files and run directories

### Default location and `--runs`

By default, `dit web` creates `DIT_web_run` under the directory where you launched it:

```text
<launch directory>/DIT_web_run
```

Each draw or command run gets a random run subdirectory under it; uploaded copies also live below it. When the service exits normally, the whole `DIT_web_run` directory is removed.

Use `--runs` to put it somewhere else, for example on a larger scratch disk:

```bash
dit web --runs /tmp/dit-web-runs
```

A `--runs` directory follows the same lifecycle: cleared at start up and removed on exit. To avoid deleting the wrong data, if the target already exists, is not empty, and has no `.dit_web` marker written by DIT, DIT refuses to start instead of wiping it. Pointing `--runs` at a dedicated empty directory is the safest choice.

### Cleared at start up, removed on exit

- **At start up**: if the run directory belongs to DIT (it has the `.dit_web` marker), leftovers are cleared before the marker of this session is written.
- **On exit**: after a normal `Ctrl+C` stop, the whole run directory is deleted, including uploaded copies and generated results.
- **After a crash**: if the process dies or the terminal is closed abruptly, the directory can remain on disk. The next start with the same `--runs` recognises it as DIT's directory and clears it.

Download anything you want to keep with `Download` or the `Files` list before stopping the service. `Recent` lives in memory and disappears when the service stops.

### Where the files are

- Each run's artifacts are under `<runs>/<random directory>/`: figures, `run.log`, and a CSV when `-csv` is used; a matplotlib run also leaves the style sheet there.
- Uploaded copies, when needed, are under `<runs>/uploads/<random directory>/<original name>`.
- The upload limit is 200 MB per file. Accepted suffixes are `.xvg`, `.xpm`, `.dat`, `.agr`, `.xmgr`, `.ndx`, and `.gro`.
- Input files are not modified. Outputs are directed into the run directory, not written back next to the input file.

### The `--root` boundary

`--root DIR` affects **file browsing** only: the built-in directory browser starts at `DIR` and cannot leave it; if the native system dialog is in use, `DIR` only sets its starting directory. In either mode, absolute paths typed or pasted by hand are **not** restricted, and relative paths still resolve against the directory where `dit web` was started; `~` is still expanded.

DIT prints this at start up:

```text
note: --root only limits the file browser; hand typed or pasted absolute paths are not restricted
```

`--root` is therefore a navigation boundary, not a security sandbox. Do not treat "I set `--root`" as a guarantee that other directories are unreachable.

## 8. Security

The default setup is meant for one user on one machine:

- Without `--host`, DIT binds only to `127.0.0.1`, so only this machine can connect and no token is needed.
- With a non-loopback bind, access requires a token. If `--token` is omitted, DIT generates a random token and includes it in the printed URL. Requests without a token get `token required`.
- The token is effectively the password for this service. Anyone who has it can browse files, upload files, and run DIT commands, so do not post a token-bearing URL publicly.
- `--root` only affects the starting point and range of file browsing; it cannot stop a typed or pasted absolute path. It is not access control. On a non-loopback bind without `--root`, the start-up log warns that the whole filesystem is reachable from the network.
- The service has no user accounts and no TLS/HTTPS. Do not expose the port directly to an untrusted network. For remote use, prefer an SSH port forward that brings the loopback port to your local machine over binding `0.0.0.0`.
- Uploads are checked for name, suffix, and size, and outputs are confined to the run directory. Still, only process input files you trust.
- Stop the service with `Ctrl+C` when you are done; the run directory is removed with it.

## 9. Troubleshooting

### The page does not open, or the port is in use

Check the terminal for an error and make sure the process is still running. The default address is `http://127.0.0.1:8888/`; if 8888 is busy, the real address may be 8889, 8890, and so on, so use the URL printed in the terminal.

If every attempted port is busy, the terminal reports `no free port in ...`. Choose another starting port:

```bash
dit web --port 9000
```

On a non-loopback bind, also check the firewall and make sure the URL includes the token.

### The browser did not open automatically

Automatic opening is attempted only on a loopback binding, and `--no-browser` disables it. In WSL, on a headless host, when no default browser is installed, or when only a console browser is available, the automatic open may silently do nothing. This does not mean the service failed; copy the printed URL and open it yourself.

In WSL, if the Windows browser cannot reach `127.0.0.1`, start with `dit web --host 0.0.0.0` and open the printed URL instead.

### A file path is rejected

Check the following:

- Does the file exist, and is the full path correct?
- Does the suffix match what the current command accepts? For example, `xvg_show` accepts only `.xvg`.
- If the path is relative, it is resolved against the directory where `dit web` was started, not the input file's directory and not `DIT_web_run`.
- Is `~` spelled correctly?
- With `--root` set, a typed absolute path may still point outside `DIR`; when browsing is limited, paste the absolute path directly into the path row.

The error appears below the `Files` area. Fix the path and choose the file again.

### Where to look for a parameter error

Start with the red message below the field; when several fields fail, a summary appears at the top of the right column. Errors from running the command appear in the result area, with the message, the last log lines, the exit code, and a `Download full log` link.

For more detail, open `Run log`. To reproduce the run, expand the command echo below the result and run the command in a terminal. Common causes include a column index that does not exist, a required field left blank, or selected files with incompatible column counts.

### A web dependency is missing

The base install includes the web dependencies. If `dit web` still prints `please install: pip install DuIvyTools`, the current environment has an incomplete install; reinstall it:

```bash
pip install DuIvyTools
```

No additional packages are needed, and no environment variable has to be set.

### Where did the result files go?

All results live under the `--runs` root (default `DIT_web_run`). The whole directory is removed when the service exits, so download anything you need before stopping it. `Recent` only records runs of the current serving session and does not survive a restart.

### plotly ignored my `Plot style` changes

That is expected. `Plot style` edits the matplotlib sheet, while plotly uses its bundled `DIT.json` template and does not read `.mplstyle`. Switch `Output` back to `Static (matplotlib)` if you need the matplotlib style.

## 10. Coverage and limitations

The web workbench currently exposes **about 30 commands** (27 command classes in this build), which is the full CLI command set (not counting the `web` entry point itself). Of these:

- **12 figure commands**: `xvg_show`, `xvg_compare`, `xvg_show_distribution`, `xvg_show_scatter`, `xvg_show_stack`, `xvg_box_compare`, `xvg_ave_bar`, `xvg_rama`, `xpm_show`, `dat_show`, `dat_matrix`, and `agr_show`.
- **3 text commands**: `xvg_ave`, `ndx_show`, and `find_center`.
- **12 file-writing commands**: `xpm2csv`, `xpm2dat`, `xpm_diff`, `xpm_merge`, `xvg_combine`, `xvg_energy_compute`, `dssp`, `dccm_ascii`, `ndx_add`, `ndx_split`, `mdp_gen`, and `show_style`.

Some figure commands can also export a CSV through `-csv`; `xvg_rama` supports PNG only for static output. Uploads are limited to 200 MB per file, and the run directory and uploaded copies are deleted when the service exits.

The web interface covers everyday analysis, conversion, and plotting, but it is **not a replacement for every CLI capability**:

- Only matplotlib and plotly are offered; other CLI plotting engines are not in the web `Output` selector.
- There is no plotly template editor and no gnuplot style editor.
- The parameter panel is generated from the parameters each command declares, so not every CLI flag is guaranteed to have a control. For full control, use `dit <command> -h` to see the command-line options.
- There are no multi-user, account, HTTPS, or remote-hosting features; this is a single-user interface for your own machine.

If an option you need is not in the web interface, the practical path is to set up the run in the page, copy the command echo below the result, and add the missing flag in a terminal.
