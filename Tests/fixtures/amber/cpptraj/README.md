# cpptraj analysis-output fixtures

## Purpose

Sample text output produced by cpptraj analysis commands, kept as parser
fixtures for DIT. The nine files in [Upstream fixtures](#upstream-fixtures) are
byte-for-byte copies from the official cpptraj test suite: eight are expected
outputs (`*.save`) and one (`grace_multi.agr`) is a Grace input file read by the
Multicurve test. The last two files are DIT-authored edge cases and are not
cpptraj output.

## Upstream source

- Repository: <https://github.com/Amber-MD/cpptraj>
- Pinned commit: `25f2810fcfbe74ae6d349bbbc0eddbebbf93dd2c`
- License: **GPL-3.0**. cpptraj is distributed under GPL-3.0, and DIT is also
  GPLv3, so these files can be redistributed in this repository.

The `*.save` files are expected-output data compared by cpptraj's own tests
(`DoTest *.save <generated file>`). `grace_multi.agr` is an input data file read
by `test/Test_Multicurve/RunTest.sh` (`readdata crv.1-3.life.agr`), not a
generated output. All are test data, not scientific results generated for DIT.

## Upstream fixtures

| Local file | Upstream path | Blob SHA-1 | Bytes | Format / scenario |
| --- | --- | --- | ---: | --- |
| `standard_1d.dat` | `test/Test_General/rmsd.dat.save` | `9d31adc42c15b951ab65e359cbd14f176a4ac8a9` | 4708 | 1D time series: `#Frame` + `r1`; 214 lines |
| `multi_column.dat` | `test/Test_Distance/dist.dat.save` | `b8f00435ff3d853b5ac8c706066f051feb7d6a2f` | 4896 | Multi-column time series: `#Frame`, `EndToEnd`, `ToRef`, `Point`; 102 lines |
| `wide_masks.dat` | `test/Test_Control/TRP.CA.dist.dat.save` | `80e705ed07259c4aa1546eda05958d88966fecb0` | 6963 | Wide table: 48 distance columns named with atom masks (`d:2@5`, ...); 11 lines |
| `per_residue.dat` | `test/Test_PerResRMSD/perresavg.dat.save` | `af3906236afe95e36e93cd4ae420d86ae4961987` | 490 | Per-residue statistics: `Residue`, `R2-11[Avg]`, `R2-11[Stdev]`; 14 lines |
| `hbond_table.dat` | `test/Test_Hbond/hbavg.dat.save` | `e30f50985a88c9c7f0eb3c26236fcdf9d26f4de6` | 1980 | Hydrogen-bond averages: acceptor/donor string columns plus `Frames`, `Frac`, `AvgDist`, `AvgAng`; 20 lines |
| `matrix_2d.dat` | `test/Test_2DRMS/rmsd.dat.save` | `4c0d353e0efe9a77c3761b847bb3bf7936f73fbd` | 1089 | 2D RMSD matrix: `#Frame 1..10` header and 10x10 values; 11 lines |
| `matrix_long.dat` | `test/Test_Hbond_Matrix/uumatrix.normframes.dat.save` | `80078a9de685450890b4a1ec45ccbf746ac0855b` | 15510 | Long-format hbond matrix: `Res Res HB[UUresmat]`; 22x22 pairs in 484 data rows; 485 lines |
| `grace_single.agr` | `test/Test_AutoCorr/ac.agr.save` | `f7a7b9761c6b0ca145e6ba3773f1faafdfe6fe7a` | 4668 | Grace (`.agr`) plot with 4 datasets (`@target G0.S0` .. `G0.S3`); 217 lines |
| `grace_multi.agr` | `test/Test_Multicurve/crv.1-3.life.agr` | `4d9e9a25628e1d426247991a8ab80090ba87041d` | 21354 | Grace (`.agr`) input data read by the Multicurve test (`readdata`), 3 datasets (`@target G0.S0` .. `G0.S2`); 974 lines |

`Blob SHA-1` is the git blob hash of the file content, not a SHA-256 checksum.

## DIT-authored edge fixtures

The following files were written for this repository. They are **not** copied
from cpptraj, have no upstream path or blob SHA, and contain synthetic values.

| Local file | Bytes | Lines | Scenario |
| --- | ---: | ---: | --- |
| `no_header.dat` | 54 | 6 | Headerless two-column numeric table (column-name / header detection fallback) |
| `edge_nan.dat` | 122 | 9 | Comment lines (with and without a space after `#`), a blank line, `nan` and `inf` tokens, and a trailing comment between data rows |

## Encoding and layout

All files in this directory are UTF-8 with LF line endings and a final newline.
The upstream files are 7-bit ASCII, which is a UTF-8 subset. There are no CRLF
line endings and no NUL bytes.

## Verification

Every upstream file was checked to be byte-identical to its source: the byte
counts above and the git blob SHA-1 values match both the capture metadata and
the GitHub Contents API at the pinned commit. The blob hash can be recomputed
without git:

```bash
python3 -c 'import hashlib, sys; b = open(sys.argv[1], "rb").read(); print(hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest())' standard_1d.dat
```

## Reproduction

In the environment where these fixtures were captured,
`raw.githubusercontent.com` was not reachable, so the files were downloaded
through the GitHub Contents API with the pinned commit as `ref`. The API returns
the file content as base64 inside JSON:

```bash
curl -fsSL \
  -H "Accept: application/vnd.github+json" \
  "https://api.github.com/repos/Amber-MD/cpptraj/contents/test/Test_General/rmsd.dat.save?ref=25f2810fcfbe74ae6d349bbbc0eddbebbf93dd2c" \
  -o rmsd.dat.save.json

python3 -c 'import base64, json; d = json.load(open("rmsd.dat.save.json")); open("standard_1d.dat", "wb").write(base64.b64decode(d["content"]))'
```

Repeat for each upstream path in the table above, then verify the blob SHA-1
with the command from [Verification](#verification).
