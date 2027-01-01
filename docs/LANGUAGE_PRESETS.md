# Language & Toolchain Presets

Copy the matching block into `AGENTS.md` Section 2 (and uncomment the matching CI job in `.github/workflows/ci.yml`) when bootstrapping a project. Update `.ai/boundary-rules.json` with the matching forbidden-import patterns for your stack.

---

## Python (pytest + ruff + mypy / Django / FastAPI)
* **Install / Configure:** `python -m venv .venv` then `.venv\Scripts\python.exe -m pip install -r requirements.txt` *(Unix: `.venv/bin/python -m pip install -r requirements.txt`)*
* **Build:** `N/A (interpreted)` *(or `python -m build` for packages)*
* **Unit Test (Single):** `pytest tests/test_<module>.py -k <test_name>` *(or `python manage.py test tests.test_<module>`)*
* **Full Test Suite:** `pytest` *(or `python manage.py test tests`)*
* **Lint / Format Check:** `ruff check .` and `ruff format --check .`
* **Type Check / Static Analysis:** `mypy src`
* **Docstring Style:** Google or NumPy docstrings (`"""Summary.\n\nArgs:\n...\nReturns:\n..."""`)
* **Example Boundary Guard (`.ai/boundary-rules.json`):** Forbid `^\s*(from|import)\s+(django|flask|fastapi|tkinter|PyQt|PySide)\b` inside `src/core` or `engine/`.

---

## TypeScript / JavaScript (Node + Vitest/Jest + ESLint + tsc)
* **Install / Configure:** `npm ci` *(or `pnpm install --frozen-lockfile`)*
* **Build:** `npm run build`
* **Unit Test (Single):** `npx vitest run path/to/file.test.ts -t "<test_name>"`
* **Full Test Suite:** `npm test`
* **Lint / Format Check:** `npm run lint` and `npx prettier --check .`
* **Type Check / Static Analysis:** `npx tsc --noEmit`
* **Docstring Style:** TSDoc / JSDoc (`/** ... @param ... @returns ... */`)
* **Example Boundary Guard:** Forbid `from\s+['"](react|next|vue|svelte|express|fastify|fs|node:fs)['"]` inside `src/core`.

---

## C / C++ (CMake + Ninja + CTest + clang-tidy)
* **Install / Configure:** `cmake -B build -G Ninja -DCMAKE_EXPORT_COMPILE_COMMANDS=ON`
* **Build:** `cmake --build build -j`
* **Unit Test (Single):** `ctest --test-dir build -R <test_name> --output-on-failure`
* **Full Test Suite:** `ctest --test-dir build --output-on-failure`
* **Lint / Format Check:** `clang-format --dry-run --Werror src/*`
* **Type Check / Static Analysis:** `clang-tidy -p build src/core/*.cpp`
* **Docstring Style:** Doxygen (`/** @brief ... @param ... @return ... */`)
* **Strict Profile:** Recommended (`AGENTS.md` Section 5.2: no heap allocation after init, no exceptions/RTTI, fixed-width integers, explicit `static_cast`, exhaustive enum switches).
* **Example Boundary Guard:** Forbid `#include\s*[<"](SDL|windows\.h|d3d|vulkan|GL/)` and optionally `std::(vector|string|map)\b` inside `src/core`.

---

## Rust (Cargo + Clippy + Rustfmt)
* **Install / Configure:** `cargo fetch`
* **Build:** `cargo build --workspace`
* **Unit Test (Single):** `cargo test <test_name> -- --nocapture`
* **Full Test Suite:** `cargo test --workspace`
* **Lint / Format Check:** `cargo fmt --all -- --check`
* **Type Check / Static Analysis:** `cargo clippy --workspace --all-targets -- -D warnings`
* **Docstring Style:** Rustdoc (`/// Summary`, `# Arguments`, `# Errors`)
* **Example Boundary Guard:** Forbid `^\s*use\s+(axum|actix_web|warp|bevy|winit|egui|sqlx)\b` inside `crates/core/src` or `src/core`.

---

## Go (`go test` + `go vet` + `golangci-lint`)
* **Install / Configure:** `go mod download`
* **Build:** `go build ./...`
* **Unit Test (Single):** `go test -v -race ./internal/<pkg> -run TestName`
* **Full Test Suite:** `go test -race ./...`
* **Lint / Format Check:** `gofmt -l .` (must output empty) and `golangci-lint run`
* **Type Check / Static Analysis:** `go vet ./...`
* **Docstring Style:** Go doc comments (`// FuncName does ...`)
* **Example Boundary Guard:** Forbid `"(net/http|database/sql|github\.com/gin-gonic/|github\.com/labstack/echo)` inside `internal/core`.

---

## C# / .NET (`dotnet`)
* **Install / Configure:** `dotnet restore`
* **Build:** `dotnet build --no-restore -warnaserror`
* **Unit Test (Single):** `dotnet test --no-build --filter "FullyQualifiedName~TestName"`
* **Full Test Suite:** `dotnet test --no-build`
* **Lint / Format Check:** `dotnet format --verify-no-changes`
* **Type Check / Static Analysis:** Enabled via `<TreatWarningsAsErrors>true</TreatWarningsAsErrors>` + `<EnableNETAnalyzers>true</EnableNETAnalyzers>`
* **Docstring Style:** XML documentation comments (`/// <summary>...</summary>`)
* **Example Boundary Guard:** Forbid `^\s*using\s+(Microsoft\.AspNetCore|Microsoft\.EntityFrameworkCore|System\.Windows)\b` inside `src/Core`.

---

## Java / Kotlin (Gradle)
* **Install / Configure:** `./gradlew dependencies` *(Windows: `.\gradlew.bat dependencies`)*
* **Build:** `./gradlew build -x test`
* **Unit Test (Single):** `./gradlew test --tests "com.example.MyTest.testCase"`
* **Full Test Suite:** `./gradlew test`
* **Lint / Format Check:** `./gradlew checkstyleMain spotlessCheck` *(or `ktlintCheck` for Kotlin)*
* **Type Check / Static Analysis:** `./gradlew check` *(SpotBugs / ErrorProne / Detekt)*
* **Docstring Style:** Javadoc / KDoc (`/** ... @param ... @return ... */`)
* **Example Boundary Guard:** Forbid `^\s*import\s+(org\.springframework\.web|jakarta\.servlet|javax\.swing)\b` inside `src/main/java/.../core`.
