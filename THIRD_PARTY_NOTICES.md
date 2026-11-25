# Third-party notices (draft for the release)

This file lists every runtime dependency of Bill2Parcel (pdfplumber and its five new dependencies added by the lead on 2026-11-23 for the bill piece reader; rapidfuzz, geopy and geopy's one dependency geographiclib added by the lead on 2026-11-25 for the parcel lookup's address type-ahead, licences read from the installed package metadata) with its licence, and says exactly what the five flagged runtime dependencies bundle, from each package's own metadata and licence files. Session F7 drafted it at the project lead's request on 2026-11-22 from the offline licence scan (`make sbom-local`, `tools/sbom_local.py`) on main 80c4f4c. It is a list of facts for the team lead's review, not legal advice.

## 1. What this covers and how it was read

- Source: `tools/sbom_local.py` on main 80c4f4c, run offline: 264 components, 228 permissive, 36 flagged. Runtime means the Python packages `uv export --frozen --no-dev` lists, and the app packages reachable from `app/package.json` `dependencies` in `app/pnpm-lock.yaml`. The other 214 components are dev-only (tests, build, lint) and are not listed here.
- Each licence is the one the installed package declares (Python: the dist-info `License-Expression`, `License` field, classifier or licence text; app: `package.json` `license`). Python packages were read from this worktree's `.venv` (macOS arm64 wheels); app packages from `app/node_modules`.
- What Bill2Parcel itself distributes:
  - The release folder (`make release`, `engine/b2p/release.py`) holds `data.lock`, `NOTICE`, `release.json`, `SHA256SUMS`, the SBOM in `sbom/` and the data asset tars. It holds no Python package and no app package.
  - The built app (`app/dist`, `app/dist-static`) bundles the app runtime packages of section 2.2 and the two fonts.
  - The Python packages are not shipped by Bill2Parcel; each user installs them from PyPI with `uv sync --frozen` (`make setup`).

## 2. Runtime dependencies

### 2.1 Python (46)

