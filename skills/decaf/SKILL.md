---
name: decaf
description: Use when a task needs the Java source of a .jar, .war, .ear, .aar, or .class file and the decaf CLI is available - reading a dependency or vendor jar, reviewing a deployed app, grepping an app and its libraries, or recovering lost sources. Tells which decaf command fits which task, what a run writes and how long it takes, what the exit codes and the report mean, and when to verify decompiled logic against the bytecode.
compatibility: Requires decaf on PATH (uv tool install git+https://github.com/vcth4nh/decaf) and a JDK on PATH (Java 17+ for the default engine, javac for the compile check). Network access to Maven Central and GitHub is optional - it gives original sources and the first engine download.
---

# decaf

All-in-one Java decompiler CLI. `decaf INPUT -o OUT` (short for `decaf run INPUT -o OUT`)
turns every archive and class file under INPUT into a source tree under OUT, plus
`OUT/decaf-report.json`. `decaf run --help` lists the flags; this skill tells you what to
expect.

Typical flow:

1. `decaf INPUT -o out` (add `--merge` for one tree to grep; it loses the archive of each
   file, see below).
2. Read the exit code and the ending block (both below).
3. Open `out/<archive>/<package path>/<Class>.java`. A war's own classes sit at
   `out/app.war/WEB-INF/classes/<package path>/<Class>.java`, a jar inside it at
   `out/app.war/WEB-INF/lib/dep.jar/<package path>/<Class>.java`; with `--merge`, everything
   is under `out/src/<package path>/`. When you do not know the archive of a class, use
   `find out -name '<Class>.java'`.
4. On `✗`, `!`, or exit 1: `decaf report out --problems`.
5. For the detail of one artifact (engine attempts, check counts, flagged and noted files,
   described under [Read the result](#read-the-result)):
   `decaf report out --artifact '*NAME*'`, with NAME as the ending prints it.

## What decaf does

- **Sources first.** A jar with Maven coordinates gets the real `-sources.jar` from Maven
  Central instead of a decompile. decaf proves the match: the SHA-1 of the jar must equal
  the SHA-1 of the published jar. The sources come only from a repository whose `.sha1` file
  of the artifact matches the jar. A patched, shaded, or private jar that no configured
  repository holds is decompiled. The lookup sends the SHA-1 of each jar without
  `pom.properties` to Maven Central, and the coordinates of each sources jar from another
  repository; `--no-maven` makes no lookup and decompiles everything.
- **Five engines, automatic fallback.** Vineflower, then CFR, Fernflower, Procyon, JD. An
  engine that crashes, times out, misses classes, or writes a stub hands the archive or the
  class to the next one. `--engine cfr` only changes the first engine; the fallback stays on
  unless you add `--no-fallback`.
- **Compile check.** decaf compiles each decompiled file with `javac`, one file at a time,
  with the input archives on the classpath, and writes no class files. A file with a parse,
  name, or flow error goes to the next engine; the first version without such errors stays.
  Maven sources are not checked; the classes that a sources jar lacks are decompiled and
  checked.
- **Inputs.** One archive, one `.class` file, or a folder, scanned recursively. Archives
  inside archives are unpacked one level deep by default: the jars under `WEB-INF/lib` of a
  war are level 1, the jars of a war inside an `.ear` are level 2 (`--max-depth 2`). A deeper
  archive is copied through as a file and listed as `skipped` in the report.

## Pick the command

| Task | Command | The sources land in |
|---|---|---|
| Read one jar | `decaf lib.jar -o out` | `out/lib.jar/<package path>/<Class>.java` |
| Grep or open an app with its libraries as one tree (loses the archive of each file) | `decaf app.war -o out --merge` | `out/src/<package path>/<Class>.java` |
| A folder of jars, without the resource files | `decaf ./libs -o out --no-resource` | `out/<path relative to libs>/<archive>/...` |
| Private or vendor jar, offline, or the deployed bytecode rather than upstream sources | `decaf lib.jar -o out --no-maven` | the mirror paths above |
| Faster and rougher | add `--no-check`: the run takes about half the time, and a file with decompiler errors is not retried, so such errors can stay in the output | |
| Shared machine | add `--cpus 4 --memory 8g` | |
| One engine with its own options | `decaf lib.jar -o out --engine cfr --no-fallback -- --renameillegalidents true` | |
| Script around it | `decaf lib.jar -o out --format json > report.json`, or `--format ndjson` | |
| Prepare an offline machine | `decaf engines fetch` once, with network | |

- The default output is `./decaf-out`, relative to the current folder. Pass `-o`.
- A non-empty OUT stops the run with exit 2 and `error: output out is not empty (use --force
  to write anyway)`. Use a new folder, or `--force`, which writes into the folder as it is.
- The mirror layout (default) copies every resource byte-for-byte (manifests, `web.xml`,
  licenses, `pom.xml`) and turns a nested archive into a folder named after it. Resources
  are copied before decompilation, so an artifact whose engines all fail can still have
  a folder with resources. `--no-resource` keeps the layout and drops the resources.
- `--merge` writes `.java` and `.kt` files only, under `out/src/`. You lose which archive a
  file came from; duplicate classes are deduped, a published source (a Maven sources jar or
  a sources jar in the input, but not a `META-INF/versions/N/` file) wins over a decompiled
  file, else the first in input order wins, and the report counts the conflicts
  (`collisions`); container prefixes such as
  `WEB-INF/classes/` are stripped. For a review that must name the archive, keep the
  mirror and use `grep -r --include='*.java' --include='*.kt'`.
- Options after `--` go to the first engine unchanged; without `--no-fallback`, decaf stops
  with exit 2. Each engine has its own option names.
- In the default output mode, everything (progress, ending, errors) goes to stdout and
  stderr stays empty. With `--format json` or `ndjson`, stdout carries only the JSON and the
  narration moves to stderr.

## What to expect from a run

- **Time.** One small jar: seconds. An app of 80 archives (jenkins.war): 7 minutes by
  default, 23 minutes with `--no-maven` (everything decompiled and checked), 7 minutes with
  `--no-maven --no-check`. Run a big job in the background and read the report at the end.
  `--timeout N` limits each engine attempt and each check on one archive (default 600 s).
- **The first run** downloads the five engines (sha256-verified) into the user cache dir.
  Later runs need the network only for Maven lookups. A machine that never has network
  needs the engines cache from a machine that ran `decaf engines fetch`.
- **Writes outside OUT, always.** The user cache dir (`~/.cache/decaf` or
  `$XDG_CACHE_HOME/decaf` on Linux, `~/Library/Caches/decaf` on macOS,
  `%LOCALAPPDATA%\decaf\decaf\Cache` on Windows; `decaf engines list` prints its `engines`
  subfolder) holds the engines, the downloaded sources jars, and the lookup verdicts: a
  SHA-1 match is kept forever, a "no sources" answer for a week. A sources jar is kept for
  the jar that it was downloaded for. Archives are unpacked in a `decaf-*` folder under the
  system temp dir (`TMPDIR`) and removed at the end, and an archive has a copy with no
  compression there while an engine works on it (about 2 to 3 times the size of a normal
  jar); the JVMs write `hsperfdata_<user>` in that temp dir. No flag turns these writes off;
  `--no-maven` only adds no verdicts and no sources jars. `decaf cache clean` wipes the
  Maven part of the cache; `--fresh-maven` ignores the verdicts once.
- **CPU and memory.** By default decaf uses all cores but one and gives the engine JVMs 80%
  of the total RAM (or of a cgroup limit) as one heap budget; `--memory 8g` sets that
  budget. The line `engine memory: up to 25 GB (4 jobs, 5.8 GB heap each; a whale gets 7.8
  GB)` is a budget, not a reservation; a whale is an archive with 3000 or more classes. The
  ending line `Memory  budget … · largest peak 0.2 GB` shows the real use.
- **The ending block.** One line per artifact: `✓` complete, `!` partial, `✗` failed, with
  the source of its code: `(maven sources, org.jsoup:jsoup:1.17.2, cached)` or `(vineflower,
  4 classes)`. A Maven line can add `, 32 decompiled`: the engines wrote 32 classes that the
  sources jar lacked, and `, 2 missing` counts the ones that no engine wrote. `missing` can
  also count an inner class with an empty engine file, so the `decompiled` number can be
  lower by that count. The artifact
  still counts as Maven in the `Sources` line. `cached` appears only on a Maven line and
  means the sources jar came from the cache, not the network; a cached "no sources" verdict
  shows only in the report, as `sources_miss=cached verdict: …`. A decompiled line can end
  with `, network fallback`: a network failure stopped the Maven lookup, so the engines wrote
  the code. Then
  `Artifacts N processed · N complete`, plus `· N partial` and `· N failed` when they are
  not zero, `Sources N Maven · N decompiled · N extracted` (extracted: an input archive that
  already held source files), the failures grouped by cause, and the paths of OUT and the
  report. The ending shows no compile-check counts; `decaf report out --artifact` and the
  JSON do. When stdout is not a terminal, lines wrap at 80 columns, and a long path can
  break in two: use the path you gave `-o`.
- **Counts.** `N classes` counts top-level classes. Inner and anonymous classes (`Outer$1`,
  `Outer$Config`) are nested inside `Outer.java`; there is no `Outer$1.java`. A class that is
  top-level for the JVM counts also when its name has a `$`, for example the module class `Foo$`
  of a Scala object, and the engines write a file of its own for it (`Foo$.java`). `java_files`
  also counts `package-info.java` files, so it can exceed `classes`. For Maven sources,
  `classes` counts the top-level classes of the binary too; `sources_gap` counts the classes
  that the sources jar lacks, the engines write them, and `missing_classes` counts the ones
  that no engine wrote. `missing_classes` also counts an inner class for which an engine
  wrote an empty file (Fernflower does so when the class fails as a whole) and that no
  output file holds. A jar built without debug info gives names such as `var1`; that is
  the bytecode, not a defect.

## Exit codes

| Code | Meaning | What to do |
|---|---|---|
| 0 | no artifact failed; `!` partial artifacts are possible | read the ending for `!`, then the sources |
| 1 | at least one artifact failed (`✗`); the other artifacts are complete or partial, and their sources are usable | `decaf report out --problems`, then go on with the task |
| 2 | usage or environment error: bad flag, non-empty OUT, Java too old | read the one `error:` line |
| 130 | interrupted (Ctrl-C, SIGTERM, SIGHUP); the report is still written with status `interrupted` | re-run with `--force` or into a new folder |

## Read the result

- `decaf report out` reprints the ending after a header line (`out/decaf-report.json ·
  schema 1 · decaf 1.11.0 · <time>`). `--problems` lists the failed artifacts grouped by
  cause, then the partial ones. `--artifact '*NAME*'` shows each matching artifact in full:
  how it resolved, each engine attempt, the check counts, and the flagged, noted, and
  unchecked files, each with its error count and first javac error (`13:` is the line); the
  JSON holds every message of a file. The glob matches the whole artifact name, which is
  `app.war!/WEB-INF/lib/NAME` for a nested jar, so start the pattern with `*`; `no artifacts
  match` exits 0. `--problems` and `--network-fallbacks` print only the header line when
  the list is empty; that means none.
- **Failure causes** (`✗`): `unreadable archive` (not a zip, or truncated: get a new copy,
  decaf cannot help), `all engines failed` (read the attempts in `--artifact`: `timed_out`
  asks for a higher `--timeout`, `out_of_memory` for a higher `--memory`), `case collision`
  (the output tree ignores case; use a case-sensitive volume for OUT and `TMPDIR`),
  `no class file is left: decaf refused each one` (no engine starts; see `refused`),
  `interrupted`.
- **`✓` means no reported gaps or flags.** It can still have noted or unchecked files,
  or no compile check at all. Inspect `check` in the report: `null` means no check ran,
  for example with `--no-check` or an unavailable checker.
  - **flagged**: a parse, name, or flow error that no engine fixed. The file of the first
    engine stays and the artifact is partial (`!`). Read a flagged file with care; verify
    its logic against the bytecode (`javap -c -p` on the class in the original archive) when
    a decision depends on it.
  - **noted**: type or other compiler errors that do not trigger a retry, for example a
    lost generic argument (`List var2` for `List<String>`). Some errors from Kotlin, Scala,
    or Groovy classes, such as undeclared checked exceptions, also land here. Noted errors
    alone do not make the artifact partial.
  - **unchecked**: the check gave no verdict. Read the file's `reason`, `first`, and
    `needs_java` in `unchecked[]`. For `absent classes`, include the missing dependencies
    in the input folder; for `newer class version`, use Java at least as new as
    `needs_java`. A `timeout` may need a higher `--timeout`; inspect `first` for a
    `javac crash`, and rerun after `interrupted`. `old source` and `kotlin` mean the
    checker could not check that source with javac.
  - **stubbed**: an engine wrote a placeholder in place of a method body. decaf retries the
    class with the next engine and lists the stubs that remain (`stubs[]`); they make the
    artifact partial.
- **Maven sources or decompiled?** The artifact line says it. In the JSON, `method` is
  `maven`, `extracted`, or the engine name, and `gav`, `resolved_by`, and `sources_miss`
  say how the lookup went. Vineflower files carry no header comment; CFR files start with
  `Decompiled with CFR`. Maven sources are the upstream sources of that exact version, with
  javadoc and real names. A Maven row can hold engine files too: `sources_gap` > 0 says how
  many classes the sources jar lacked, `attempts[]` names the engines that ran on them, and
  `check` covers only those files. The Maven sources of a Groovy or Scala library are its
  `.groovy` or `.scala` files.
- **Multi-release jars.** The classes under `META-INF/versions/N` are variants for newer
  Javas. A sources jar can lack them, the default chain writes only the base version, the
  mirror does not carry their `.class` files, and `missing_classes` does not count them. A
  class that exists only under `META-INF/versions/N` counts in `classes`; in a Maven row it
  is a gap when the sources jar has no file for it. No engine writes `module-info`. When
  completeness matters, run `unzip -l lib.jar | grep META-INF/versions`;
  `--engine cfr --no-maven` (or `--engine jd`) writes the variants to
  `out/lib.jar/META-INF/versions/N/<package path>/<Class>.java`.
- **Trust.** The compile check finds Java diagnostics; it does not compare behavior with
  the original bytecode. Even a file with no diagnostics can have incorrect logic. When a
  decision depends on exact behavior, verify the relevant logic against the bytecode with
  `javap -c -p`, regardless of the artifact's status. The Maven hash match identifies the
  published binary whose sources were fetched. For `javap` or a bytecode grep, unpack the
  original archive; the output holds no class files. One thing a source grep
  cannot give you: an exhaustive search for the users of an API, because a chained call such
  as `x.getDigest().digest(b)` has no type name in the source; grep the class files too
  (`grep -rl 'java/security/MessageDigest'` over the unpacked jar).

## Report fields for scripts

`decaf-report.json` (also `--format json` on stdout) has `status` (`completed`,
`completed_with_failures`, `interrupted`, `aborted` when an error stopped the run),
`totals` (`artifacts`, `ok`, `partial`, `failed`, `skipped`, `maven_sources`, `decompiled`,
`extracted`, `java_files`, `collisions`, `flagged_files`, `noted_files`, `unchecked_files`,
`network_misses`, `refused_entries`; `ok` includes the partial ones), and `artifacts[]`
with `rel`, `kind`, `outcome` (`ok`, `failed`, `skipped`; partial is `ok` with
`missing_classes` > 0, `refused` > 0, `stubs[]`, `flagged[]`, or a `sources_miss` that
starts with `network:`, which is a network miss: the lookup failed and the jar was
decompiled), `method`, `gav`, `repo`, `resolved_by`, `sources_miss`, `sources_cached`,
`classes`, `java_files`, `missing_classes`, `refused` (the file entries, class files, or
nested archive names that decaf did not use because a name or a class name can leave the
output folder, or decaf cannot read the class name; a folder entry has no count),
`sources_gap`, `collisions`, `failure`,
`attempts[]` (`engine`, `level` = `archive`, `class`, or `batch`, `returncode`,
`timed_out`, `out_of_memory`, `stderr_tail`, `peak_rss_mb`), `check` (`checked`, `flagged`,
`noted`, `unchecked`, `unchecked_reasons`; `null` when no check ran), and the lists
`flagged[]` and `noted[]` (`path` of the output file: under the artifact folder, or under
`out/src/` with `--merge`, where a `META-INF/versions/N/` copy that lost to its base class
keeps that folder in its `path`; `engine`, `first`, `messages`). `unchecked[]` lists
`path`, `engine`, `reason`, `needs_java`, and `first`; `needs_java` and `first` can be
`null`. An attempt with `level: "batch"` ran in an engine JVM shared by several archives.
`--format ndjson` streams one object per line with `event` = `scan`, `artifact`, `warning`,
and one final `summary`.

## Common mistakes

- Reading `decaf --help`, `decaf run --help`, `decaf engines list`, and `unzip -l` before
  the first run. Run `decaf INPUT -o out` first; the ending tells you what happened.
- Searching `out/` with `find` for a class whose archive you know. It is at
  `out/<archive>/<package path>/<Class>.java` (mirror) or `out/src/<package path>/<Class>.java`
  (merge).
- Treating exit 1 as a failed run, or a `!` artifact as unusable.
- Treating `✓` or a clean compile check as proof that decompiled logic matches the bytecode.
- Expecting `Outer$1.java`, or expecting `N classes` to equal the number of `.class` files.
- `--artifact 'NAME*'` for a jar inside a war: the name starts with the war, use `'*NAME*'`.
- Editing the output tree by hand: a later `--force` run rewrites it.
- Expecting `--engine cfr` alone to give pure CFR output, or passing engine options without
  `--no-fallback`.