| Dependency | Version | Licence | Where the licence was read | Flag |
| --- | --- | --- | --- | --- |
| annotated-doc | 0.0.5 | MIT | License-Expression | - |
| annotated-types | 0.8.0 | MIT | License-Expression | - |
| anyio | 4.15.1 | MIT | License-Expression | - |
| argon2-cffi | 25.1.0 | MIT | License-Expression | - |
| argon2-cffi-bindings | 26.2.0 | MIT | License-Expression | - |
| b2p | 0.0.0 | Apache-2.0 | first-party: repository LICENSE | - |
| b2p-api | 0.0.0 | Apache-2.0 | first-party: repository LICENSE | - |
| certifi | 2026.7.22 | MPL-2.0 | License field | see section 3 |
| cffi | 2.1.1 | MIT-0 | License-Expression | - |
| charset-normalizer | 3.5.3 | MIT | License field | - |
| click | 8.5.0 | BSD-3-Clause | License-Expression | - |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | License-Expression | - |
| duckdb | 1.5.6 | MIT | classifier | - |
| et-xmlfile | 2.0.0 | MIT | License field | - |
| fastapi | 0.141.1 | MIT | License-Expression | - |
| geographiclib | 2.1 | MIT | License field | - |
| geopy | 2.5.0 | MIT | License field and classifier | - |
| h11 | 0.16.0 | MIT | License field | - |
| idna | 3.20 | BSD-3-Clause | License-Expression | - |
| numpy | 2.5.3 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | License-Expression | see section 3 |
| openpyxl | 3.1.5 | MIT | License field | - |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | License-Expression | - |
| pdfminer-six | 20260107 | MIT | License-Expression | - |
| pdfplumber | 0.11.11 | MIT | classifier | - |
| pillow | 13.0.0 | MIT-CMU | License-Expression | - |
| protobuf | 7.36.2 | BSD-3-Clause | License field | - |
| psutil | 7.2.2 | BSD-3-Clause | License field | - |
| pyarrow | 25.0.1 | Apache-2.0 | License-Expression | - |
| pycparser | 3.12 | BSD-3-Clause | License-Expression | - |
| pydantic | 2.13.5 | MIT | License-Expression | - |
| pydantic-core | 2.46.5 | MIT | License-Expression | - |
| pyogrio | 0.13.0 | MIT | classifier | - |
| pypdf | 6.19.0 | BSD-3-Clause | License-Expression | - |
| pypdfium2 | 5.15.2 | BSD-3-Clause, Apache-2.0 | License field (also bundles the PDFium binary; its dependency licences ship in the wheel's dist-info) | review |
| pyproj | 3.8.0 | MIT | License-Expression | - |
| python-multipart | 0.0.32 | Apache-2.0 | License-Expression | - |
| pyyaml | 6.0.3 | MIT | License field | - |
| rapidfuzz | 3.14.6 | MIT | License-Expression | - |
| scipy | 1.18.1 | BSD-3-Clause | licence text in dist-info (clauses read) | see section 3 |
| shapely | 2.1.2 | BSD-3-Clause | License field | see section 3 |
| starlette | 1.7.0 | BSD-3-Clause | License-Expression | - |
| typing-extensions | 4.16.0 | PSF-2.0 | License-Expression | - |
| typing-inspection | 0.4.4 | MIT | License-Expression | - |
| uvicorn | 0.54.0 | BSD-3-Clause | License-Expression | - |
| xlrd | 2.0.2 | BSD (variant not stated) | classifier; licence text not a plain BSD | see section 3 |
| bill2parcel-workspace | 0.0.0 | Apache-2.0 | first-party: repository LICENSE | - |

### 2.2 App (13)

| Dependency | Version | Licence | Where the licence was read | Flag |
| --- | --- | --- | --- | --- |
| @fontsource-variable/inter | 5.3.0 | OFL-1.1 | package.json license | - |
| @fontsource/jetbrains-mono | 5.3.0 | OFL-1.1 | package.json license | - |
| @remix-run/route-pattern | 0.22.1 | MIT | package.json license | - |
| ajv | 8.20.0 | MIT | package.json license | - |
| cookie-es | 3.1.1 | MIT | package.json license | - |
| fast-deep-equal | 3.1.3 | MIT | package.json license | - |
| fast-uri | 3.1.9 | BSD-3-Clause | package.json license | - |
| json-schema-traverse | 1.0.0 | MIT | package.json license | - |
| react-dom | 19.3.0 | MIT | package.json license | - |
| react-router | 8.4.0 | MIT | package.json license | - |
| react | 19.3.0 | MIT | package.json license | - |
| require-from-string | 2.0.2 | MIT | package.json license | - |
| scheduler | 0.28.0 | MIT | package.json license | - |

## 3. The five flagged runtime dependencies

### 3.1 numpy 2.5.3 (licence BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0)

- Licence file: `numpy-2.5.3.dist-info/licenses/LICENSE.txt` (935 lines). From line 37 it says the binary distribution "also bundles the following software":
  - OpenBLAS (`numpy/.dylibs/libscipy_openblas*.so`), BSD-3-Clause, https://github.com/OpenMathLib/OpenBLAS/
  - LAPACK, bundled in OpenBLAS, BSD-3-Clause-Open-MPI
  - GCC runtime library (`numpy/.dylibs/libgfortran*`, `numpy/.dylibs/libgcc*`), GPL-3.0-or-later WITH GCC-exception-3.1; the file quotes the GCC Runtime Library Exception 3.1 and the GPL-3.0 text, and points to <https://www.gnu.org/licenses/>
  - libquadmath (`numpy/.dylibs/libquadmath*.so`, line 915), from https://gcc.gnu.org/git/?p=gcc.git;a=tree;f=libquadmath
- Installed here: the macOS arm64 wheel (`Tag: cp312-cp312-macosx_14_0_arm64`) has no `.dylib` file under `numpy/` (none found), so the bundled files listed in the licence are not present in this install. Wheels for other platforms: NOT FOUND (not read here).

### 3.2 scipy 1.18.1 (licence BSD-3-Clause, from the licence text)

- Licence file: `scipy-1.18.1.dist-info/LICENSE.txt` (937 lines), with the same bundled list:
  - OpenBLAS (`scipy/.dylibs/libscipy_openblas*.so`), BSD-3-Clause; LAPACK, BSD-3-Clause-Open-MPI
  - GCC runtime library (`scipy/.dylibs/libgfortran*`, `scipy/.dylibs/libgcc*`), GPL-3.0-or-later WITH GCC-exception-3.1, licence text URL <http://www.gnu.org/licenses/> (as written in the file)
  - libquadmath (`scipy/.dylibs/libquadmath*.so`, line 917), LGPL-2.1-or-later, https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html
- Installed here: `scipy/.dylibs/` holds `libgcc_s.1.1.dylib`, `libgfortran.5.dylib` and `libquadmath.0.dylib`.

### 3.3 shapely 2.1.2 (licence BSD 3-Clause, `License` field)

- Licence files: `LICENSE.txt` and `LICENSE_GEOS` (both `License-File` in METADATA). `LICENSE_GEOS` says the binary distribution bundles Geometry Engine Open Source (GEOS), files `libgeos-*.so.*`, `libgeos_c-*.so.*`, `libgeos.dylib`, `libgeos_c.dylib`, `geos-*.dll`, `geos_c-*.dll`, availability https://libgeos.org, licence "LGPLv2.1", followed by the GNU Lesser General Public License version 2.1 text. A licence text URL is NOT FOUND in that file.
- Installed here: `shapely/.dylibs/` holds `libgeos.3.13.1.dylib` and `libgeos_c.1.19.2.dylib`.

### 3.4 certifi 2026.7.22 (licence MPL-2.0, `License` field and classifier)

- Licence file: `certifi-2026.7.22.dist-info/licenses/LICENSE`. It says the package "contains a modified version of ca-bundle.crt", the Mozilla CA root certificates extracted from `certdata.txt`, under the Mozilla Public License 2.0, licence text URL http://mozilla.org/MPL/2.0/ (as written in the file).

### 3.5 xlrd 2.0.2 (licence "BSD", `License` field and classifier; variant not stated)

- Licence file: `xlrd-2.0.2.dist-info/LICENSE`. It says "There are two licenses associated with xlrd":
  - the bulk of the library, copyright Stephen John Machin, Lingfo Pty Ltd: three clauses (keep the notice in source, reproduce it in binaries, no endorsement);
  - earlier work, copyright David Giffin: four clauses, including clause 3 (advertising materials must display "This product includes software developed by David Giffin") and clause 4 (every redistribution must keep that acknowledgment).
- A licence text URL is NOT FOUND in the file; no SPDX id is declared.

## 4. What the team lead must decide (TL-5)

Facts only; each item is a decision for the team lead, with counsel where the team lead wants it.

- **numpy and scipy, GCC runtime under GPL-3.0-or-later WITH GCC-exception-3.1, and libquadmath under LGPL-2.1-or-later:** whether these bundled libraries fit the challenge's dependency licence rule, and what DISCLOSURES records for them. Bill2Parcel does not redistribute these wheels (section 1); users install them from PyPI.
- **shapely, GEOS under LGPL-2.1:** the same decision for the bundled GEOS libraries.
- **certifi, MPL-2.0 (the CA bundle):** whether to approve it as a runtime dependency, and what DISCLOSURES records.
- **xlrd, two BSD-style licences, one with an advertising clause:** whether to approve it, and whether the acknowledgment "This product includes software developed by David Giffin" must appear in Bill2Parcel's docs; or replace it.
- **Where to publish this file:** as `THIRD_PARTY_NOTICES.md` in the repo, in the release folder beside `NOTICE`, or both.
- The 31 flagged dev-only components (25 with no declared licence or not installed here, 6 MPL-2.0) are not in this file; they are not shipped and stay in `sbom/local/licences.md`.
